"""Full source native Odoo import, explicitly isolated from accounting_trial."""
from collections import Counter,defaultdict
from decimal import Decimal
import json
import os
from pathlib import Path
import odoo_import_job as base

ROOT=Path('/var/lib/odoo/.full-gdb-20261218');base.ROOT=ROOT
assert env.cr.dbname=='accounting_full_gdb_20261218'


class FullImport(base.ImportJob):
    def __init__(self,environment):
        if environment.cr.dbname!='accounting_full_gdb_20261218':raise ValueError('Wrong full-import physical target')
        self.env=environment(context={**environment.context,'allowed_company_ids':[1],'tracking_disable':True,'mail_notrack':True,'mail_create_nolog':True})
        self.company=self.env['res.company'].browse(1)
        if self.company.name!='PT EBM':raise ValueError('Wrong company')
        self.masters=json.loads((ROOT/'masters.json').read_text());self.sales=json.loads((ROOT/'all-sales-native.json').read_text())['invoices'];self.others=json.loads((ROOT/'all-nonsales-native.json').read_text())['operations']
        self.payment_bundle=json.loads((ROOT/'all-exact-native-payments.json').read_text());self.events={r['cash_operation_id']:r for r in self.payment_bundle['events']};self.summary=json.loads((ROOT/'full-native-manifest.private.json').read_text())
        if self.masters['source_sha256']!=base.SHA or self.summary['blocked_native'] or len(self.sales)+len(self.others)!=self.summary['dated_monetary_headers']:raise ValueError('Full source inventory incomplete')
        self.checkpoint=ROOT/'odoo-checkpoint.json';self.receipt=json.loads(self.checkpoint.read_text()) if self.checkpoint.exists() else {'source_sha256':base.SHA,'operations':{}};self.accounts={};self.parties={};self.journals={};self._saves=0
    def save(self):
        self._saves+=1
        if self._saves%25==0 or not self.checkpoint.exists():super().save()
    def reconcile(self):
        for event in self.events.values():
            payment=self.lookup('payment',event['cash_operation_id'])
            for pair in event['pairs']:
                invoice=self.get_move(pair['invoice_operation_id']);account=self.accounts[event['control_account']]
                a=invoice.line_ids.filtered(lambda l:l.account_id==account);b=payment.move_id.line_ids.filtered(lambda l:l.account_id==account)
                if len(a)!=1 or len(b)!=1:raise ValueError('Ambiguous full allocation control line')
                debit=a if a.debit else b;credit=b if a.debit else a;expected=base.money(pair['amount'])
                existing=self.env['account.partial.reconcile'].search([('debit_move_id','=',debit.id),('credit_move_id','=',credit.id)])
                if existing and (len(existing)!=1 or base.money(existing.amount)!=expected):raise ValueError('Existing full allocation differs')
                if not existing:self.env['account.partial.reconcile'].create({'debit_move_id':debit.id,'credit_move_id':credit.id,'amount':float(expected),'debit_amount_currency':float(expected),'credit_amount_currency':float(expected)})
            self.env.cr.commit()
        amounts=defaultdict(Decimal)
        for e in self.events.values():
            for pair in e['pairs']:amounts[pair['invoice_operation_id']]+=base.money(pair['amount'])
        originals={r['operation_id']:r for r in self.sales+self.others};counts=Counter()
        for operation,amount in amounts.items():
            expected=base.money(originals[operation]['total'])-amount;move=self.get_move(operation)
            if base.money(move.amount_residual)!=expected or expected<0:raise ValueError('Full residual differs')
            counts['paid' if expected==0 else 'partial']+=1
        self.receipt['settlements']={**self.payment_bundle['counts'],**counts};base.ImportJob.save(self)
    def run(self):
        self.bootstrap_masters()
        if os.environ.get('ACCOUNTING_JOB_MODE')=='masters':base.ImportJob.save(self);return
        n=0
        for row in self.sales:self.invoice(row);n+=1;self.tick(n)
        for row in self.others:
            if row['document_kind']=='purchase_bill':self.invoice(row,True);n+=1;self.tick(n)
        for row in self.others:
            if row['document_kind']=='purchase_bill':continue
            event=self.events.get(row['operation_id']);self.native_payment(row,event) if event else self.journal(row);n+=1;self.tick(n)
        self.reconcile()
        if len(self.receipt['operations'])!=self.summary['native_operation_count']:raise ValueError('Full operation coverage differs')
        self.receipt['verified_operation_count']=len(self.receipt['operations']);base.ImportJob.save(self)
    def tick(self,n):
        if n%100==0:print('Odoo full import '+str(n)+' / '+str(self.summary['native_operation_count']),flush=True)


job=FullImport(env);job.run();print('Full Odoo import complete',job.receipt.get('verified_operation_count',job.receipt.get('masters')))
