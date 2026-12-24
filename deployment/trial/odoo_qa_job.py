"""Synthetic native accounting acceptance in QA companies only."""
from datetime import date
from decimal import Decimal
import json
import os
from pathlib import Path

ROOT = Path("/var/lib/odoo/.accounting-inputs")
env = env(context={**env.context, "allowed_company_ids": [2], "tracking_disable": True,
    "mail_notrack": True, "mail_create_nolog": True})
company = env["res.company"].browse(2)
if company.name != "QA Accounting A":
    raise ValueError("Unexpected QA company")
receipt_path = ROOT / "native-qa.json"
receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {"company_id": 2, "cases": {}}


def case(name, fn):
    if receipt["cases"].get(name, {}).get("passed") and os.environ.get('ACCOUNTING_QA_RECHECK') != '1':
        return
    try:
        with env.cr.savepoint():
            result = fn()
        env.cr.commit()
        receipt["cases"][name] = {"passed": True, **(result or {})}
    except Exception as error:
        receipt["cases"][name] = {"passed": False, "error_type": type(error).__name__, "error": str(error)[:800]}
    receipt_path.write_text(json.dumps(receipt, indent=2, default=str) + "\n")
    receipt_path.chmod(0o600)


def account(code, label, kind, reconcile=False):
    records = env["account.account"].search([("company_ids", "in", [2]), ("code", "=", code)])
    return records or env["account.account"].create({"name": label, "code": code, "account_type": kind,
        "reconcile": reconcile, "company_ids": [(6, 0, [2])]})


accounts = {key: account(*args) for key, args in {
    "bank": ("QA100", "QA Bank", "asset_cash", True), "ar": ("QA110", "QA Receivable", "asset_receivable", True),
    "ap": ("QA210", "QA Payable", "liability_payable", True), "income": ("QA400", "QA Revenue", "income"),
    "expense": ("QA600", "QA Expense", "expense"), "asset": ("QA150", "QA Fixed Asset", "asset_fixed"),
    "depreciation": ("QA151", "QA Accumulated Depreciation", "asset_fixed"), "equity": ("QA300", "QA Equity", "equity")}.items()}
journals = {}
for key, code, kind in [("sale", "QAS", "sale"), ("purchase", "QAP", "purchase"), ("general", "QAG", "general"), ("bank", "QAB", "bank")]:
    journal = env["account.journal"].search([("company_id", "=", 2), ("code", "=", code)])
    if not journal:
        journal = env["account.journal"].create({"name": "QA " + key, "code": code, "type": kind, "company_id": 2,
            **({"default_account_id": accounts["bank"].id} if key == "bank" else {})})
    journals[key] = journal
partner = env["res.partner"].search([("ref", "=", "QA-ACCOUNTING-PARTNER"), ("company_id", "=", 2)])
if not partner:
    partner = env["res.partner"].create({"name": "Synthetic QA Partner", "ref": "QA-ACCOUNTING-PARTNER", "company_id": 2})
partner.write({"property_account_receivable_id": accounts["ar"].id, "property_account_payable_id": accounts["ap"].id})
env.cr.commit()


def invoice_case():
    for kind, ref, amount, account_key, journal_key in [("out_invoice", "QA-SALES-001", 1000, "income", "sale"),
            ("in_invoice", "QA-BILL-001", 500, "expense", "purchase")]:
        move = env["account.move"].search([("company_id", "=", 2), ("ref", "=", ref)])
        if not move:
            move = env["account.move"].create({"company_id": 2, "move_type": kind, "journal_id": journals[journal_key].id,
                "partner_id": partner.id, "date": "2026-07-05", "invoice_date": "2026-07-05", "invoice_date_due": "2026-07-05", "ref": ref,
                "invoice_line_ids": [(0, 0, {"name": "Synthetic QA Service", "quantity": 1, "price_unit": amount,
                    "account_id": accounts[account_key].id, "tax_ids": [(6, 0, [])]})]})
        if move.state == "draft": move.action_post()
        assert move.amount_total == amount and move.state == "posted"
    return {"sales_and_purchase_posted": True}


def payment_case():
    # Refund acceptance settles QA-SALES-001. Keep a distinct, operation-keyed
    # fixture so a recheck cannot mistake that genuine settlement for a broken
    # partial payment, or unreconcile earlier QA documents to force an outcome.
    invoice = env['account.move'].search([('ref', '=', 'QA-PARTIAL-INVOICE-001'), ('company_id', '=', 2)])
    if not invoice:
        original = env['account.move'].search([('ref', '=', 'QA-SALES-001'), ('company_id', '=', 2)])
        invoice = original.copy(default={'ref': 'QA-PARTIAL-INVOICE-001', 'date': '2026-07-05',
                                         'invoice_date': '2026-07-05', 'invoice_date_due': '2026-07-05'})
    if invoice.state == 'draft':
        invoice.action_post()
    method = journals["bank"].inbound_payment_method_line_ids.filtered(lambda x: x.code == "manual")[:1]
    method.payment_account_id = accounts["bank"]
    payment = env["account.payment"].search([("company_id", "=", 2), ("memo", "=", "QA-PARTIAL-ISOLATED-001")])
    if not payment:
        payment = env["account.payment"].create({"company_id": 2, "journal_id": journals["bank"].id,
            "payment_type": "inbound", "partner_type": "customer", "partner_id": partner.id, "amount": 400,
            "date": "2026-07-06", "memo": "QA-PARTIAL-ISOLATED-001", "payment_method_line_id": method.id})
    if payment.state == "draft": payment.action_post()
    debit = invoice.line_ids.filtered(lambda x: x.account_id == accounts["ar"])
    credit = payment.move_id.line_ids.filtered(lambda x: x.account_id == accounts["ar"])
    if not credit.reconciled:
        env["account.partial.reconcile"].create({"debit_move_id": debit.id, "credit_move_id": credit.id,
            "amount": 400, "debit_amount_currency": 400, "credit_amount_currency": 400})
    assert invoice.amount_residual == 600
    return {"payment_id": payment.id, "invoice_residual": invoice.amount_residual}


def refund_case():
    invoice = env["account.move"].search([("ref", "=", "QA-SALES-001"), ("company_id", "=", 2)])
    reversal = env["account.move"].search([("ref", "=", "QA-REFUND-001"), ("company_id", "=", 2)])
    if not reversal:
        reversal = invoice._reverse_moves([{"date": date(2026, 7, 7), "ref": "QA-REFUND-001"}], cancel=False)
    if reversal.state == "draft": reversal.action_post()
    assert reversal.move_type == "out_refund" and reversal.amount_total == 1000
    return {"refund_id": reversal.id, "amount": reversal.amount_total}


def bank_case():
    statement = env["account.bank.statement"].search([("journal_id", "=", journals["bank"].id), ("reference", "=", "qa-statement.qif")])
    if not statement:
        content = b"!Type:Bank\nD08/07/2026\nT-25.00\nPSynthetic QA fee\nNQA-BANK-001\n^\n"
        attachment = env["ir.attachment"].create({"name": "qa-statement.qif", "raw": content})
        wizard = env["account.statement.import"].create({"attachment_ids": [(6, 0, attachment.ids)],
            "journal_id": journals["bank"].id, "date_format": "%d/%m/%Y"})
        action = wizard.action_import()
        statement = env["account.bank.statement"].search(action["domain"])
    assert len(statement.line_ids) == 1 and statement.line_ids.amount == -25, "Imported statement mismatch: " + str([(line.amount, str(line.date)) for line in statement.line_ids])
    line = statement.line_ids
    if not line.is_reconciled:
        line.om_bank_rec_validate({"writeoffs": [{"account_id": accounts["expense"].id, "amount": 25, "name": "Synthetic QA fee"}]})
    assert line.is_reconciled, "Statement remained unreconciled; residual=" + str(line.amount_residual)
    return {"statement_id": statement.id, "imported_lines": 1, "reconciled": True}


def budget_case():
    post = env["account.budget.post"].search([("company_id", "=", 2), ("name", "=", "QA Expenses")])
    if not post: post = env["account.budget.post"].create({"name": "QA Expenses", "company_id": 2, "account_ids": [(6, 0, accounts["expense"].ids)]})
    budget = env["crossovered.budget"].search([("company_id", "=", 2), ("name", "=", "QA July Budget")])
    if not budget:
        budget = env["crossovered.budget"].create({"name": "QA July Budget", "company_id": 2,
            "date_from": "2026-07-01", "date_to": "2026-07-31", "crossovered_budget_line": [(0, 0,
            {"general_budget_id": post.id, "date_from": "2026-07-01", "date_to": "2026-07-31", "planned_amount": -1000})]})
    if budget.state == "draft": budget.action_budget_confirm()
    if budget.state == "confirm": budget.action_budget_validate()
    assert budget.state == "validate" and budget.crossovered_budget_line.planned_amount == -1000
    return {"budget_id": budget.id, "state": budget.state, "actual_amount": budget.crossovered_budget_line.practical_amount}


def asset_case():
    category = env["account.asset.category"].search([("company_id", "=", 2), ("name", "=", "QA Equipment")])
    if not category:
        category = env["account.asset.category"].create({"name": "QA Equipment", "company_id": 2,
            "account_asset_id": accounts["asset"].id, "account_depreciation_id": accounts["depreciation"].id,
            "account_depreciation_expense_id": accounts["expense"].id, "journal_id": journals["general"].id,
            "method": "linear", "method_number": 12, "method_period": 1})
    asset = env["account.asset.asset"].search([("company_id", "=", 2), ("code", "=", "QA-ASSET-001")])
    if not asset:
        asset = env["account.asset.asset"].create({"name": "Synthetic QA Equipment", "code": "QA-ASSET-001",
            "company_id": 2, "category_id": category.id, "value": 1200, "date": "2026-07-01", "method": "linear",
            "method_number": 12, "method_period": 1, "salvage_value": 0})
    if asset.state == "draft": asset.validate()
    if not asset.depreciation_line_ids: asset.compute_depreciation_board()
    line = asset.depreciation_line_ids.sorted("depreciation_date")[:1]
    if not line.move_id: line.create_move(post_move=True)
    if line.move_id.state == "draft": line.move_id.action_post()
    assert line.move_id.state == "posted" and abs(line.amount - 100) < .01, "Depreciation mismatch: " + str({"state": line.move_id.state, "amount": line.amount, "schedule_count": len(asset.depreciation_line_ids)})
    return {"asset_id": asset.id, "schedule_lines": len(asset.depreciation_line_ids), "first_depreciation": line.amount, "posted": True}


def recurrence_case():
    template = env["account.recurring.template"].search([("name", "=", "QA Monthly Receipts"), ("company_id", "=", 2)])
    if not template:
        template = env["account.recurring.template"].create({"name": "QA Monthly Receipts", "company_id": 2,
            "journal_id": journals["bank"].id, "recurring_period": "months", "recurring_interval": 1, "journal_state": "draft"})
        template.action_done()
    recurring = env["recurring.payment"].search([("template_id", "=", template.id), ("partner_id", "=", partner.id)])
    if not recurring:
        recurring = env["recurring.payment"].create({"company_id": 2, "partner_id": partner.id, "template_id": template.id,
            "journal_id": journals["bank"].id, "amount": 10, "payment_type": "inbound", "date_begin": "2026-07-01", "date_end": "2026-09-01"})
    if recurring.state == "draft": recurring.action_done()
    line = recurring.line_ids.sorted("date")[:1]
    if not line.payment_id:
        line.action_create_payment()
    assert len(recurring.line_ids) == 3 and line.payment_id and line.payment_id.state == "draft"
    recurring.action_stop()
    return {"recurrence_id": recurring.id, "scheduled_lines": 3, "generated_draft_payment": line.payment_id.id, "schedule_stopped": True}


def closing_case():
    company.fiscalyear_lock_date = date(2026, 6, 30)
    violated = company._get_violated_lock_dates(date(2026, 6, 29), False, journals["general"])
    assert violated
    return {"fiscal_lock_date": str(company.fiscalyear_lock_date), "prior_period_guard": True}


for name, function in [("QA-INVOICE-BILL", invoice_case), ("QA-PARTIAL-PAYMENT", payment_case),
        ("QA-REFUND", refund_case), ("QA-STATEMENT-RECONCILIATION", bank_case), ("QA-BUDGET", budget_case),
        ("QA-ASSET-DEPRECIATION", asset_case), ("QA-RECURRING-DRAFT", recurrence_case), ("QA-CLOSING", closing_case)]:
    case(name, function)
print("NATIVE_QA=" + json.dumps(receipt))
if not all(row['passed'] for row in receipt['cases'].values()):
    raise AssertionError('Native QA has failed cases; inspect private receipt')
