"""Owned namespace provisioning and private restore. No source import replay."""
from pathlib import Path
import argparse,base64,hashlib,json,os,subprocess,sys
from access import Kube,STATE,ROOT,private_json,TRIAL
from manifests import bootstrap,restore_pod,obj,applications,SC
sys.path.insert(0,str(TRIAL))
from common import read_env,DEPLOYMENT_ENV

def secret(app,name,data):return obj(app,'Secret',name,{'type':'Opaque','stringData':data})
def runtime(app,values):
 if app=='erpnext':return {'MARIADB_ROOT_PASSWORD':values['ERP_DB_ROOT_PASSWORD']}
 conf='[options]\naddons_path=/usr/lib/python3/dist-packages/odoo/addons,/opt/accounting-addons\ndata_dir=/var/lib/odoo\ndb_host=postgres\ndb_port=5432\ndb_user='+values['ODOO_DB_USER']+'\ndb_password='+values['ODOO_DB_PASSWORD']+'\ndb_name=accounting_trial,accounting_full_gdb_20261218\ndbfilter=^(accounting_trial|accounting_full_gdb_20261218)$\nadmin_passwd='+values['ODOO_MASTER_PASSWORD']+'\nlist_db=False\nproxy_mode=True\nworkers=2\nmax_cron_threads=1\ndb_maxconn=32\nlimit_memory_soft=1073741824\nlimit_memory_hard=1610612736\nlimit_time_cpu=120\nlimit_time_real=240\nlog_level=warn\n'
 return {'POSTGRES_USER':values['ODOO_DB_USER'],'POSTGRES_PASSWORD':values['ODOO_DB_PASSWORD'],'odoo.conf':conf}
def prepare(k,app):
 admission=json.loads((STATE/'admission.private.json').read_text());assert admission['admitted'];placement=admission['candidate_placement'];image=json.loads((STATE/(app+'-image.private.json')).read_text())['image'];original=json.loads((ROOT/'infrastructure/deploy/accounting-trial/deployment-manifest.json').read_text())['projects'];base={'mariadb':original['accounting-erpnext']['services']['mariadb']['reference'],'redis':original['accounting-erpnext']['services']['redis-cache']['reference'],'postgres':original['accounting-odoo']['services']['postgres']['reference']}
 manifests=bootstrap(app,placement,base);k.apply(manifests[0])
 sc={'apiVersion':'storage.k8s.io/v1','kind':'StorageClass','metadata':{'name':SC,'labels':{'app.kubernetes.io/managed-by':'accounting-zeabur','app.kubernetes.io/part-of':'accounting-production'}},'provisioner':'driver.longhorn.io','reclaimPolicy':'Retain','volumeBindingMode':'WaitForFirstConsumer','allowVolumeExpansion':True,'parameters':{'numberOfReplicas':'1','fsType':'ext4'}};k.apply(sc)
 values=read_env(DEPLOYMENT_ENV,deployment=True);k.apply(secret(app,'runtime',runtime(app,values)))
 registry=json.loads((Path.home()/'.local/state/flowplan-production/registry-publisher/config.json').read_text());registry={'auths':{'ghcr.io':registry['auths']['ghcr.io']}};s=secret(app,'registry',{'.dockerconfigjson':json.dumps(registry)});s['type']='kubernetes.io/dockerconfigjson';k.apply(s)
 receipt=[]
 for m in manifests[1:]:
  r=k.apply(m);receipt.append({'kind':m['kind'],'name':m['metadata']['name'],'uid':r['metadata']['uid']})
 r=k.apply(restore_pod(app,image,placement[app+'-app']));receipt.append({'kind':'Deployment','name':'restore','uid':r['metadata']['uid']})
 private_json(STATE/(app+'-resources.private.json'),receipt)
 for name in (['mariadb','redis-cache','redis-queue','restore']if app=='erpnext'else['postgres','restore']):
  k.kubectl(['-n','accounting-'+app,'rollout','status','deployment/'+name,'--timeout=180s'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 print(app+' private namespace/storage/database staging ready',flush=True)

def execute(k,app,command,source=None):
 target='deployment/restore';ns='accounting-'+app
 return k.kubectl(['-n',ns,'exec','-i',target,'--',*command],stdin=source,stdout=subprocess.PIPE,stderr=subprocess.PIPE)

def restore(k,app):
 ns='accounting-'+app;dump=json.loads((STATE/'logical-receipt.private.json').read_text());assert dump['complete'];path=STATE/(app+'-restore.private.json');receipt=json.loads(path.read_text())if path.exists()else{'databases':{}}
 values=read_env(DEPLOYMENT_ENV,deployment=True)
 for key,row in dump['databases'].items():
  if row['app']!=app:continue
  database=row['database'];file=Path(row['path']);assert hashlib.file_digest(file.open('rb'),'sha256').hexdigest()==row['sha256']
  if receipt['databases'].get(database,{}).get('restored'):continue
  if app=='erpnext':
   def sql(q):return k.kubectl(['-n',ns,'exec','-i','deployment/mariadb','--','sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -N -e "$1"','sh',q],stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout
   tables=sql("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='"+database+"'").strip()
   if tables not in [b'0',b'']:raise ValueError('Nonempty destination DB without verified checkpoint;readback required')
   sql('CREATE DATABASE IF NOT EXISTS `'+database+'` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
   receipt['databases'][database]={'state':'importing','source_sha256':row['sha256']};private_json(path,receipt)
   with file.open('rb')as stream:k.kubectl(['-n',ns,'exec','-i','deployment/mariadb','--','sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root "$1"','sh',database],stdin=stream,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  else:
   existing=k.kubectl(['-n',ns,'exec','deployment/postgres','--','psql','-U',values['ODOO_DB_USER'],'-d','postgres','-Atc',"SELECT 1 FROM pg_database WHERE datname='"+database+"'"],stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout.strip()
   if existing:raise ValueError('Destination DB exists without verified checkpoint;readback required')
   k.kubectl(['-n',ns,'exec','deployment/postgres','--','createdb','-U',values['ODOO_DB_USER'],database],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
   receipt['databases'][database]={'state':'importing','source_sha256':row['sha256']};private_json(path,receipt)
   with file.open('rb')as stream:k.kubectl(['-n',ns,'exec','-i','deployment/postgres','--','pg_restore','-U',values['ODOO_DB_USER'],'--exit-on-error','-d',database],stdin=stream,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
  receipt['databases'][database].update(restored=True,state='restored');private_json(path,receipt);print(app+' restored dataset '+str(len(receipt['databases'])),flush=True)
 archive=dump['archives'][app];file=Path(archive['path']);assert hashlib.file_digest(file.open('rb'),'sha256').hexdigest()==archive['sha256']
 if not receipt.get('files_restored'):
  receipt['file_state']='extracting';private_json(path,receipt)
  with file.open('rb')as stream:execute(k,app,['tar','xzf','-','-C','/restore/'+('sites'if app=='erpnext'else'filestore')],stream)
  receipt['files_restored']=True;receipt['file_source_sha256']=archive['sha256'];private_json(path,receipt)
 print(app+' private restore complete;application remains unstarted',flush=True)

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('phase',choices=['prepare','restore','start']);p.add_argument('app',choices=['erpnext','odoo']);a=p.parse_args();k=Kube()
 try:
  if a.phase=='prepare':prepare(k,a.app)
  elif a.phase=='restore':restore(k,a.app)
  else:
   image=json.loads((STATE/(a.app+'-image.private.json')).read_text())['image'];placement=json.loads((STATE/'admission.private.json').read_text())['candidate_placement']
   for m in applications(a.app,image,placement):k.apply(m)
 finally:k.close()
