"""Read-only finance entry point, sidebar and native permission regression."""
import json
from pathlib import Path
import frappe

frappe.init(site='erpnext-trial.easyrentbali.com', sites_path='/home/frappe/frappe-bench/sites')
frappe.connect()
from frappe.apps import get_apps, get_default_path
from frappe.boot import get_module_sidebars
from easyrent_multicompany.navigation import has_accounting_access

try:
    results = []
    for user, role in [('Administrator', 'administrator'), ('internal@team.easyrentbali.com', 'finance'),
                       ('qa-finance-limited@team.easyrentbali.com', 'restricted')]:
        frappe.set_user(user)
        assert has_accounting_access()
        apps = get_apps()
        entry = [app for app in apps if app['name'] == 'easyrent_multicompany']
        assert len(entry) == 1 and entry[0]['title'] == 'Accounting'
        assert get_default_path() == '/desk/accounts/Workspaces/Accounting'
        sidebars = get_module_sidebars()
        # The resolved sidebar payload, not an unfiltered base document.
        accounts = sidebars['Accounts']
        rows = accounts['items']
        links = [row.get('link_to') for row in rows]
        assert links.count('erb-company-accounting') == 1
        for required in ['Accounting', 'Sales Invoice', 'Purchase Invoice', 'Payment Entry',
                         'Journal Entry', 'General Ledger', 'Trial Balance', 'Balance Sheet',
                         'Profit and Loss Statement', 'Bank Transaction']:
            assert required in links, required
        assert ('Budget' in links) == bool(frappe.has_permission('Budget', 'read'))
        assert 'Assets' in sidebars and 'Easy Rent Finance' in sidebars
        assert frappe.get_doc('Page', 'erb-company-accounting').is_permitted()
        assert frappe.db.get_value('User', user, 'default_workspace') == 'Accounting'
        if role != 'administrator':
            assert 'System Manager' not in frappe.get_roles()
        results.append({'role': role, 'accounting_app': True, 'default_accounting': True,
                        'accounting_sidebar_items': len(rows), 'company_dashboard_links': 1,
                        'system_manager_granted': False})
    receipt = {'passed': True, 'roles': results, 'financial_writes': False}
    target = Path('/home/frappe/frappe-bench/sites/.accounting-inputs/navigation-acceptance.json')
    target.write_text(json.dumps(receipt, indent=2) + '\n')
    target.chmod(0o600)
    print('NAVIGATION=' + json.dumps(receipt))
finally:
    frappe.db.rollback()
    frappe.destroy()
