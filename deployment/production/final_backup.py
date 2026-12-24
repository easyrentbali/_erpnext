"""Checkpointed matched migration backup with isolated database/file restore proof."""
from pathlib import Path
from datetime import datetime,timezone
import argparse,gzip,hashlib,json,os,subprocess,tarfile
from access import Kube,STATE,private_json
from manifests import restore_pod
from readback import counts as cloud_counts
from dump_copies import counts as local_counts
from recovery import D,docker
from common import read_env,DEPLOYMENT_ENV

def scale(k,app,name,n):
 path='/apis/apps/v1/namespaces/accounting-'+app+'/deployments/'+name;old=k.request(path);assert old['metadata']['labels']['app.kubernetes.io/managed-by']=='accounting-zeabur';k.request(path+'?fieldManager=accounting-zeabur','PATCH',{'spec':{'replicas':n}},content_type='application/merge-patch+json')
def retain_application_runtime(k,app,receipt):
 path='/apis/apps/v1/namespaces/accounting-'+app+'/deployments/'+app
 current=k.request(path);assert current['metadata']['labels']['app.kubernetes.io/managed-by']=='accounting-zeabur'
 digest=hashlib.sha256(json.dumps(current['spec']['template'],sort_keys=True).encode()).hexdigest()
 runtime={'uid':current['metadata']['uid'],'replicas':current['spec']['replicas'],'template_sha256':digest,'image':current['spec']['template']['spec']['containers'][0]['image']}
 retained=receipt.setdefault('application_runtime',{}).get(app)
 if retained:
  if any(runtime[key]!=retained[key]for key in ['uid','template_sha256','image']):raise ValueError('Application runtime changed during backup;preserve the checkpoint and inspect before resuming')
  return retained
 receipt['application_runtime'][app]=runtime
 return runtime

def resume_application_runtime(k,app,receipt):
 if app not in receipt.get('application_runtime',{}):raise ValueError('Backup lacks the original application runtime checkpoint')
 runtime=retain_application_runtime(k,app,receipt)
 scale(k,app,app,runtime['replicas'])

def save_command(k,args,file):
 if file.is_symlink():raise ValueError('Backup destination is a symlink')
 if file.exists():file.rename(file.with_name(file.name+'.interrupted-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')))
 with file.open('wb')as stream:
  os.fchmod(stream.fileno(),0o600)
  try:k.kubectl(args,stdout=stream,stderr=subprocess.PIPE)
  except subprocess.CalledProcessError as e:
   private_json(file.with_suffix(file.suffix+'.failure.private.json'),{'complete':False,'stderr':e.stderr.decode(errors='replace')});raise
 return {'path':str(file),'sha256':hashlib.file_digest(file.open('rb'),'sha256').hexdigest(),'bytes':file.stat().st_size}
def download(k,namespace,deployment,remote,file,expected_sha,expected_size):
 import base64
 if file.is_symlink():raise ValueError('Backup destination is a symlink')
 if file.exists():
  import shutil
  preserved=file.with_name(file.name+'.checkpoint-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'));shutil.copyfile(file,preserved);preserved.chmod(0o600)
 offset_start=file.stat().st_size if file.exists()else 0
 if offset_start>expected_size:raise ValueError('Downloaded prefix exceeds remote member')
 code="import sys,base64;f=open(sys.argv[1],'rb');f.seek(int(sys.argv[2]));print(base64.b64encode(f.read(int(sys.argv[3]))).decode())"
 with file.open('ab')as stream:
  os.fchmod(stream.fileno(),0o600)
  for offset in range(offset_start,expected_size,1024*1024):
   size=min(1024*1024,expected_size-offset);r=k.kubectl(['-n',namespace,'exec','deployment/'+deployment,'--','python3','-c',code,remote,str(offset),str(size)],capture_output=True);chunk=base64.b64decode(r.stdout.strip(),validate=True);assert len(chunk)==size,'Incomplete bounded transfer chunk';stream.write(chunk)
 with file.open('rb')as stream:sha=hashlib.file_digest(stream,'sha256').hexdigest()
 assert sha==expected_sha and file.stat().st_size==expected_size,'Transferred backup checksum differs'
 return {'path':str(file),'sha256':sha,'bytes':expected_size,'bounded_chunk_transfer':True}
def download_database(k,namespace,deployment,remote,file,expected_sha,expected_size):
 """Avoid unframed multi-MiB exec streams; each chunk and final hash must match."""
 import base64
 if file.is_symlink():raise ValueError('Backup destination is a symlink')
 if file.exists():file.rename(file.with_name(file.name+'.interrupted-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')))
 if not isinstance(expected_size,int)or expected_size<=0 or len(expected_sha)!=64:raise ValueError('Invalid retained remote archive identity')
 chunk_size=1024*1024
 script='set -o pipefail; dd if="$1" bs=1048576 skip="$2" count=1 status=none | base64 -w0'
 with file.open('wb')as stream:
  os.fchmod(stream.fileno(),0o600)
  for offset in range(0,expected_size,chunk_size):
   result=k.kubectl(['-n',namespace,'exec','deployment/'+deployment,'--','bash','-c',script,'sh',remote,str(offset//chunk_size)],capture_output=True)
   chunk=base64.b64decode(result.stdout.strip(),validate=True)
   if len(chunk)!=min(chunk_size,expected_size-offset):raise ValueError('Incomplete database archive transfer chunk;preserve checkpoint')
   stream.write(chunk)
 with file.open('rb')as stream:actual=hashlib.file_digest(stream,'sha256').hexdigest()
 if actual!=expected_sha or file.stat().st_size!=expected_size:raise ValueError('Database archive checksum differs;preserve checkpoint')
 return {'path':str(file),'sha256':actual,'bytes':expected_size,'bounded_chunk_transfer':True}

def run(resume=False):
 pointer=STATE/'final-backup-current.private.json'
 if resume:
  receipt=json.loads(pointer.read_text());assert not receipt['complete']or not receipt.get('applications_resumed');out=Path(receipt['path'])
  for row in list(receipt['databases'].values())+list(receipt['archives'].values()):
   with Path(row['path']).open('rb')as stream:assert row['scratch_restore_verified']and hashlib.file_digest(stream,'sha256').hexdigest()==row['sha256']
 else:
  out=STATE/'final-backups'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');out.mkdir(parents=True,mode=0o700);receipt={'created_at':datetime.now(timezone.utc).isoformat(),'path':str(out),'databases':{},'archives':{},'recurring_backup':False,'complete':False}
 def checkpoint():private_json(out/'receipt.private.json',receipt);private_json(pointer,receipt)
 checkpoint();k=Kube();v=read_env(DEPLOYMENT_ENV,deployment=True);source=json.loads((STATE/'logical-receipt.private.json').read_text());recovery=json.loads((STATE/'recovery.private.json').read_text());placement=json.loads((STATE/'admission.private.json').read_text())['candidate_placement']
 try:
  if resume and set(receipt.get('application_runtime',{}))!={'erpnext','odoo'}:raise ValueError('This checkpoint predates pinned runtime recovery;inspect it before migration')
  for app in ['erpnext','odoo']:retain_application_runtime(k,app,receipt)
  checkpoint()
  for app in ['erpnext','odoo']:scale(k,app,app,0)
  for app in ['erpnext','odoo']:
   expected={r['app']+':'+r['database']for r in source['databases'].values()if r['app']==app}
   if app in receipt['archives']and expected<=receipt['databases'].keys():
    scale(k,app,'restore',0);print(app+' completed matched backup members retained',flush=True);continue
   ns='accounting-'+app;k.kubectl(['-n',ns,'wait','--for=delete','pod','-l','app.kubernetes.io/name='+app,'--timeout=180s'],capture_output=True);receipt['applications_quiesced']=True;checkpoint()
   dbname='mariadb'if app=='erpnext'else'postgres';path='/apis/apps/v1/namespaces/'+ns+'/deployments/'+dbname;d=k.request(path);assert d['metadata']['labels']['app.kubernetes.io/managed-by']=='accounting-zeabur'
   annotations=d['spec']['template']['metadata'].get('annotations',{});key='accounting.easyrentbali.com/persistence-run'
   if annotations.get(key)!=out.name:k.request(path+'?fieldManager=accounting-zeabur','PATCH',{'spec':{'template':{'metadata':{'annotations':{key:out.name}}}}},content_type='application/merge-patch+json')
   k.kubectl(['-n',ns,'rollout','status','deployment/'+dbname,'--timeout=180s'],capture_output=True);d=k.request(path);receipt.setdefault('database_restarts',{})[app]={'generation':d['metadata']['generation'],'run':out.name,'ready_after_controlled_restart':True};checkpoint()
   image=receipt['application_runtime'][app]['image'];k.apply(restore_pod(app,image,placement[app+'-app']));k.kubectl(['-n',ns,'rollout','status','deployment/restore','--timeout=180s'],capture_output=True)
   if app not in receipt['archives']:
    archive=out/(app+'-files.tar.gz');root='/restore/'+('sites'if app=='erpnext'else'filestore');remote='/tmp/accounting-'+out.name+'-files.tar.gz'
    code="import os,sys,tarfile,json,hashlib\np=sys.argv[1];root=sys.argv[2];tmp=p+'.partial'\nif not os.path.exists(p):\n t=tarfile.open(tmp,'w:gz');t.add(root,arcname='.');t.close();os.replace(tmp,p)\nwith open(p,'rb')as stream:sha=hashlib.file_digest(stream,'sha256').hexdigest()\nprint(json.dumps({'sha':sha,'size':os.path.getsize(p)}))\n"
    r=k.kubectl(['-n',ns,'exec','deployment/restore','--','python3','-c',code,remote,root],capture_output=True,text=True);remote_info=json.loads(r.stdout);record=download(k,ns,'restore',remote,archive,remote_info['sha'],remote_info['size']);expected={}
    with tarfile.open(archive,'r:gz')as tar:
     for m in tar:
      name=m.name.removeprefix('./')
      if m.isfile():expected[name]={'sha256':hashlib.file_digest(tar.extractfile(m),'sha256').hexdigest()}
      elif m.issym():expected[name]={'link':m.linkname}
    volume='accounting-zeabur-final-'+out.name.lower()+'-'+app;docker('volume','create','--label','accounting.migration=20261221',volume)
    with archive.open('rb')as stream:subprocess.run([D,'run','--rm','-i','--network','none','--memory','256m','-v',volume+':/data','--entrypoint','tar','nginx:1.29-alpine','xzf','-','-C','/data'],stdin=stream,capture_output=True,check=True)
    from verify_files import CODE
    imageid=receipt['application_runtime'][app]['image'];actual=json.loads(docker('run','--rm','--network','none','--memory','256m','-u','0','-v',volume+':/data:ro','--entrypoint','python3',imageid,'-c',CODE,'/data').stdout);assert expected==actual,'File scratch restore differs';record.update(scratch_restore_verified=True,file_and_link_count=len(expected),scratch_volume=volume);receipt['archives'][app]=record;checkpoint()
   private_json(out/(app+'-runtime.private.json'),k.request('/api/v1/namespaces/'+ns+'/secrets/runtime'))
   for index,row in enumerate(r for r in source['databases'].values()if r['app']==app):
    db=row['database'];key=app+':'+db
    if key in receipt['databases']:continue
    before=cloud_counts(k,app,db);file=out/(app+'-'+str(index)+('.sql.gz'if app=='erpnext'else'.pgdump'))
    if app=='erpnext':
     remote='/tmp/accounting-'+out.name+'-'+str(index)+'.sql.gz'
     # Compress next to the database before transfer; preserve any failed local
     # uncompressed stream from earlier attempts, never overwrite or adopt it.
     script='set -o pipefail; umask 077; if [ ! -f "$2" ]; then MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb-dump -u root --single-transaction --routines --triggers --events "$1" | gzip -c > "$2.partial" && mv "$2.partial" "$2"; fi; sha256sum "$2";wc -c < "$2"'
     result=k.kubectl(['-n',ns,'exec','deployment/mariadb','--','bash','-c',script,'sh',db,remote],capture_output=True,text=True);identity=result.stdout.split()
     record=download_database(k,ns,'mariadb',remote,file,identity[0],int(identity[-1]))
     with gzip.open(file,'rb')as f:
      tail=b''
      for chunk in iter(lambda:f.read(1024*1024),b''):tail=(tail+chunk)[-1024:]
      assert b'-- Dump completed on' in tail,'SQL dump footer missing'
    else:
     remote='/tmp/accounting-'+out.name+'-'+str(index)+'.pgdump'
     script='set -o pipefail;umask 077;if [ ! -f "$3" ];then pg_dump -U "$1" -Fc "$2" > "$3.partial" && mv "$3.partial" "$3";fi;sha256sum "$3";wc -c < "$3"'
     result=k.kubectl(['-n',ns,'exec','deployment/postgres','--','bash','-c',script,'sh',v['ODOO_DB_USER'],db,remote],capture_output=True,text=True);identity=result.stdout.split()
     record=download_database(k,ns,'postgres',remote,file,identity[0],int(identity[-1]))
    scratch='zeabur_final_'+out.name.lower().replace('t','_').replace('z','')+'_'+str(index);kind='mariadb'if app=='erpnext'else'postgres';container=recovery['containers'][kind]
    if app=='erpnext':
     docker('exec',container,'sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -e "CREATE DATABASE $1"','sh',scratch);command=[D,'exec','-i',container,'sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root "$1"','sh',scratch]
    else:
     docker('exec',container,'createdb','-U',v['ODOO_DB_USER'],scratch);command=[D,'exec','-i',container,'pg_restore','-U',v['ODOO_DB_USER'],'--exit-on-error','-d',scratch]
    if app=='erpnext':
     with subprocess.Popen(['gzip','-dc',str(file)],stdout=subprocess.PIPE,stderr=subprocess.PIPE)as unpack:
      subprocess.run(command,stdin=unpack.stdout,capture_output=True,check=True);unpack.stdout.close();error=unpack.stderr.read();assert unpack.wait()==0,'Compressed input decompression failed'
    else:
     with file.open('rb')as stream:subprocess.run(command,stdin=stream,capture_output=True,check=True)
    after=local_counts(kind,container,scratch,v['ODOO_DB_USER']);assert before==after,'Database scratch restore differs';record.update(database=db,tables=before,scratch_restore_verified=True,scratch_database=scratch);receipt['databases'][key]=record;checkpoint();print(app+' final matched database '+str(index)+' scratch-restored',flush=True)
   scale(k,app,'restore',0)
  receipt['complete']=True;checkpoint();print('All four final databases and both file archives scratch-restored',flush=True)
  for app in ['erpnext','odoo']:resume_application_runtime(k,app,receipt)
  for app in ['erpnext','odoo']:k.kubectl(['-n','accounting-'+app,'rollout','status','deployment/'+app,'--timeout=180s'],capture_output=True)
  receipt['applications_resumed']=True;receipt['application_and_database_recreation_verified']=True;receipt['pods_after']={app:[{'name':p['metadata']['name'],'uid':p['metadata']['uid']}for p in k.list('/api/v1/namespaces/accounting-'+app+'/pods')]for app in ['erpnext','odoo']};checkpoint()
 finally:k.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--resume',action='store_true');run(p.parse_args().resume)
