"""Native QA intercompany probe; manual bill is explicitly not automation.
Execute in owned Odoo shell with IC_PHASE=draft or post. No module is installed.
"""
import hashlib
import json
import os
from pathlib import Path

assert env.cr.dbname == 'accounting_trial'
env = env(context={**env.context, 'allowed_company_ids': [2, 3], 'tracking_disable': True, 'mail_notrack': True, 'mail_create_nolog': True})
A, B = env['res.company'].browse(2), env['res.company'].browse(3)
assert A.name == 'QA Accounting A' and B.name == 'QA Accounting B'
KEY = 'QA-IC-VEHICLE-20261216-B-A-001'
AMOUNT = 1000000
path = Path('/var/lib/odoo/.accounting-inputs/intercompany-vehicle.json')
receipt = json.loads(path.read_text()) if path.exists() else {'operation': KEY, 'phases': {}}


def source_digest():
    assert env['res.company'].browse(1).name.startswith('Zahir Trial')
    env.cr.execute('SELECT id,write_date,account_id,debit,credit,move_id,company_id FROM account_move_line WHERE company_id=%s ORDER BY id', (1,))
    rows = env.cr.fetchall()
    assert len(rows) < 10000
    return {'rows': len(rows), 'sha256': hashlib.sha256(json.dumps(rows, default=str).encode()).hexdigest()}


def find_move(company, ref, kind):
    rows = env['account.move'].with_company(company).search([('company_id', '=', company.id), ('ref', '=', ref), ('move_type', '=', kind)])
    assert len(rows) <= 1, 'Duplicate operation identity'
    return rows


def account(company, code, label, kind):
    ctx = env['account.account'].with_company(company)
    row = ctx.search([('company_ids', 'in', [company.id]), ('code', '=', code)])
    return row or ctx.create({'code': code, 'name': label, 'account_type': kind, 'company_ids': [(6, 0, [company.id])]})


def native_account(company, kind):
    row = env['account.account'].with_company(company).search([('company_ids', 'in', [company.id]), ('account_type', '=', kind)], limit=1)
    assert row
    return row


def journal(company, kind):
    rows = env['account.journal'].with_company(company).search([('company_id', '=', company.id), ('type', '=', kind)], limit=1)
    assert rows
    return rows


def gl(move):
    # Draft account.move.line records are not posted ledger entries.
    return [{'company': l.company_id.name, 'account': l.account_id.display_name, 'debit': l.debit, 'credit': l.credit,
        'partner': l.partner_id.name, 'type': l.account_id.account_type} for l in move.line_ids if l.parent_state == 'posted']


try:
    before = source_digest()
    assert 'source_before' not in receipt or receipt['source_before'] == before
    receipt['source_before'] = before
    assert A.currency_id.name == B.currency_id.name == 'IDR'
    phase = os.environ.get('IC_PHASE', 'draft')
    if phase == 'draft':
        income = account(B, 'QAIC400', 'QA Intercompany Vehicle Rental Income', 'income')
        expense = account(A, 'QAIC600', 'QA Intercompany Vehicle Rental Expense', 'expense')
        A.partner_id.with_company(B).property_account_receivable_id = native_account(B, 'asset_receivable')
        B.partner_id.with_company(A).property_account_payable_id = native_account(A, 'liability_payable')
        invoice = find_move(B, KEY, 'out_invoice')
        if not invoice:
            invoice = env['account.move'].with_company(B).create({'company_id': B.id, 'move_type': 'out_invoice', 'ref': KEY,
                'journal_id': journal(B, 'sale').id, 'partner_id': A.partner_id.id, 'date': '2026-12-16', 'invoice_date': '2026-12-16',
                'invoice_date_due': '2026-12-16', 'invoice_line_ids': [(0, 0, {'name': 'QA vehicle hire: B owner / A user', 'quantity': 1,
                    'price_unit': AMOUNT, 'account_id': income.id, 'tax_ids': [(6, 0, [])]})]})
        if invoice.state == 'draft': invoice.action_post()
        assert invoice.company_id == B and invoice.partner_id == A.partner_id and invoice.amount_total == AMOUNT
        if 'automatic_after_invoice_submit' not in receipt:
            # Exact source references plus all matching A/B bill identities are inspected.
            candidates = env['account.move'].with_company(A).search([('company_id', '=', A.id), ('move_type', '=', 'in_invoice'),
                ('partner_id', '=', B.partner_id.id), '|', ('ref', 'in', [KEY, invoice.name]), ('invoice_origin', '=', invoice.name)])
            receipt['automatic_after_invoice_submit'] = bool(candidates)
            receipt['automatic_counterparts'] = candidates.ids
        bill = find_move(A, KEY + ':MANUAL-BILL', 'in_invoice')
        if not bill:
            bill = env['account.move'].with_company(A).create({'company_id': A.id, 'move_type': 'in_invoice', 'ref': KEY + ':MANUAL-BILL',
                'invoice_origin': invoice.name, 'journal_id': journal(A, 'purchase').id, 'partner_id': B.partner_id.id,
                'date': '2026-12-16', 'invoice_date': '2026-12-16', 'invoice_date_due': '2026-12-16',
                'invoice_line_ids': [(0, 0, {'name': 'QA vehicle hire: B owner / A user — MANUAL counterpart test', 'quantity': 1,
                    'price_unit': AMOUNT, 'account_id': expense.id, 'tax_ids': [(6, 0, [])]})]})
        assert bill.state == 'draft' and bill.amount_total == AMOUNT and not gl(bill)
        assert sum(l.debit for l in invoice.line_ids if l.account_id.account_type == 'asset_receivable') == AMOUNT
        assert sum(l.credit for l in invoice.line_ids if l.account_id == income) == AMOUNT
        receipt['phases']['draft'] = {'passed': True, 'invoice_id': invoice.id, 'invoice': invoice.name, 'invoice_company': B.name,
            'invoice_gl': gl(invoice), 'bill_id': bill.id, 'bill': bill.name, 'bill_company': A.name, 'bill_amount': bill.amount_total,
            'bill_state': 'Draft', 'bill_posted_gl_rows': 0, 'source_reference': bill.invoice_origin,
            'counterpart_creation': 'Separate manual bill fixture; no installed native automatic counterpart module',
            'installed_intercompany_modules': env['ir.module.module'].search([('name', 'ilike', 'inter_company'), ('state', '=', 'installed')]).mapped('name')}
    elif phase == 'post':
        finance = env['res.users'].search([('login', '=', 'finance.operator@team.easyrentbali.com')])
        assert len(finance) == 1 and not finance.has_group('base.group_system')
        env = env(user=finance.id, su=False)
        assert not env.su
        A, B = env['res.company'].browse(2), env['res.company'].browse(3)
        invoice = find_move(B, KEY, 'out_invoice');bill = find_move(A, KEY + ':MANUAL-BILL', 'in_invoice')
        assert invoice and bill and bill.invoice_origin == invoice.name
        if bill.state == 'draft': bill.action_post()
        assert bill.state == invoice.state == 'posted'
        assert invoice.amount_residual == bill.amount_residual == AMOUNT
        assert len(gl(bill)) == 2 and sum(l.debit for l in bill.line_ids if l.account_id.account_type == 'expense') == AMOUNT
        assert sum(l.credit for l in bill.line_ids if l.account_id.account_type == 'liability_payable') == AMOUNT
        assert all(l.company_id == A for l in bill.line_ids) and all(l.company_id == B for l in invoice.line_ids)
        receipt['phases']['posted'] = {'passed': True, 'invoice_id': invoice.id, 'invoice': invoice.name, 'bill_id': bill.id, 'bill': bill.name,
            'bill_state': 'Posted', 'bill_gl': gl(bill), 'receivable': invoice.amount_residual, 'payable': bill.amount_residual,
            'matched': True, 'single_input_automation': False, 'retry_operation_count': len(find_move(A, KEY + ':MANUAL-BILL', 'in_invoice')), 'approved_by': finance.login, 'system_administrator': False}
    else: raise ValueError('Unknown phase')
    assert source_digest() == before
    receipt['source_unchanged'] = True
    env.cr.commit()
    path.write_text(json.dumps(receipt, indent=2, default=str)+'\n');path.chmod(0o600)
    print('INTERCOMPANY='+json.dumps(receipt, default=str))
except Exception:
    env.cr.rollback()
    raise
