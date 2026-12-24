"""Stage immutable inputs and run guarded full imports; secrets stay private."""
import argparse
from pathlib import Path
import json
import subprocess
from common import STATE,read_env,DEPLOYMENT_ENV,private_json

HERE=Path(__file__).parent;DOCKER=str(HERE/'bin/docker');SOURCE=STATE/'full-gdb-20261218'


def run(args):
    values=read_env(DEPLOYMENT_ENV,deployment=True)
    summary=json.loads((SOURCE/'full-native-manifest.private.json').read_text())
    if summary['blocked_native'] or summary['native_operation_count']!=summary['dated_monetary_headers']:raise ValueError('Native inventory incomplete')
    for app in [args.app] if args.app else ['odoo','erpnext']:
        container='accounting-'+app+('-backend-1' if app=='erpnext' else '-app-1')
        destination='/home/frappe/frappe-bench/sites/.full-gdb-20261218' if app=='erpnext' else '/var/lib/odoo/.full-gdb-20261218'
        subprocess.run([DOCKER,'exec',container,'mkdir','-p',destination],check=True,capture_output=True)
        files=['masters.json','all-sales-native.json','all-nonsales-native.json','all-exact-native-payments.json','full-native-manifest.private.json']
        for name in files:subprocess.run([DOCKER,'cp',str(SOURCE/name),container+':'+destination+'/'+name],check=True,capture_output=True)
        for name in [app+'_import_job.py','full_import_'+app+'.py']:
            subprocess.run([DOCKER,'cp',str(HERE/name),container+':'+destination+'/'+name],check=True,capture_output=True)
        if app=='odoo':subprocess.run([DOCKER,'exec','--user','root',container,'chown','-R','100:101',destination],check=True,capture_output=True)
        bootstrap={'email':values[('ERP' if app=='erpnext' else 'ODOO')+'_FINANCE_LOGIN'],'password':values[('ERP' if app=='erpnext' else 'ODOO')+'_FINANCE_PASSWORD']}
        prefix='import sys,json\nfrom pathlib import Path\nsys.path.insert(0,'+repr(destination)+')\nBOOTSTRAP=json.loads('+repr(json.dumps(bootstrap))+')\n'
        script=prefix+(HERE/('full_import_'+app+'.py')).read_text()
        command=[DOCKER,'exec','-i']
        if args.masters:command+=['-e','ACCOUNTING_JOB_MODE=masters']
        command+=[container]
        command+=(['/home/frappe/frappe-bench/env/bin/python','-'] if app=='erpnext' else ['odoo','shell','--no-http','-d','accounting_full_gdb_20261218'])
        log=SOURCE/('import-'+app+('-masters' if args.masters else '')+'.private.log')
        with log.open('w') as output:
            result=subprocess.run(command,input=script,text=True,stdout=output,stderr=subprocess.STDOUT)
        if result.returncode:raise RuntimeError('Full '+app+' import failed; exact-operation checkpoint retained')
        print(app+' full import command passed',flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--app',choices=['erpnext','odoo']);p.add_argument('--masters',action='store_true');run(p.parse_args())
