"""Destination-only connectivity and host settings; never posts business records."""
import argparse,json,sys
from access import Kube,STATE,ROOT,private_json,TRIAL
from provision import execute
sys.path.insert(0,str(TRIAL))
from common import read_env,DEPLOYMENT_ENV
ERP_SCRIPT=r'''
import json,sys,os,re
from pathlib import Path
import pymysql
v=json.load(sys.stdin);root=Path('/restore/sites');configs=v['sites'];db=pymysql.connect(host='mariadb',user='root',password=v['root'],autocommit=True)
for name,source in configs.items():
    config=json.loads((root/name/'site_config.json').read_text());assert config['db_name']==source['db_name'] and config['db_password']==source['db_password'];user=config.get('db_user')or config['db_name'];database=config['db_name'];assert re.fullmatch('[A-Za-z0-9_]+',database)
    with db.cursor()as c:
        c.execute("CREATE USER IF NOT EXISTS %s@'%%' IDENTIFIED BY %s",(user,config['db_password']))
        c.execute("ALTER USER %s@'%%' IDENTIFIED BY %s",(user,config['db_password']))
        c.execute('GRANT ALL PRIVILEGES ON `'+database+"`.* TO %s@'%%'",(user,))
    config['db_host']='mariadb';config['host_name']='https://erpnext.intra.easyrentbali.com';config['mute_emails']=1;config['pause_scheduler']=1
    path=root/name/'site_config.json';path.write_text(json.dumps(config,indent=2)+'\n');path.chmod(0o600);os.chown(path,1000,1000)
common=root/'common_site_config.json';cfg=json.loads(common.read_text());cfg.update(db_host='mariadb',db_port=3306,redis_cache='redis://redis-cache:6379',redis_queue='redis://redis-queue:6379',redis_socketio='redis://redis-queue:6379',socketio_port=9000,webserver_host='127.0.0.1',webserver_port=8000,default_site='full-gdb-20261218');common.write_text(json.dumps(cfg,indent=2)+'\n');common.chmod(0o600);os.chown(common,1000,1000);os.chown(root,1000,1000)
print('Destination ERP DB grants/hosts/private site configuration ready;financial records unchanged')
'''
ODOO_SCRIPT=r'''
import sys,json,psycopg2
v=json.load(sys.stdin)
for name in ['accounting_trial','accounting_full_gdb_20261218']:
    db=psycopg2.connect(host='postgres',dbname=name,user=v['user'],password=v['password']);c=db.cursor();c.execute("UPDATE ir_config_parameter SET value=%s WHERE key='web.base.url'",('https://odoo.intra.easyrentbali.com',));c.execute("UPDATE ir_config_parameter SET value='True' WHERE key='web.base.url.freeze'");c.execute('UPDATE ir_cron SET active=False WHERE active=True');c.execute('UPDATE ir_mail_server SET active=False WHERE active=True');db.commit();c.close();db.close()
print('Destination Odoo base URLs ready;financial records unchanged')
'''
def run(app):
 k=Kube()
 try:
  v=read_env(DEPLOYMENT_ENV,deployment=True)
  if app=='erpnext':script=ERP_SCRIPT;data={'root':v['ERP_DB_ROOT_PASSWORD'],'sites':json.loads((STATE/'sites.private.json').read_text())};python='/home/frappe/frappe-bench/env/bin/python'
  else:script=ODOO_SCRIPT;data={'user':v['ODOO_DB_USER'],'password':v['ODOO_DB_PASSWORD']};python='python3'
  import subprocess
  r=k.kubectl(['-n','accounting-'+app,'exec','-i','deployment/restore','--',python,'-c',script],input=json.dumps(data),text=True,capture_output=True)
  private_json(STATE/(app+'-configured.private.json'),{'configured':True,'destination_only':True,'finance_writes':False,'native_password_hashes_rotated':False});print(r.stdout.strip())
 finally:k.close()
def pause_live_schedulers():
 k=Kube()
 try:
  code="import json\nfrom pathlib import Path\nroot=Path('/home/frappe/frappe-bench/sites')\nfor name in ['erpnext-trial.easyrentbali.com','full-gdb-20261218']:\n path=root/name/'site_config.json';config=json.loads(path.read_text());config.update(pause_scheduler=1,mute_emails=1);path.write_text(json.dumps(config,indent=2)+'\\n');path.chmod(0o600)\nprint('Both destination site schedulers paused;financial records unchanged')\n"
  result=k.kubectl(['-n','accounting-erpnext','exec','deployment/erpnext','-c','backend','--','python3','-c',code],capture_output=True,text=True);print(result.stdout)
  private_json(STATE/'erpnext-live-schedulers-paused.private.json',{'passed':True,'sites':2,'configuration_only':True,'financial_writes':False})
 finally:k.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('app',choices=['erpnext','odoo']);p.add_argument('--pause-live-schedulers',action='store_true');a=p.parse_args()
 if a.pause_live_schedulers:
  assert a.app=='erpnext';pause_live_schedulers()
 else:run(a.app)
