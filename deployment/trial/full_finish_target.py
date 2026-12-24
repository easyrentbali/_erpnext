"""Complete guarded opening/illustration setup and repeat independent source readback."""
import argparse
import json
from pathlib import Path
import subprocess
from common import STATE
HERE=Path(__file__).parent;DOCKER=str(HERE/'bin/docker')


def run(args):
 app=args.app;container='accounting-'+app+('-backend-1' if app=='erpnext' else '-app-1');root='/home/frappe/frappe-bench/sites/.full-gdb-20261218' if app=='erpnext' else '/var/lib/odoo/.full-gdb-20261218';state=STATE/'full-gdb-20261218'
 for name in ['opening-policy.private.json','opening-review.private.json']:
  subprocess.run([DOCKER,'cp',str(state/name),container+':'+root+'/'+name],check=True,capture_output=True)
 if app=='odoo':subprocess.run([DOCKER,'exec','--user','root',container,'chown','100:101',root+'/opening-policy.private.json',root+'/opening-review.private.json'],check=True,capture_output=True)
 for name in ['full_opening_'+app+'.py','full_named_setup_'+app+'.py','full_verify_'+app+'.py']:
  subprocess.run([DOCKER,'cp',str(HERE/name),container+':'+root+'/'+name],check=True,capture_output=True)
  if app=='odoo':subprocess.run([DOCKER,'exec','--user','root',container,'chown','100:101',root+'/'+name],check=True,capture_output=True)
  command=[DOCKER,'exec','-i',container]+(['/home/frappe/frappe-bench/env/bin/python','-'] if app=='erpnext' else ['odoo','shell','--no-http','-d','accounting_full_gdb_20261218'])
  with (state/(name+'.private.log')).open('w') as log:
   p=subprocess.run(command,input='import sys\nsys.path.insert(0,'+repr(root)+')\n'+(HERE/name).read_text(),text=True,stdout=log,stderr=subprocess.STDOUT)
  if p.returncode:raise RuntimeError(name+' failed; checkpoint preserved')
  print(name+' passed',flush=True)
 for name in [app+'-opening-receipt.json',app+'-named-illustration.json',app+'-independent-verification.json']:
  subprocess.run([DOCKER,'cp',container+':'+root+'/'+name,str(state/name)],check=True,capture_output=True)


if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--app',choices=['erpnext','odoo'],required=True);run(p.parse_args())
