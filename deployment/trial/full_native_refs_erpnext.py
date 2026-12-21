"""Read native source identities for real-name browser capture, no mutations."""
import json
from pathlib import Path
import frappe
ROOT=Path('/home/frappe/frappe-bench/sites/.full-gdb-20261218')
frappe.init(site='full-gdb-20261218',sites_path='/home/frappe/frappe-bench/sites');frappe.connect()
try:
    assert frappe.conf.db_name=='accounting_full_gdb_20261218'
    profile=json.loads((ROOT/'real-profile.private.json').read_text());checkpoint=json.loads((ROOT/'erpnext-checkpoint.json').read_text());references={}
    for key in ['budi','partial_invoice','unpaid_invoice','bill','deposit','accrual','original_31210']:
        operation=profile[key]['operation_id'];target=checkpoint['operations'].get(operation)
        if not target:raise ValueError('Profile document not yet imported: '+key)
        doc=frappe.get_doc(target['doctype'],target['name']);references[key]={**target,'company':doc.company,'status':doc.docstatus,'original_reference':profile[key]['reference']}
    references['budi_payment']=checkpoint['operations'][profile['budi_payment']['operation_id']]
    references['budi_customer']=checkpoint['mapping']['parties']['205']
    references['vehicle']={'doctype':'Item','name':frappe.db.get_value('Item',{'custom_zahir_source_id':'zahir:'+checkpoint['source_sha256']+':item:'+profile['vehicle']['source_id']})}
    from frappe.utils import getdate
    for label,filters in [('refund',{'company':'PT EBM','user_remark':['like','%Refund Deposit Tamu:%']})]:
        name=frappe.db.get_value('Journal Entry',filters,'name')
        if not name:raise ValueError('No real refund journal')
        references[label]={'doctype':'Journal Entry','name':name}
    references['accounts']=checkpoint['mapping']['accounts'];target=ROOT/'erpnext-real-refs.json';target.write_text(json.dumps(references,indent=2));target.chmod(0o600);print('Real ERP source references verified',len(references))
finally:frappe.db.rollback();frappe.destroy()
