"""Prepare exactly one new QA invoice per app for the documented UI walkthrough."""
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from common import STATE,private_json

SCRIPTS={
'erpnext': '''import frappe,json
frappe.init(site='erpnext-trial.easyrentbali.com',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
key='QA:DEMO-IC-20261216-B-A-1250000'
names=frappe.get_all('Sales Invoice',filters={'custom_zahir_source_id':key},pluck='name');assert len(names)<=1
if names:doc=frappe.get_doc('Sales Invoice',names[0])
else:
 template=frappe.get_doc('Sales Invoice','ACC-SINV-2026-00790');assert template.company=='QA Accounting B'
 doc=frappe.copy_doc(template);doc.custom_zahir_source_id=key;doc.custom_erb_ic_counterpart=None;doc.inter_company_invoice_reference=None
 doc.posting_date='2026-12-16';doc.due_date='2026-12-31';doc.remarks=key+' | Demo: B pemilik kendaraan, A pengguna. Nilai tanpa pajak. Tidak ada transaksi kendaraan asli.'
 for line in doc.items:line.qty=1;line.rate=1250000;line.description='Sewa kendaraan QA — B pemilik / A pengguna'
 doc.insert();frappe.db.commit()
if doc.docstatus==0:
 for term in doc.payment_schedule:term.due_date='2026-12-31'
 doc.due_date='2026-12-31';doc.save();frappe.db.commit()
assert doc.company=='QA Accounting B' and doc.grand_total==1250000
assert str(doc.due_date)=='2026-12-31'
print('DEMO_INPUT='+json.dumps({'name':doc.name,'state':doc.docstatus,'amount':doc.grand_total,'due_date':str(doc.due_date)}))
frappe.destroy()
''',
'odoo': '''import json
assert env.cr.dbname=='accounting_trial'
env=env(context={**env.context,'allowed_company_ids':[3,2],'tracking_disable':True,'mail_notrack':True,'mail_create_nolog':True})
key='QA-DEMO-IC-20261216-B-A-1250000'
doc=env['account.move'].search([('company_id','=',3),('move_type','=','out_invoice'),('ref','=',key)]);assert len(doc)<=1
if not doc:
 template=env['account.move'].browse(2550);assert template.company_id.name=='QA Accounting B'
 doc=template.copy({'ref':key,'invoice_origin':False,'date':'2026-12-16','invoice_date':'2026-12-16','invoice_date_due':'2026-12-31'})
 for line in doc.invoice_line_ids:line.write({'quantity':1,'price_unit':1250000,'name':'Sewa kendaraan QA — B pemilik / A pengguna'})
 env.cr.commit()
assert doc.company_id.id==3 and doc.amount_total==1250000
print('DEMO_INPUT='+json.dumps({'id':doc.id,'name':doc.name,'state':doc.state,'amount':doc.amount_total,'due_date':str(doc.invoice_date_due)}))
'''}


def run():
    output={}
    for app,script in SCRIPTS.items():
        command=[str(ROOT/'bin/docker'),'exec','-i','accounting-'+app+('-backend-1' if app=='erpnext' else '-app-1')]
        command+=['/home/frappe/frappe-bench/env/bin/python','-'] if app=='erpnext' else ['odoo','shell','--no-http','-d','accounting_trial']
        result=subprocess.run(command,input=script,text=True,capture_output=True,check=True,timeout=60)
        output[app]=json.loads(result.stdout.split('DEMO_INPUT=',1)[1].splitlines()[0])
    private_json(STATE/'proposal-guides/intercompany-demo-inputs.private.json',output)
    print(json.dumps(output))


if __name__=='__main__':run()
