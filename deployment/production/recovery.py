"""Restore the approved cold archive only into new, isolated migration copies."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib
import json
import os
import subprocess
import sys
from access import STATE,private_json,ROOT,TRIAL
sys.path.insert(0,str(TRIAL))
from common import read_env,DEPLOYMENT_ENV
D=str(TRIAL/'bin/docker')
PREFIX='accounting-zeabur-copy-20261221'
VOLUMES={'accounting-erpnext_mariadb':'mariadb','accounting-erpnext_sites':'sites','accounting-erpnext_queue':'queue','accounting-odoo_postgres':'postgres','accounting-odoo_filestore':'filestore','accounting-odoo_config':'config'}
def docker(*args,**kwargs):return subprocess.run([D,*args],check=True,capture_output=True,**kwargs)
def run():
 receipt_path=STATE/'recovery.private.json';receipt=json.loads(receipt_path.read_text()) if receipt_path.exists() else {}
 cold=json.loads((STATE.parent/'cold-backup-latest.private.json').read_text());archive=Path(cold['archive'])
 if hashlib.file_digest(archive.open('rb'),'sha256').hexdigest()!=cold['sha256']:raise ValueError('Cold source checksum differs')
 owned=[x['name'] for x in json.loads((STATE.parent/'shutdown-20261221-before.private.json').read_text())]
 source=json.loads(docker('inspect',*owned).stdout)
 if any(x['State']['Running'] or x['HostConfig']['RestartPolicy']['Name']!='no' for x in source):raise ValueError('Original applications must stay stopped/restart no')
 receipt.update(source_archive=str(archive),source_sha256=cold['sha256'],original_apps_stopped=True,volumes={name:PREFIX+'-'+suffix for name,suffix in VOLUMES.items()})
 for original,name in receipt['volumes'].items():
  result=docker('volume','create','--label','org.easyrent.migration=accounting-20261221',name)
 private_json(receipt_path,receipt)
 if not receipt.get('cold_restored'):
  mounts=[arg for original,name in receipt['volumes'].items() for arg in ['-v',name+':/restore/'+original]]
  with archive.open('rb') as stream:
   subprocess.run([D,'run','--rm','-i','--network','none','--memory','256m','--cpus','1',*mounts,'--entrypoint','tar','nginx:1.29-alpine','xzf','-','-C','/restore'],stdin=stream,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
  receipt['cold_restored']=True;private_json(receipt_path,receipt)
 values=read_env(DEPLOYMENT_ENV,deployment=True)
 def ensure(name,image,vol,mount,envs,command):
  found=subprocess.run([D,'container','inspect',name],capture_output=True)
  if found.returncode:
   env={**os.environ,**envs};args=[D,'run','-d','--name',name,'--network','none','--restart','no','--memory','1g','--cpus','1','--label','org.easyrent.migration=accounting-20261221','-v',vol+':'+mount]
   for key in envs:args+=['-e',key]
   subprocess.run([*args,image,*command],env=env,check=True,capture_output=True)
  else:
   data=json.loads(found.stdout)[0]
   if data['Config'].get('Labels',{}).get('org.easyrent.migration')!='accounting-20261221':raise ValueError('Scratch container ownership differs')
   if not data['State']['Running']:docker('start',name)
 maria=next(x['Image'] for x in source if x['Name']=='/accounting-erpnext-mariadb-1');pg=next(x['Image'] for x in source if x['Name']=='/accounting-odoo-postgres-1')
 ensure(PREFIX+'-mariadb',maria,receipt['volumes']['accounting-erpnext_mariadb'],'/var/lib/mysql',{'MARIADB_ROOT_PASSWORD':values['ERP_DB_ROOT_PASSWORD']},['--innodb-buffer-pool-size=384M','--max-connections=50'])
 ensure(PREFIX+'-postgres',pg,receipt['volumes']['accounting-odoo_postgres'],'/var/lib/postgresql/data',{'POSTGRES_USER':values['ODOO_DB_USER'],'POSTGRES_PASSWORD':values['ODOO_DB_PASSWORD']},[])
 receipt['database_copies_started']=True;receipt['database_images']={'mariadb':maria,'postgres':pg};receipt['containers']={'mariadb':PREFIX+'-mariadb','postgres':PREFIX+'-postgres'};private_json(receipt_path,receipt)
 print('Cold snapshot restored into six new volumes;isolated database copies started;originals remain off')
if __name__=='__main__':run()
