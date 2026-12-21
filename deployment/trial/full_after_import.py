"""Run post-import archive/detail/readback tasks after an exact completion guard."""
import argparse
from pathlib import Path
import subprocess
import json
from common import STATE

HERE=Path(__file__).parent;DOCKER=str(HERE/'bin/docker')


def run(args):
    app=args.app;container='accounting-'+app+('-backend-1' if app=='erpnext' else '-app-1');root='/home/frappe/frappe-bench/sites/.full-gdb-20261218' if app=='erpnext' else '/var/lib/odoo/.full-gdb-20261218';state=STATE/'full-gdb-20261218'
    checkpoint=subprocess.check_output([DOCKER,'exec',container,'cat',root+'/'+app+'-checkpoint.json'],text=True);checkpoint=json.loads(checkpoint)
    if checkpoint.get('verified_operation_count')!=19675:raise ValueError('Full native import is not yet verified complete')
    tasks=(['full_archive_'+app+'.py'] if app=='erpnext' else [])+['full_details_'+app+'.py','full_native_refs_'+app+'.py','full_verify_'+app+'.py']
    for name in tasks:
        subprocess.run([DOCKER,'cp',str(HERE/name),container+':'+root+'/'+name],check=True,capture_output=True)
        if app=='odoo':subprocess.run([DOCKER,'exec','--user','root',container,'chown','100:101',root+'/'+name],check=True,capture_output=True)
        prefix='import sys\nsys.path.insert(0,'+repr(root)+')\n'
        command=[DOCKER,'exec','-i',container]+(['/home/frappe/frappe-bench/env/bin/python','-'] if app=='erpnext' else ['odoo','shell','--no-http','-d','accounting_full_gdb_20261218'])
        with (state/(name+'.private.log')).open('w') as log:result=subprocess.run(command,input=prefix+(HERE/name).read_text(),text=True,stdout=log,stderr=subprocess.STDOUT)
        if result.returncode:raise RuntimeError(name+' failed; inspect exact private log before retry')
        print(name+' passed',flush=True)
    names=[app+'-checkpoint.json',app+'-independent-verification.json',app+'-archive-receipt.json',app+'-source-details-receipt.json',app+'-real-refs.json']
    for name in names:subprocess.run([DOCKER,'cp',container+':'+root+'/'+name,str(state/name)],check=True,capture_output=True)
    print(app+' full post-import verification complete')


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--app',choices=['erpnext','odoo'],required=True);run(p.parse_args())
