"""Independent native readback for the walkthrough's exact operation IDs."""
import json
import subprocess
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from common import STATE


def read(app,input_record):
    if app=='erpnext':
        code='''import frappe,json
frappe.init(site='erpnext-trial.easyrentbali.com',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
s=frappe.get_doc('Sales Invoice',NAME);assert s.company=='QA Accounting B' and s.grand_total==1250000
b=frappe.get_doc('Purchase Invoice',s.custom_erb_ic_counterpart) if s.custom_erb_ic_counterpart else None
get_gl=lambda d:frappe.get_all('GL Entry',filters={'voucher_type':d.doctype,'voucher_no':d.name,'is_cancelled':0},fields=['company','account','debit','credit'])
r={'invoice_name':s.name,'invoice_state':s.docstatus,'invoice_company':s.company,'bill_name':b.name if b else None,'bill_state':b.docstatus if b else None,'bill_company':b.company if b else None,'amount':s.grand_total,'ledger_b':get_gl(s),'ledger_a':get_gl(b) if b else [],'receivable':s.outstanding_amount,'payable':b.outstanding_amount if b else None,'source_reference':b.custom_erb_ic_source if b else None}
if b:assert b.company=='QA Accounting A' and b.grand_total==s.grand_total and b.custom_erb_ic_source==s.name
print('DEMO_READ='+json.dumps(r));frappe.db.rollback();frappe.destroy()
'''.replace('NAME',repr(input_record['name']))
    else:
        code='''import json
assert env.cr.dbname=='accounting_trial'
env=env(context={**env.context,'allowed_company_ids':[3,2]})
s=env['account.move'].browse(IDENTITY);assert s.company_id.id==3 and s.amount_total==1250000
b=s.erb_intercompany_counterpart_id
get_gl=lambda d:[{'company':l.company_id.name,'account':l.account_id.display_name,'debit':l.debit,'credit':l.credit} for l in d.line_ids if l.parent_state=='posted']
r={'invoice_name':s.name,'invoice_id':s.id,'invoice_state':s.state,'invoice_company':s.company_id.name,'bill_name':b.name if b else None,'bill_id':b.id if b else None,'bill_state':b.state if b else None,'bill_company':b.company_id.name if b else None,'amount':s.amount_total,'ledger_b':get_gl(s),'ledger_a':get_gl(b) if b else [],'receivable':s.amount_residual,'payable':b.amount_residual if b else None,'source_reference':b.erb_intercompany_source_id.id if b else None}
if b:assert b.company_id.id==2 and b.amount_total==s.amount_total and b.erb_intercompany_source_id==s
print('DEMO_READ='+json.dumps(r));env.cr.rollback()
'''.replace('IDENTITY',str(input_record['id']))
    command=[str(ROOT/'bin/docker'),'exec','-i','accounting-'+app+('-backend-1' if app=='erpnext' else '-app-1')]
    command+=['/home/frappe/frappe-bench/env/bin/python','-'] if app=='erpnext' else ['odoo','shell','--no-http','-d','accounting_trial']
    result=subprocess.run(command,input=code,text=True,capture_output=True,check=True,timeout=60)
    return json.loads(result.stdout.split('DEMO_READ=',1)[1].splitlines()[0])
