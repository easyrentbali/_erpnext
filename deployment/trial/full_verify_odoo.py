"""Independent new Odoo native ledger readback against complete source controls."""
from collections import defaultdict
from decimal import Decimal,ROUND_HALF_UP
import json
from pathlib import Path
assert env.cr.dbname=='accounting_full_gdb_20261218'
ROOT=Path('/var/lib/odoo/.full-gdb-20261218');source=json.loads((ROOT/'independent-expectations.private.json').read_text())
env.cr.execute('''SELECT M.ref,L.date,A.code_store->>%s,L.debit,L.credit,M.state,M.company_id FROM account_move_line L JOIN account_move M ON M.id=L.move_id JOIN account_account A ON A.id=L.account_id WHERE M.company_id=1''',('1',))
actual={};accounts=defaultdict(lambda:[Decimal(0),Decimal(0)]);months=defaultdict(lambda:[Decimal(0),Decimal(0)]);other=0;count=0
for operation,date,code,debit,credit,status,company in env.cr.fetchall():
    if operation not in source['operations']:other+=1;continue
    if status!='posted' or company!=1 or str(date)!=source['operations'][operation]['date']:raise ValueError('Wrong native status/company/date')
    row=actual.setdefault(operation,defaultdict(lambda:[Decimal(0),Decimal(0)]));d=Decimal(str(debit)).quantize(Decimal('.01'),ROUND_HALF_UP);c=Decimal(str(credit)).quantize(Decimal('.01'),ROUND_HALF_UP)
    for target,key in [(row,code),(accounts,code),(months,str(date)[:7])]:target[key][0]+=d;target[key][1]+=c
    count+=1
if set(actual)!=set(source['operations']):raise ValueError('Native operations incomplete')
for key,row in actual.items():
    if {k:list(map(str,v)) for k,v in row.items()}!=source['operations'][key]['accounts']:raise ValueError('Per-operation GL differs: '+key)
for label,target in [('accounts',accounts),('months',months)]:
    if {k:list(map(str,v)) for k,v in target.items()}!=source[label]:raise ValueError('Native '+label+' totals differ')
checkpoint=json.loads((ROOT/'odoo-checkpoint.json').read_text());bundle=json.loads((ROOT/'all-exact-native-payments.json').read_text())
allocated=defaultdict(Decimal);allocation_count=0
money=lambda v:Decimal(str(v)).quantize(Decimal('.01'),ROUND_HALF_UP)
for event in bundle['events']:
    payment=env['account.payment'].browse(checkpoint['operations'][event['cash_operation_id']]['payment_id'])
    if payment.state not in ['paid','in_process']:raise ValueError('Native payment state differs')
    for pair in event['pairs']:
        invoice=env['account.move'].browse(checkpoint['operations'][pair['invoice_operation_id']]['move_id'])
        matched=env['account.partial.reconcile'].search(['|','&',('debit_move_id.move_id','=',payment.move_id.id),('credit_move_id.move_id','=',invoice.id),'&',('credit_move_id.move_id','=',payment.move_id.id),('debit_move_id.move_id','=',invoice.id)])
        if sum((money(r.amount) for r in matched),Decimal(0))!=money(pair['amount']):raise ValueError('Source exact allocation differs')
        allocated[pair['invoice_operation_id']]+=money(pair['amount']);allocation_count+=1
originals={r['operation_id']:r for r in json.loads((ROOT/'all-sales-native.json').read_text())['invoices']+json.loads((ROOT/'all-nonsales-native.json').read_text())['operations']}
for operation,amount in allocated.items():
    invoice=env['account.move'].browse(checkpoint['operations'][operation]['move_id'])
    if money(invoice.amount_residual)!=money(originals[operation]['total'])-amount:raise ValueError('Native invoice residual differs')
if allocation_count!=4412:raise ValueError('Source allocation coverage differs')
receipt={'passed':True,'physical_database':env.cr.dbname,'company':'PT EBM','operations':len(actual),'source_allocations':allocation_count,'invoice_residuals_verified':len(allocated),'source_gl_rows':count,'other_gl_rows':other,'accounts':len(accounts),'months':len(months),'every_operation_account_date_matches':True,'all_account_and_month_totals_match':True}
target=ROOT/'odoo-independent-verification.json';target.write_text(json.dumps(receipt,indent=2));target.chmod(0o600);print(json.dumps(receipt));env.cr.rollback()
