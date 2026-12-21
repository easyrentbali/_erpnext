"""Native ERP accounting-label audit and native language cache refresh."""
import json
from pathlib import Path
import re
import frappe

frappe.init(site='erpnext-trial.easyrentbali.com',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
from frappe.translate import clear_cache,get_all_translations
clear_cache()
tr=get_all_translations('id')
doctypes=['Sales Invoice','Purchase Invoice','Payment Entry','Journal Entry','Bank Transaction','Company','Account','Customer','Supplier','Asset','Budget','Accounting Period','ERB Intercompany Rule']
forms={};suspicious=[]
for dt in doctypes:
    labels={f.label for f in frappe.get_meta(dt).fields if f.label and f.fieldtype not in ['HTML','Column Break','Section Break']}
    forms[dt]={'labels':len(labels),'untranslated':sorted(l for l in labels if tr.get(l,l)==l)}
    suspicious.extend({'doctype':dt,'source':l,'translation':tr.get(l,l)} for l in labels if re.match(r'^\d+[.)]\s',tr.get(l,l)))
assert tr['Payments']=='Pembayaran' and not suspicious
checks={'Payments':'Pembayaran','Payment Entry':'Entri Pembayaran','Journal Entry':'Entri Jurnal','Automatic source invoice':'Faktur sumber otomatis','Company Accounting':'Akuntansi Perusahaan'}
assert all(tr[k]==v for k,v in checks.items())
receipt={'passed':True,'forms':forms,'suspicious':suspicious,'corrected_labels':checks,'translation_entries':len(tr),'financial_writes':False}
p=Path('/home/frappe/frappe-bench/sites/.accounting-inputs/label-review.json');p.write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n');p.chmod(0o600)
print('LABEL_REVIEW='+json.dumps(receipt,ensure_ascii=False))
frappe.db.rollback();frappe.destroy()
