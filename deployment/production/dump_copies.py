"""Fresh matched logical backups and scratch restore from isolated cold copies."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,os,subprocess,sys
from access import STATE,ROOT,private_json,TRIAL
from recovery import D,PREFIX,docker
sys.path.insert(0,str(TRIAL))
from common import read_env,DEPLOYMENT_ENV

def counts(kind,container,database,user=None):
 if kind=='mariadb':
  prefix=['exec',container,'sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -N "$1" -e "$2"','sh',database];tables=docker(*prefix,'SHOW TABLES').stdout.decode().splitlines();sep='\t';quote=lambda name:'`'+name+'`'
 else:
  prefix=['exec',container,'psql','-U',user,'-d',database,'-Atc'];tables=docker(*prefix,"SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename").stdout.decode().splitlines();sep='|';quote=lambda name:'"'+name+'"'
 if any("'"in t or '`'in t or '"'in t for t in tables):raise ValueError('Unexpected table identifier')
 out={}
 for offset in range(0,len(tables),100):
  query=' UNION ALL '.join("SELECT '"+name+"',COUNT(*) FROM "+quote(name)for name in tables[offset:offset+100])
  for line in docker(*prefix,query).stdout.decode().splitlines():
   name,count=line.rsplit(sep,1);out[name]=int(count)
 return out

def run():
 r=json.loads((STATE/'recovery.private.json').read_text());values=read_env(DEPLOYMENT_ENV,deployment=True);out=STATE/'logical';out.mkdir(mode=0o700,exist_ok=True)
 # Read only the two reviewed site configurations, never print their values.
 code="from pathlib import Path;import json;p=Path('/sites');print(json.dumps({n:json.loads((p/n/'site_config.json').read_text())for n in ['erpnext-trial.easyrentbali.com','full-gdb-20261218']}))"
 sites=json.loads(docker('run','--rm','--network','none','--memory','128m','-v',r['volumes']['accounting-erpnext_sites']+':/sites:ro','--entrypoint','python3',r.get('app_image','sha256:3fc96883d814a118cd46aee225e1a1b6a1a5cbca774b92e434d4b6513a899c0d'),'-c',code).stdout)
 private_json(STATE/'sites.private.json',sites)
 receipt={'source_cold_sha256':r['source_sha256'],'created_at':datetime.now(timezone.utc).isoformat(),'databases':{},'archives':{}}
 for app,dbs in [('erpnext',[config['db_name']for config in sites.values()]),('odoo',['accounting_trial','accounting_full_gdb_20261218'])]:
  kind='mariadb'if app=='erpnext'else'postgres';container=r['containers'][kind]
  for index,db in enumerate(dbs):
   if not db.replace('_','').isalnum():raise ValueError('Unexpected database identifier')
   file=out/(app+'-'+str(index)+('.sql'if app=='erpnext'else'.pgdump'));key=app+':'+db
   if not file.exists():
    with file.open('wb')as stream:
     os.fchmod(stream.fileno(),0o600)
     args=['exec',container,'sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb-dump -u root --single-transaction --routines --triggers --events "$1"','sh',db]if app=='erpnext'else['exec',container,'pg_dump','-U',values['ODOO_DB_USER'],'-Fc',db]
     subprocess.run([D,*args],stdout=stream,stderr=subprocess.PIPE,check=True)
   scratch='migration_check_'+str(index)
   if app=='erpnext':
    docker('exec',container,'sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -e "CREATE DATABASE IF NOT EXISTS $1"','sh',scratch)
    with file.open('rb')as stream:subprocess.run([D,'exec','-i',container,'sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root "$1"','sh',scratch],stdin=stream,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
   else:
    found=docker('exec',container,'psql','-U',values['ODOO_DB_USER'],'-d','postgres','-Atc',"SELECT 1 FROM pg_database WHERE datname='"+scratch+"'").stdout.strip()
    if not found:docker('exec',container,'createdb','-U',values['ODOO_DB_USER'],scratch)
    with file.open('rb')as stream:subprocess.run([D,'exec','-i',container,'pg_restore','-U',values['ODOO_DB_USER'],'--clean','--if-exists','--exit-on-error','-d',scratch],stdin=stream,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
   before=counts(kind,container,db,values['ODOO_DB_USER']);after=counts(kind,container,scratch,values['ODOO_DB_USER'])
   if before!=after:raise ValueError('Fresh logical restore table counts differ')
   if app=='erpnext':docker('exec',container,'sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -e "DROP DATABASE $1"','sh',scratch)
   else:docker('exec',container,'dropdb','-U',values['ODOO_DB_USER'],scratch)
   receipt['databases'][key]={'app':app,'database':db,'path':str(file),'sha256':hashlib.file_digest(file.open('rb'),'sha256').hexdigest(),'bytes':file.stat().st_size,'tables':before,'scratch_restore_verified':True};private_json(STATE/'logical-receipt.private.json',receipt);print(app+' fresh dump/scratch restore verified '+str(index),flush=True)
 for app,original in [('erpnext','accounting-erpnext_sites'),('odoo','accounting-odoo_filestore')]:
  file=out/(app+'-files.tar.gz')
  if not file.exists():
   with file.open('wb')as stream:
    os.fchmod(stream.fileno(),0o600);subprocess.run([D,'run','--rm','--network','none','--memory','256m','--cpus','1','-v',r['volumes'][original]+':/data:ro','--entrypoint','tar','nginx:1.29-alpine','czf','-','-C','/data','.'],stdout=stream,stderr=subprocess.PIPE,check=True)
  subprocess.run(['tar','tzf',str(file)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
  receipt['archives'][app]={'path':str(file),'sha256':hashlib.file_digest(file.open('rb'),'sha256').hexdigest(),'bytes':file.stat().st_size,'tar_integrity':True};private_json(STATE/'logical-receipt.private.json',receipt)
 receipt['complete']=True;private_json(STATE/'logical-receipt.private.json',receipt);print('Both dataset generations freshly dumped and scratch-restored;matched files archived')
if __name__=='__main__':run()
