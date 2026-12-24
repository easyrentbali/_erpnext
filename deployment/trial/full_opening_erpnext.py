"""Post exact reviewed openings only after the user's explicit holding policy."""
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path
import frappe
ROOT=Path('/home/frappe/frappe-bench/sites/.full-gdb-20261218')
frappe.init(site='full-gdb-20261218',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
try:
    if frappe.conf.db_name!='accounting_full_gdb_20261218':raise ValueError('Wrong opening target')
    policy=json.loads((ROOT/'opening-policy.private.json').read_text());review=json.loads((ROOT/'opening-review.private.json').read_text());checkpoint=json.loads((ROOT/'erpnext-checkpoint.json').read_text())
    if policy.get('choice')!='explicit_migration_holding_contacts' or not policy.get('user_authorized') or policy.get('source_sha256')!=review['source_sha256']:raise ValueError('Opening-party policy not authorized')
    key='zahir:'+review['source_sha256']+':opening:2025-12-31';existing=frappe.db.get_value('Journal Entry',{'custom_zahir_source_id':key})
    accounts=checkpoint['mapping']['accounts'];roles=checkpoint['mapping']['role_parties'];lines=[];expected={};technical={}
    for row in review['accounts']:
        code=row['account_code'];expected[accounts[code]]=[Decimal(row['debit']),Decimal(row['credit'])]
        if code=='21010':
            for source in review['exact_opening_ap_bills']:
                lines.append({'account':accounts[code],'party_type':'Supplier','party':roles['Supplier'][source['party_id']],'debit_in_account_currency':0,'credit_in_account_currency':float(source['amount']),'exchange_rate':1,'user_remark':source['reference']})
            continue
        values={'account':accounts[code],'debit_in_account_currency':float(row['debit']),'credit_in_account_currency':float(row['credit']),'exchange_rate':1}
        if row['account_type'] in ['Receivable','Payable']:
            kind='Customer' if row['account_type']=='Receivable' else 'Supplier';label='Saldo awal GDB - rincian pihak belum tersedia - '+row['account_name'];sourceid=key+':holding:'+code
            name=frappe.db.get_value(kind,{'custom_zahir_source_id':sourceid})
            if not name:
                record={'doctype':kind,'custom_zahir_source_id':sourceid,'custom_gdb_reference':'MIGRATION HOLDING '+code,'custom_gdb_source_details':json.dumps({'technical_migration_label':True,'not_a_real_source_party':True,'source_account':code,'user_policy':policy,'missing_source_party_breakdown':True})}
                if kind=='Customer':record.update(customer_name=label,customer_type='Company',customer_group='Zahir Customers',territory='All Territories')
                else:record.update(supplier_name=label,supplier_type='Company',supplier_group='Zahir Suppliers')
                name=frappe.get_doc(record).insert().name
            values.update(party_type=kind,party=name);technical[code]={'doctype':kind,'name':name}
        lines.append(values)
    if existing:doc=frappe.get_doc('Journal Entry',existing)
    else:doc=frappe.get_doc({'doctype':'Journal Entry','company':'PT EBM','posting_date':'2025-12-31','voucher_type':'Journal Entry','is_opening':'Yes','user_remark':'Saldo awal asli GDB per31Des2025. Rincian3pihak belum tercatat memakai holding migrasi sesuai pilihan pengguna; bukan pelanggan/vendor baru sebenarnya.','accounts':lines,'custom_zahir_source_id':key,'custom_gdb_reference':'SALDO AWAL GDB 2025-12-31','custom_gdb_source_details':json.dumps({'source':review,'authorization':policy},indent=2)}).insert()
    if doc.docstatus==0:doc.submit()
    if doc.docstatus!=1:raise ValueError('Opening not submitted')
    actual=defaultdict(lambda:[Decimal(0),Decimal(0)])
    for r in frappe.get_all('GL Entry',filters={'voucher_type':'Journal Entry','voucher_no':doc.name,'is_cancelled':0},fields=['account','debit','credit','posting_date','company']):
        if r.company!='PT EBM' or str(r.posting_date)!='2025-12-31':raise ValueError('Opening native identity differs')
        actual[r.account][0]+=Decimal(str(r.debit)).quantize(Decimal('.01'));actual[r.account][1]+=Decimal(str(r.credit)).quantize(Decimal('.01'))
    if dict(actual)!=expected:raise ValueError('Opening GL differs from source balances')
    frappe.db.commit();receipt={'passed':True,'journal_entry':doc.name,'source_opening_accounts':len(expected),'all_amounts_match':True,'technical_holding_contacts':technical,'user_policy':policy,'historical_party_detail_pending':True};target=ROOT/'erpnext-opening-receipt.json';target.write_text(json.dumps(receipt,indent=2));target.chmod(0o600);print('Reviewed opening balances posted and verified',doc.name)
finally:frappe.db.rollback();frappe.destroy()
