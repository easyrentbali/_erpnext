"""Run maintained read-only ledger regressions inside the exact deployed images."""
import argparse,json,subprocess
from access import Kube,STATE,ROOT,private_json,TRIAL
def run(app):
 k=Kube();receipt={}
 try:
  for dataset in ['full','original']:
   file=TRIAL/(('full_verify_'+app+'.py')if dataset=='full'else('verify_'+app+'_job.py'))
   if app=='erpnext':command=['/home/frappe/frappe-bench/env/bin/python','-']
   else:command=['odoo','shell','--config=/run/odoo/odoo.conf','--no-http','--workers=0','--max-cron-threads=0','-d','accounting_full_gdb_20261218'if dataset=='full'else'accounting_trial']
   try:
    with file.open('rb')as stream:r=k.kubectl(['-n','accounting-'+app,'exec','-i','deployment/'+app,'-c','backend'if app=='erpnext'else'odoo','--',*command],stdin=stream,capture_output=True)
   except subprocess.CalledProcessError as e:
    log=STATE/(app+'-'+dataset+'-native.log');log.write_bytes((e.stdout or b'')+(e.stderr or b''));log.chmod(0o600);raise RuntimeError(app+' '+dataset+' native verification failed;inspect private log')from None
   log=STATE/(app+'-'+dataset+'-native.log');log.write_bytes(r.stdout+r.stderr);log.chmod(0o600)
   records=[]
   for line in r.stdout.decode().splitlines():
    try:record=json.loads(line.removeprefix('INDEPENDENT_LEDGER='))
    except ValueError:continue
    if isinstance(record,dict):records.append(record)
   assert records,'Missing native verification receipt';receipt[dataset]={'passed':True,'result':records[-1]};private_json(STATE/(app+'-native-verification.private.json'),receipt);print(app,dataset,'native ledger verification passed',flush=True)
 finally:k.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('app',choices=['erpnext','odoo']);run(p.parse_args().app)
