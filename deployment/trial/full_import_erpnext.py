"""Full source import only into the specifically owned new ERPNext site/database."""
from collections import Counter,defaultdict
from decimal import Decimal
import json
import os
from pathlib import Path
import sys
import frappe
import erpnext_import_job as base

ROOT=Path('/home/frappe/frappe-bench/sites/.full-gdb-20261218')
SITE='full-gdb-20261218';COMPANY='PT EBM'
base.ROOT=ROOT;base.SITE=SITE;base.COMPANY=COMPANY
base.BOOTSTRAP=globals().get('BOOTSTRAP',{})


class FullImport(base.ImportJob):
    def __init__(self):
        if frappe.local.site!=SITE or frappe.conf.db_name!='accounting_full_gdb_20261218':raise ValueError('Wrong full-import physical target')
        self.master=json.loads((ROOT/'masters.json').read_text())
        self.sales=json.loads((ROOT/'all-sales-native.json').read_text())['invoices']
        self.others=json.loads((ROOT/'all-nonsales-native.json').read_text())['operations']
        self.payment_bundle=json.loads((ROOT/'all-exact-native-payments.json').read_text());self.events={r['cash_operation_id']:r for r in self.payment_bundle['events']}
        self.summary=json.loads((ROOT/'full-native-manifest.private.json').read_text())
        if self.master['source_sha256']!=base.SHA or self.summary['blocked_native'] or len(self.sales)+len(self.others)!=self.summary['dated_monetary_headers']:raise ValueError('Full financial inventory incomplete')
        self.path=ROOT/'erpnext-checkpoint.json';self.receipt=json.loads(self.path.read_text()) if self.path.exists() else {'source_sha256':base.SHA,'operations':{}}
        self.items={r['source_id']:r for r in self.master['items']};self.accounts={};self.parties={};self.role_parties={'Customer':{},'Supplier':{}};self._saves=0
    def save(self):
        self._saves+=1
        if self._saves%25==0 or not self.path.exists():super().save()
    def verify_allocations(self):
        allocations=defaultdict(Decimal)
        for event in self.events.values():
            doc=self.existing('Payment Entry',event['cash_operation_id']);actual={(r.reference_doctype,r.reference_name):base.money(r.allocated_amount) for r in doc.references};expected={}
            for pair in event['pairs']:
                invoice=self.receipt['operations'][pair['invoice_operation_id']];expected[(invoice['doctype'],invoice['name'])]=base.money(pair['amount']);allocations[pair['invoice_operation_id']]+=base.money(pair['amount'])
            if actual!=expected:raise ValueError('Full native payment allocations differ')
        originals={r['operation_id']:r for r in self.sales+self.others};counts=Counter()
        for operation,amount in allocations.items():
            target=self.receipt['operations'][operation];doc=frappe.get_doc(target['doctype'],target['name']);expected=base.money(originals[operation]['total'])-amount
            if base.money(doc.outstanding_amount)!=expected or expected<0:raise ValueError('Full invoice residual differs')
            counts['paid' if expected==0 else 'partial']+=1
        self.receipt['settlements']={**self.payment_bundle['counts'],**counts};base.ImportJob.save(self)
    def run(self):
        for year in [2025,2026,2027]:
            if not frappe.db.exists('Fiscal Year',str(year)):frappe.get_doc({'doctype':'Fiscal Year','year':str(year),'year_start_date':f'{year}-01-01','year_end_date':f'{year}-12-31'}).insert()
        self.bootstrap(create_qa=False,company_abbr='EBM');self.masters()
        if os.environ.get('ACCOUNTING_JOB_MODE')=='masters':base.ImportJob.save(self);return
        done=0
        for row in self.sales:self.invoice(row);done+=1;self.tick(done)
        for row in self.others:
            if row['document_kind']=='purchase_bill':self.invoice(row,purchase=True);done+=1;self.tick(done)
        for row in self.others:
            if row['document_kind']=='purchase_bill':continue
            event=self.events.get(row['operation_id'])
            self.payment(row,event) if event else self.journal(row)
            done+=1;self.tick(done)
        self.verify_allocations()
        if len(self.receipt['operations'])!=self.summary['native_operation_count']:raise ValueError('Full operation coverage mismatch')
        self.receipt['verified_operation_count']=len(self.receipt['operations']);base.ImportJob.save(self)
    def tick(self,n):
        if n%100==0:print('ERP full import '+str(n)+' / '+str(self.summary['native_operation_count']),flush=True)


frappe.init(site=SITE,sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
try:
    job=FullImport();job.run();print('Full ERP import complete',job.receipt.get('verified_operation_count',job.receipt.get('masters')))
finally:frappe.db.rollback();frappe.destroy()
