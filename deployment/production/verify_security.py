"""Read-only company isolation and disabled real-company automation checks."""
import argparse,json,subprocess
from access import Kube,STATE,private_json
from common import read_env,DEPLOYMENT_ENV
ERP=r'''
import frappe,json,sys
from pathlib import Path
user=json.load(sys.stdin)['restricted']
for site in ['erpnext-trial.easyrentbali.com','full-gdb-20261218']:
 frappe.init(site=site,sites_path='/home/frappe/frappe-bench/sites');frappe.connect()
 try:
  rows=frappe.get_all('ERB Intercompany Rule',filters={'enabled':1},fields=['source_company','target_company'])
  assert all(r.source_company.startswith('QA ')and r.target_company.startswith('QA ')for r in rows),'Real company automation enabled'
  if site.startswith('erpnext-trial'):
   source=json.loads(Path('/home/frappe/frappe-bench/sites/.accounting-inputs/intercompany-auto.json').read_text());doc=frappe.get_doc('Sales Invoice',source['invoice']);frappe.set_user(user);assert not frappe.has_permission('Sales Invoice','read',doc=doc)
 finally:frappe.db.rollback();frappe.destroy()
print(json.dumps({'passed':True,'restricted_source_company_read_denied':True,'real_company_automation_off':True,'datasets':2}))
'''
ODOO=r'''
import json
from pathlib import Path
rules=env['erb.intercompany.rule'].search([('enabled','=',True)])
assert all(r.source_company_id.name.startswith('QA ')and r.target_company_id.name.startswith('QA ')for r in rules),'Real company automation enabled'
if env.cr.dbname=='accounting_trial':
 source=json.loads(Path('/var/lib/odoo/.accounting-inputs/intercompany-auto.json').read_text());user=env['res.users'].search([('login','=','qa-finance-limited@team.easyrentbali.com')]);assert len(user)==1
 limited=env(user=user.id,context={**env.context,'allowed_company_ids':user.company_ids.ids},su=False)
 try:limited['account.move'].browse(source['invoice_id']).check_access('read')
 except Exception as e:
  from odoo.exceptions import AccessError
  assert isinstance(e,AccessError)
 else:raise AssertionError('Restricted source company readable')
print(json.dumps({'passed':True,'database':env.cr.dbname,'real_company_automation_off':True,'restricted_source_company_read_denied':env.cr.dbname=='accounting_trial'}));env.cr.rollback()
'''
def run(app):
 k=Kube();receipt={}
 try:
  if app=='erpnext':
   v=read_env(DEPLOYMENT_ENV,deployment=True);commands=[('both',['/home/frappe/frappe-bench/env/bin/python','-c',ERP],json.dumps({'restricted':v['ERP_RESTRICTED_LOGIN']}))]
  else:commands=[(db,['odoo','shell','--config=/run/odoo/odoo.conf','--no-http','--workers=0','--max-cron-threads=0','-d',db],ODOO)for db in ['accounting_trial','accounting_full_gdb_20261218']]
  for key,cmd,data in commands:
   try:r=k.kubectl(['-n','accounting-'+app,'exec','-i','deployment/'+app,'-c','backend'if app=='erpnext'else'odoo','--',*cmd],input=data,capture_output=True,text=True)
   except subprocess.CalledProcessError as e:
    log=STATE/(app+'-security-failure.private.log');log.write_text(e.stdout+e.stderr);log.chmod(0o600);raise RuntimeError('Security readback failed;inspect private log')from None
   receipt[key]=json.loads(next(l for l in r.stdout.splitlines()if l.startswith('{')))
  private_json(STATE/(app+'-security.private.json'),receipt);print(app+' native company isolation/real automation guard passed')
 finally:k.close()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('app',choices=['erpnext','odoo']);run(p.parse_args().app)
