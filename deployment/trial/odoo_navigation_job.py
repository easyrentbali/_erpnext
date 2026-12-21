"""Read-only native Accounting menu, model/view and company-boundary audit."""
import json
from pathlib import Path

assert env.cr.dbname == 'accounting_trial'
root = env.ref('account.menu_finance')
assert root.name == 'Accounting'
modules = ['om_account_accountant', 'om_dynamic_reports', 'om_account_reconcile',
           'om_account_bank_statement_import', 'om_account_asset', 'om_account_budget',
           'om_recurring_payments', 'om_fiscal_year', 'l10n_id', 'l10n_id_efaktur_coretax']
assert all(env['ir.module.module'].search([('name', '=', name)]).state == 'installed' for name in modules)
capabilities = ['account.move', 'account.payment', 'account.bank.statement',
                'account.asset.asset', 'crossovered.budget', 'recurring.payment', 'account.fiscal.year',
                'account.report.general.ledger', 'account.balance.report', 'accounting.report',
                'account.aged.trial.balance', 'account.cash.flow.report']
results = []
for login, expected_companies in [
        ('internal@team.easyrentbali.com', {1, 2, 3, 4}),
        ('finance.operator@team.easyrentbali.com', {1, 2, 3, 4}),
        ('qa-finance-limited@team.easyrentbali.com', {2, 4})]:
    user = env['res.users'].search([('login', '=', login)])
    assert len(user) == 1 and set(user.company_ids.ids) == expected_companies
    menu_model = env['ir.ui.menu'].with_user(user)
    visible = menu_model._visible_menu_ids()
    menus = menu_model.search([('id', 'child_of', root.id), ('id', 'in', list(visible))])
    assert root.id in menus.ids
    required_labels = {'Invoices', 'Bills', 'Payments', 'Journal Entries', 'Bank Statements',
                       'Bank Reconciliation', 'Reporting', 'Recurring Payments', 'Trial Balance'}
    assert required_labels <= set(menus.mapped('name'))
    views = []
    for model in capabilities:
        target = env[model].with_user(user).with_context(allowed_company_ids=sorted(expected_companies))
        target.check_access('read')
        # Validate real view composition without posting, running a report or
        # creating a transient wizard. Accountant-only configuration menus may
        # legitimately stay hidden to the operator.
        target.get_views([(False, 'form')], options={'toolbar': False})
        views.append(model)
    if expected_companies == {2, 4}:
        for model in ['account.move', 'account.move.line', 'account.payment', 'account.bank.statement',
                      'account.asset.asset', 'crossovered.budget', 'recurring.payment']:
            target = env[model].with_user(user).with_context(allowed_company_ids=[2, 4])
            assert not target.search_count([('company_id', 'in', [1, 3])])
    results.append({'role': 'administrator' if user.id == 2 else 'restricted' if expected_companies == {2, 4} else 'finance',
                    'visible_accounting_menus': len(menus), 'compiled_model_forms': views,
                    'allowed_company_ids': sorted(expected_companies)})
assert not env.ref('om_currency_rate_update.ir_cron_update_currency_rates').active
assert all(company.rate_interval == 'manual' for company in env['res.company'].search([]))
receipt = {'passed': True, 'accounting_root': root.name, 'required_modules': modules, 'roles': results,
           'external_rate_updates': False, 'financial_writes': False}
path = Path('/var/lib/odoo/.accounting-inputs/navigation-acceptance.json')
path.write_text(json.dumps(receipt, indent=2) + '\n')
path.chmod(0o600)
print('NAVIGATION=' + json.dumps(receipt))
env.cr.rollback()
