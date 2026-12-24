"""Independent SQL readback of new ERP source operations, never changes books."""
from collections import defaultdict
from decimal import Decimal,ROUND_HALF_UP
import json
from pathlib import Path
import frappe
ROOT=Path('/home/frappe/frappe-bench/sites/.full-gdb-20261218')
frappe.init(site='full-gdb-20261218',sites_path='/home/frappe/frappe-bench/sites');frappe.connect()
try:
    assert frappe.conf.db_name=='accounting_full_gdb_20261218'
    source=json.loads((ROOT/'independent-expectations.private.json').read_text())
    results=frappe.db.sql('''SELECT COALESCE(S.custom_zahir_source_id,P.custom_zahir_source_id,J.custom_zahir_source_id,E.custom_zahir_source_id) operation,A.account_number code,G.posting_date,G.debit,G.credit,G.company
      FROM `tabGL Entry` G JOIN `tabAccount` A ON A.name=G.account
      LEFT JOIN `tabSales Invoice` S ON G.voucher_type='Sales Invoice' AND S.name=G.voucher_no
      LEFT JOIN `tabPurchase Invoice` P ON G.voucher_type='Purchase Invoice' AND P.name=G.voucher_no
      LEFT JOIN `tabJournal Entry` J ON G.voucher_type='Journal Entry' AND J.name=G.voucher_no
      LEFT JOIN `tabPayment Entry` E ON G.voucher_type='Payment Entry' AND E.name=G.voucher_no
      WHERE G.is_cancelled=0 AND G.company=%s''',('PT EBM',),as_dict=True)
    actual={};months=defaultdict(lambda:[Decimal(0),Decimal(0)]);accounts=defaultdict(lambda:[Decimal(0),Decimal(0)]);other=0
    for row in results:
        if row.operation not in source['operations']:other+=1;continue
        op=actual.setdefault(row.operation,{'date':str(row.posting_date),'accounts':defaultdict(lambda:[Decimal(0),Decimal(0)])})
        if row.company!='PT EBM' or str(row.posting_date)!=source['operations'][row.operation]['date']:raise ValueError('Wrong native Company/date')
        d=Decimal(str(row.debit)).quantize(Decimal('.01'),ROUND_HALF_UP);c=Decimal(str(row.credit)).quantize(Decimal('.01'),ROUND_HALF_UP)
        for target,key in [(op['accounts'],row.code),(accounts,row.code),(months,str(row.posting_date)[:7])]:target[key][0]+=d;target[key][1]+=c
    if set(actual)!=set(source['operations']):raise ValueError('Missing/extra native operation identities')
    for key,operation in actual.items():
        if {k:list(map(str,v)) for k,v in operation['accounts'].items()}!=source['operations'][key]['accounts']:raise ValueError('Per-operation accounts differ from source: '+key)
    for label,target in [('accounts',accounts),('months',months)]:
        if {k:list(map(str,v)) for k,v in target.items()}!=source[label]:raise ValueError('Native '+label+' totals differ')
    checkpoint=json.loads((ROOT/'erpnext-checkpoint.json').read_text())
    bundle=json.loads((ROOT/'all-exact-native-payments.json').read_text())
    allocated=defaultdict(Decimal);allocation_count=0
    money=lambda v:Decimal(str(v)).quantize(Decimal('.01'),ROUND_HALF_UP)
    for event in bundle['events']:
        target=checkpoint['operations'][event['cash_operation_id']]
        if target['doctype']!='Payment Entry':raise ValueError('Native payment missing')
        doc=frappe.get_doc(target['doctype'],target['name']);expected_refs={}
        for pair in event['pairs']:
            invoice=checkpoint['operations'][pair['invoice_operation_id']]
            key=(invoice['doctype'],invoice['name']);expected_refs[key]=expected_refs.get(key,Decimal(0))+money(pair['amount'])
            allocated[pair['invoice_operation_id']]+=money(pair['amount']);allocation_count+=1
        if {(r.reference_doctype,r.reference_name):money(r.allocated_amount) for r in doc.references}!=expected_refs:raise ValueError('Exact allocation references differ')
    originals={r['operation_id']:r for r in json.loads((ROOT/'all-sales-native.json').read_text())['invoices']+json.loads((ROOT/'all-nonsales-native.json').read_text())['operations']}
    for operation,amount in allocated.items():
        target=checkpoint['operations'][operation];doc=frappe.get_doc(target['doctype'],target['name'])
        if money(doc.outstanding_amount)!=money(originals[operation]['total'])-amount:raise ValueError('Native invoice residual differs')
    if allocation_count!=4412:raise ValueError('Source allocation coverage differs')
    receipt={'passed':True,'physical_database':frappe.conf.db_name,'site':frappe.local.site,'company':'PT EBM','operations':len(actual),'source_allocations':allocation_count,'invoice_residuals_verified':len(allocated),'source_gl_rows':len(results)-other,'other_gl_rows':other,'accounts':len(accounts),'months':len(months),'every_operation_account_date_matches':True,'all_account_and_month_totals_match':True}
    target=ROOT/'erpnext-independent-verification.json';target.write_text(json.dumps(receipt,indent=2));target.chmod(0o600);print(json.dumps(receipt))
finally:frappe.db.rollback();frappe.destroy()
