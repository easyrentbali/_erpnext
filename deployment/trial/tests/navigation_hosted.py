"""Exercise native menu clicks in prepared finance browser sessions."""
import json
from pathlib import Path
import sys
from hosted_acceptance import browser, evaluate, SESSIONS
from common import STATE, private_json


def click(app, role, name):
    snapshot = browser(app, 'snapshot', '-i')
    matches = [(key, value) for key, value in snapshot['refs'].items()
               if value.get('role') == role and value.get('name') == name]
    assert len(matches) == 1, (app, role, name, len(matches))
    browser(app, 'click', '@' + matches[0][0])


def run():
    result = {'passed': False, 'cases': []}
    def erp_label(value):
        return evaluate('erpnext', '__(' + json.dumps(value) + ')')
    def odoo_label(value):
        return {'Accounting':'Akuntansi','Customers':'Pelanggan','Vendors':'Vendor',
                'Invoices':'Faktur','Bills':'Tagihan','Journal Entries':'Entri Jurnal',
                'Bank Statements':'Laporan Bank','Reporting':'Laporan'}.get(value,value)
    # Entry starts at the actual launcher, not a guessed document URL.
    browser('erpnext', 'open', 'https://erpnext-trial.easyrentbali.com/desk')
    browser('erpnext', 'wait', '--fn', "!!window.frappe?.boot && [...document.querySelectorAll('a')].some(a=>a.textContent.trim()===__('Accounting'))")
    click('erpnext', 'link', erp_label('Accounting'))
    browser('erpnext', 'wait', '--fn', "location.pathname.includes('/accounts/Workspaces/Accounting') && !!document.querySelector('a[href*=sales-invoice]')")
    result['cases'].append('ERP-LAUNCHER-ACCOUNTING')
    for label, target in [('Sales Invoice', 'Sales Invoice'), ('Purchase Invoice', 'Purchase Invoice'),
            ('Payment Entry', 'Payment Entry'), ('Journal Entry', 'Journal Entry'),
            ('Bank Transactions', 'Bank Transaction'), ('Assets', 'Asset')]:
        # Asset is also a dock button; role keeps the accounting sidebar link exact.
        browser('erpnext', 'open', 'https://erpnext-trial.easyrentbali.com/desk/accounts/Workspaces/Accounting')
        browser('erpnext', 'wait', '--fn', "!!window.frappe?.boot?.apps_data")
        # A workspace shortcut and sidebar link may share the translated label.
        # Exercise the actual sidebar, rather than choosing an ambiguous name.
        slug=target.lower().replace(' ','-')
        browser('erpnext','click','.body-sidebar a[href="/desk/accounts/'+slug+'"]')
        browser('erpnext', 'wait', '--fn', 'cur_list?.doctype===' + json.dumps(target) + ' && !document.querySelector(".msgprint-dialog.show")')
        result['cases'].append('ERP-MENU-' + target)
    browser('erpnext', 'open', 'https://erpnext-trial.easyrentbali.com/desk/accounts/Workspaces/Accounting')
    browser('erpnext', 'wait', '--fn', "!!window.frappe?.boot?.apps_data")
    click('erpnext', 'link', erp_label('Company Accounting'))
    browser('erpnext', 'wait', '--fn', "location.pathname.endsWith('/erb-company-accounting') && !!document.querySelector('table tbody tr')")
    result['cases'].append('ERP-MENU-COMPANY-DASHBOARD')
    # Odoo's suite must be present in the real app switcher for the operator.
    browser('odoo', 'open', 'https://odoo-trial.easyrentbali.com/odoo')
    browser('odoo', 'wait', '--fn', "!!document.querySelector('.o_main_navbar .o_navbar_apps_menu button')")
    opener = evaluate('odoo', "document.querySelector('.o_navbar_apps_menu button').getAttribute('aria-expanded')")
    if opener != 'true':
        # Native app-picker glyph has no text label in upstream Community.
        snapshot = browser('odoo', 'snapshot', '-i')
        ref = next(key for key, value in snapshot['refs'].items() if value.get('role') == 'button' and value.get('name') == '\ue80d')
        browser('odoo', 'click', '@' + ref)
    click('odoo', 'menuitem', odoo_label('Accounting'))
    browser('odoo', 'wait', '--fn', "!!document.querySelector('.o_account_dashboard_kanban_view, .o_kanban_renderer')")
    result['cases'].append('ODOO-LAUNCHER-ACCOUNTING')
    for group, item, selector in [('Customers', 'Invoices', '.o_list_renderer'),
                                 ('Vendors', 'Bills', '.o_list_renderer'),
                                 ('Accounting', 'Journal Entries', '.o_list_renderer'),
                                 ('Accounting', 'Bank Statements', '.o_list_renderer')]:
        click('odoo', 'button', odoo_label(group))
        click('odoo', 'menuitem', odoo_label(item))
        browser('odoo', 'wait', '--fn', f"!!document.querySelector({json.dumps(selector)}) && !document.querySelector('.o_error_dialog')")
        result['cases'].append('ODOO-MENU-' + item)
    click('odoo', 'button', odoo_label('Reporting'))
    snapshot = browser('odoo', 'snapshot', '-i')
    labels = {value.get('name') for value in snapshot['refs'].values() if value.get('role') == 'menuitem'}
    assert {'Trial Balance', 'Balance Sheet', 'General Ledger', 'Cash Flow Statement', 'Aged Receivable', 'Aged Payable'} <= labels
    result['cases'].append('ODOO-SEVEN-REPORT-ENTRYPOINTS')
    result['passed'] = True
    private_json(STATE / 'navigation-hosted.private.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    run()
