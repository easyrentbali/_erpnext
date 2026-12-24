"""Independent source/native accounting, item, allocation and report readback."""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path

ROOT = Path('/var/lib/odoo/.accounting-inputs')
assert env.cr.dbname == 'accounting_trial'
env = env(context={**env.context, 'allowed_company_ids': [1]})
assert env.company.name == 'Zahir Trial - PT EASY RENT BALI MOBILINDO'

def money(value):
    return Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

checkpoint = json.loads((ROOT / 'odoo-checkpoint.json').read_text())
pilot = json.loads((ROOT / 'july-pilot.json').read_text())
expected, operations = defaultdict(lambda: [Decimal(0), Decimal(0)]), {}
for operation in pilot['journals']:
    totals = defaultdict(lambda: [Decimal(0), Decimal(0)])
    for line in operation['lines']:
        for values in [expected[line['account_code']], totals[line['account_code']]]:
            values[0] += money(line['financial']['DEBIT'])
            values[1] += money(line['financial']['KREDIT'])
    operations[operation['operation_id']] = dict(totals)
assert set(operations) == set(checkpoint['operations'])
reverse = {row['move_id']: key for key, row in checkpoint['operations'].items()}
lines = env['account.move.line'].search([('company_id', '=', 1), ('parent_state', '=', 'posted'),
    ('date', '>=', '2026-07-01'), ('date', '<', '2026-08-01')])
actual, by_operation = defaultdict(lambda: [Decimal(0), Decimal(0)]), defaultdict(lambda: defaultdict(lambda: [Decimal(0), Decimal(0)]))
for line in lines:
    assert line.move_id.id in reverse
    for values in [actual[line.account_id.code], by_operation[reverse[line.move_id.id]][line.account_id.code]]:
        values[0] += money(line.debit)
        values[1] += money(line.credit)
assert dict(actual) == dict(expected)
assert {key: dict(value) for key, value in by_operation.items()} == operations
bundle = json.loads((ROOT / 'july-exact-native-payments.json').read_text())
allocation_count, paid, partial = 0, 0, 0
allocated = defaultdict(Decimal)
for event in bundle['events']:
    target = checkpoint['operations'][event['cash_operation_id']]
    payment = env['account.payment'].browse(target['payment_id'])
    assert payment.move_id.id == target['move_id'] and payment.state in ['paid', 'in_process']
    for pair in event['pairs']:
        invoice = env['account.move'].browse(checkpoint['operations'][pair['invoice_operation_id']]['move_id'])
        matched = env['account.partial.reconcile'].search(['|',
            '&', ('debit_move_id.move_id', '=', payment.move_id.id), ('credit_move_id.move_id', '=', invoice.id),
            '&', ('credit_move_id.move_id', '=', payment.move_id.id), ('debit_move_id.move_id', '=', invoice.id)])
        assert sum((money(row.amount) for row in matched), Decimal(0)) == money(pair['amount'])
        allocated[pair['invoice_operation_id']] += money(pair['amount'])
        allocation_count += 1
sales = json.loads((ROOT / 'july-sales-native.json').read_text())['invoices']
others = json.loads((ROOT / 'july-nonsales-native.json').read_text())['operations']
originals = {row['operation_id']: row for row in sales + others}
for operation, amount in allocated.items():
    invoice = env['account.move'].browse(checkpoint['operations'][operation]['move_id'])
    balance = money(originals[operation]['total']) - amount
    assert money(invoice.amount_residual) == balance
    paid += balance == 0
    partial += balance != 0
assert (allocation_count, paid, partial) == (479, 179, 250)
items = {row['source_id']: row for row in json.loads((ROOT / 'masters.json').read_text())['items']}
item_counts = Counter()
for row in sales + others:
    target = checkpoint['operations'][row['operation_id']]
    move = env['account.move'].browse(target['move_id'])
    if move.move_type not in ['out_invoice', 'in_invoice']: continue
    source_lines = row['lines'] if move.move_type == 'out_invoice' else row['items']
    assert len(move.invoice_line_ids) == len(source_lines)
    for source, native in zip(source_lines, move.invoice_line_ids, strict=True):
        assert native.name == (source['description'] or items[source.get('source_item_id', source.get('item_source_id'))]['name'])
        item_counts[move.move_type] += 1
assert dict(item_counts) == {'out_invoice': 986, 'in_invoice': 178}
report_checks = []
options = {'date_preset': 'custom', 'date_from': '2026-07-01', 'date_to': '2026-07-31', 'target_move': 'posted'}
for companies in [[1], [2, 4]]:
    context = {**env.context, 'allowed_company_ids': companies}
    for name in ['general.ledger', 'trial.balance', 'balance.sheet', 'profit.loss', 'cash.flow', 'aged.receivable', 'aged.payable']:
        report_model = env['om.dynamic.report.' + name].with_context(context)
        assert set(report_model._odr_company_ids()) == set(companies)
        report = report_model.om_get_report(options)
        assert report['columns']
        exported = report_model.om_export_data(report['options'])
        assert exported
        if name == 'trial.balance' and companies == [1]:
            assert money(report['total']['values']['debit']) == sum((row[0] for row in expected.values()), Decimal(0))
            assert money(report['total']['values']['credit']) == sum((row[1] for row in expected.values()), Decimal(0))
        if companies == [1] and name in ['balance.sheet', 'profit.loss', 'cash.flow']:
            accounts = {row.code: row for row in env['account.account'].with_context(active_test=False).search([('company_ids', 'in', [1])])}
            if name == 'balance.sheet':
                assets = sum((value[0] - value[1] for code, value in expected.items() if accounts[code].account_type.startswith('asset')), Decimal(0))
                assert money(report['lines'][0]['values']['balance']) == assets
                assert money(report['lines'][1]['values']['balance']) == assets
            elif name == 'profit.loss':
                profit = sum((value[1] - value[0] for code, value in expected.items() if accounts[code].account_type.startswith(('income', 'expense'))), Decimal(0))
                assert money(report['total']['values']['balance']) == profit
            else:
                cash = sum((value[0] - value[1] for code, value in expected.items() if accounts[code].account_type == 'asset_cash'), Decimal(0))
                movement = next(row for row in report['lines'] if row['id'] == 'net_change')
                assert money(movement['values']['balance']) == cash
        report_checks.append({'report': name, 'companies': companies, 'lines': len(report['lines']), 'export_data': True})
import io
import zipfile
exporter = env['om.report.export'].with_context(allowed_company_ids=[2, 4])
file_checks = []
env['ir.config_parameter'].sudo().set_param('report.url', 'http://127.0.0.1:8069')
for file_format in ['xlsx', 'csv', 'pdf']:
    content, filename, mimetype = exporter._om_render_file({'model': 'om.dynamic.report.trial.balance', 'format': file_format,
        'options': options, 'expand_all': True})
    if file_format == 'xlsx':
        with zipfile.ZipFile(io.BytesIO(content)) as archive: assert archive.testzip() is None
    elif file_format == 'pdf':
        from odoo.tools.pdf import PdfReader
        pdf = PdfReader(io.BytesIO(content))
        assert len(pdf.pages) and 'Trial Balance' in ''.join(page.extract_text() for page in pdf.pages)
    else: assert 'QA' in content.decode('utf-8-sig')
    file_checks.append({'format': file_format, 'bytes': len(content), 'valid': True, 'synthetic_companies_only': True})
result = {'source_sha256': pilot['source_sha256'], 'verified_operations': len(operations), 'ledger_lines': len(lines),
    'account_totals_match': True, 'per_operation_totals_match': True, 'source_accounts_with_movements': len(expected),
    'native_payments': len(bundle['events']), 'allocation_count': allocation_count, 'invoice_balances': {'paid': paid, 'partial': partial},
    'item_names_verified': dict(item_counts), 'report_checks': report_checks, 'native_file_exports': file_checks,
    'debit': str(sum((row[0] for row in actual.values()), Decimal(0))), 'credit': str(sum((row[1] for row in actual.values()), Decimal(0))),
    'historical_openings_certified': False}
(ROOT / 'independent-ledger-readback.json').write_text(json.dumps(result, indent=2) + '\n')
(ROOT / 'independent-ledger-readback.json').chmod(0o600)
print('INDEPENDENT_LEDGER=' + json.dumps(result))
env.cr.rollback()
