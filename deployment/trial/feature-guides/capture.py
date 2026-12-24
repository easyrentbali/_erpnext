"""Capture real native feature screens in owned, authenticated QA sessions.

No application server, source posting, external delivery or inference is used.
Odoo's native new form can autosave a draft; discard the owned focus example.
Screens of empty/partial functions are labelled as such by the feature inventory.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from common import STATE, private_json
from hosted_acceptance import browser, evaluate, SESSIONS

OUT = STATE / 'proposal-guides'
COMPANY = 'QA Accounting A'


def erp_list(doctype):
    evaluate('erpnext', '(async()=>{await frappe.set_route("List",' + json.dumps(doctype) + ');return true})()')
    browser('erpnext', 'wait', '--fn', 'window.cur_list?.doctype===' + json.dumps(doctype) + ' && Array.isArray(cur_list.data) && !!cur_list.$result?.get(0)?.isConnected')


def erp_form(doctype, name):
    evaluate('erpnext', '(async()=>{await frappe.set_route("Form",' + json.dumps(doctype) + ',' + json.dumps(name) + ');return true})()')
    browser('erpnext', 'wait', '--fn', 'window.cur_frm?.doc?.name===' + json.dumps(name) + ' && !document.querySelector(".freeze.show")')


def erp_report(name):
    evaluate('erpnext', '(async()=>{await frappe.set_route("query-report",' + json.dumps('ERB Multi Company ' + name) + ');return true})()')
    browser('erpnext', 'wait', '--fn', 'frappe.query_report?.report_name===' + json.dumps('ERB Multi Company ' + name) + ' && Array.isArray(frappe.query_report.data) && frappe.query_report.data.length>0')


def erp_screens():
    browser('erpnext', 'open', 'https://erpnext-trial.easyrentbali.com/desk/accounts/Workspaces/Accounting')
    browser('erpnext', 'wait', '--fn', '!!window.easyrentCompanyScope')
    evaluate('erpnext', "(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['QA Accounting A'],posting_company:'QA Accounting A'}});await easyrentCompanyScope.load();return true})()")
    lookup_specs = {
        'account': ('Account', {'company': COMPANY, 'account_name': 'QA Bank'}),
        'asset': ('Asset', {'company': COMPANY, 'asset_name': 'Synthetic QA Equipment'}),
        'invoice': ('Sales Invoice', {'custom_zahir_source_id': 'QA:PARTIAL-INVOICE-A'}),
        'payment': ('Payment Entry', {'custom_zahir_source_id': 'QA:PARTIAL-A'}),
        'period': ('Accounting Period', {'company': COMPANY}),
    }
    def lookup(key):
        doctype, filters = lookup_specs[key]
        return evaluate('erpnext', '(async()=>{const r=await frappe.db.get_value(' + json.dumps(doctype) + ',' + json.dumps(filters) + ',"name");return r.message.name})()')
    def home():
        browser('erpnext', 'open', 'https://erpnext-trial.easyrentbali.com/desk/accounts/Workspaces/Accounting')
        browser('erpnext', 'wait', '--fn', "!!document.querySelector('button[aria-label=Reports]')")
    def focus():
        evaluate('erpnext', "(async()=>{await frappe.new_doc('Sales Invoice',{company:'QA Accounting A'});return true})()")
        browser('erpnext', 'wait', '--fn', "window.cur_frm?.doctype==='Sales Invoice' && cur_frm.doc.company==='QA Accounting A'")
        browser('erpnext', 'click', 'input[data-fieldname="customer"]')
        browser('erpnext', 'fill', 'input[data-fieldname="customer"]', 'Synthetic')
        browser('erpnext', 'wait', '--fn', "cur_frm.fields_dict.customer.awesomplete_term==='Synthetic' && cur_frm.fields_dict.customer.awesomplete.opened")
    def tax_template():
        evaluate('erpnext', "(async()=>{await frappe.new_doc('Sales Taxes and Charges Template',{company:'QA Accounting A'});return true})()")
        browser('erpnext', 'wait', '--fn', "window.cur_frm?.doctype==='Sales Taxes and Charges Template' && cur_frm.doc.company==='QA Accounting A'")
    def sidebar():
        home()
        if evaluate('erpnext', "document.querySelector('button[aria-label=Reports]').getAttribute('aria-expanded')") == 'false':
            browser('erpnext', 'click', 'button[aria-label="Reports"]')
    def multi():
        evaluate('erpnext', "(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['QA Accounting A','QA Accounting C'],posting_company:'QA Accounting A'}});await easyrentCompanyScope.load();return true})()")
        evaluate('erpnext', "(async()=>{await frappe.set_route('erb-company-accounting');return true})()")
        browser('erpnext', 'wait', '--fn', "document.title==='Company Accounting' && !!document.querySelector('table tbody tr')")
        evaluate('erpnext', "[...document.querySelectorAll('button')].find(x=>x.textContent.trim()==='Refresh').click()")
        browser('erpnext', 'wait', '--fn', "document.querySelectorAll('table tbody tr').length===2 && !document.querySelector('table tbody').innerText.includes('QA Accounting B')")
    def restricted():
        multi()
        evaluate('erpnext', '(async()=>{await easyrentCompanyScope.choose();return true})()')
        browser('erpnext', 'wait', '--fn', '!!window.cur_dialog?.fields_dict?.viewing && !!document.querySelector(".modal.show")')
        choices = evaluate('erpnext', "window.cur_dialog.fields_dict.viewing.df.options.map(x=>x.value)")
        assert set(choices) == {'QA Accounting A', 'QA Accounting C'}, 'Restricted role required for this capture'
        browser('erpnext', 'click', '.modal.show input[data-fieldname="posting"]')
        browser('erpnext', 'wait', '--fn', 'window.cur_dialog.fields_dict.posting.awesomplete.opened')
        choices = evaluate('erpnext', "window.cur_dialog.fields_dict.posting.awesomplete._list.filter(x=>!x.value.endsWith('__link_option')).map(x=>x.value)")
        assert set(choices) == {'QA Accounting A', 'QA Accounting C'}
    return {
      'focus': ('Customer suggestions on focus', 'Accounts → Sales Invoice → New → Customer', focus),
      'sidebar': ('Accounting navigation', 'Accounts → Reports', sidebar),
      'accounts': ('Native account configuration', 'Accounts → Chart of Accounts → QA Bank', lambda: erp_form('Account', lookup('account'))),
      'journals': ('Journal entries', 'Accounts → Journal Entry', lambda: erp_list('Journal Entry')),
      'invoices': ('Native partial-payment invoice', 'Accounts → Sales Invoice → synthetic invoice', lambda: erp_form('Sales Invoice', lookup('invoice'))),
      'payments': ('Native payment and allocation', 'Accounts → Payment Entry → synthetic receipt', lambda: erp_form('Payment Entry', lookup('payment'))),
      'banking': ('Bank transactions and reconciliation', 'Accounts → Bank Transactions', lambda: erp_list('Bank Transaction')),
      'statements': ('Profit and loss', 'Companies → Reports → Profit and Loss Statement', lambda: erp_report('Profit and Loss Statement')),
      'ledger': ('General ledger', 'Companies → Reports → General Ledger', lambda: erp_report('General Ledger')),
      'ageing': ('Receivable ageing', 'Companies → Reports → Accounts Receivable', lambda: erp_report('Accounts Receivable')),
      'contacts': ('Synthetic customer master', 'Selling → Customer → Synthetic QA Customer', lambda: erp_form('Customer', 'Synthetic QA Customer')),
      'items': ('Native item master', 'Stock → Item → QA-ASSET-001', lambda: erp_form('Item', 'QA-ASSET-001')),
      'prices': ('Available price-list screen', 'Selling → Price List', lambda: erp_list('Price List')),
      'terms': ('Available payment-term templates', 'Accounts → Setup → Payment Terms Template', lambda: erp_list('Payment Terms Template')),
      'quotation': ('Available quotation screen; no configured example', 'Selling → Quotation', lambda: erp_list('Quotation')),
      'company': ('Synthetic company configuration', 'Accounts → Setup → Company → QA Accounting A', lambda: erp_form('Company', COMPANY)),
      'stock': ('Available serial-number screen; no rental setup', 'Stock → Serial No', lambda: erp_list('Serial No')),
      'appointments': ('Basic Appointment screen; no service-booking configuration', 'Search → Appointment', lambda: erp_list('Appointment')),
      'multi': ('Company accounting dashboard', 'Accounts → Company Accounting', multi),
      'tax': ('Tax-template configuration; unsaved QA example', 'Accounts → Taxes → Sales Taxes and Charges Template → New', tax_template),
      'assets': ('Native QA asset/depreciation', 'Accounts → Assets → synthetic asset', lambda: erp_form('Asset', lookup('asset'))),
      'budgets': ('Native budget', 'Accounts → Budgeting → Budget', lambda: erp_list('Budget')),
      'recurring': ('Recurring documents, execution disabled', 'Accounts → Recurring Documents', lambda: erp_list('Auto Repeat')),
      'closing': ('Closed QA accounting period', 'Accounts → Accounting Periods', lambda: erp_form('Accounting Period', lookup('period'))),
      'restricted': ('Restricted company choices: A+C only', 'Companies → Viewing companies and posting company', restricted),
    }


def odoo_screens():
    browser('odoo', 'open', 'https://odoo-trial.easyrentbali.com/odoo/accounting')
    browser('odoo', 'wait', '--fn', '!!document.querySelector(".o_main_navbar")')
    evaluate('odoo', "(()=>{document.cookie='cids=2; path=/';return true})()")
    browser('odoo', 'reload')
    browser('odoo', 'wait', '--fn', '!!document.querySelector(".o_main_navbar")')
    rows = json.loads((OUT / 'odoo-guide-menus.private.log').read_text().split('MENUS=', 1)[1])
    def action(title, model=None, tag=None):
        candidates = [r for r in rows if r['label'] == title and (not model or r['model'] == model) and (not tag or r['tag'] == tag)]
        if len(candidates) != 1:
            raise ValueError('Ambiguous native menu for ' + title)
        return candidates[0]
    def show(row):
        browser('odoo', 'open', 'https://odoo-trial.easyrentbali.com/odoo/action-' + str(row['action_id']))
        browser('odoo', 'wait', '--fn', "!!document.querySelector('.o_list_renderer, .o_form_renderer, .o_kanban_renderer, .o_omr_report table') && !document.querySelector('.o_error_dialog')")
    mapping = {
      'accounts': action('Chart of Accounts', 'account.account'),
      'journals': action('Journal Entries', 'account.move'),
      'invoices': action('Invoices', 'account.move'),
      'payments': next(r for r in rows if r['label'] == 'Payments' and '/Customers/' in r['menu']),
      'banking': action('Bank Statements', 'account.bank.statement'),
      'statements': action('Balance Sheet', tag='om_report'),
      'ledger': action('Trial Balance', tag='om_report'),
      'ageing': action('Aged Receivable', tag='om_report'),
      'contacts': action('Customers', 'res.partner'),
      'items': next(r for r in rows if r['label'] == 'Products' and '/Customers/' in r['menu']),
      'terms': action('Payment Terms', 'account.payment.term'),
      'tax': action('Taxes', 'account.tax'),
      'assets': action('Assets', 'account.asset.asset'),
      'budgets': action('Budgets', 'crossovered.budget'),
      'recurring': action('Recurring Payments', 'recurring.payment'),
      'closing': action('Period Closing', 'account.period.closing'),
    }
    screens = {key: (row['label'], row['menu'].replace('/', ' → '), lambda row=row: show(row)) for key, row in mapping.items()}
    def modules():
        # Native Apps list proves module state; it is not a fake Rental screen.
        browser('odoo', 'open', 'https://odoo-trial.easyrentbali.com/odoo/apps')
        browser('odoo', 'wait', '--fn', '!!document.querySelector(".o_kanban_renderer, .o_list_renderer")')
    def company():
        browser('odoo', 'open', 'https://odoo-trial.easyrentbali.com/odoo/accounting')
        browser('odoo', 'wait', '--fn', '!!document.querySelector(".o_main_navbar")')
        browser('odoo', 'click', '.o_switch_company_menu button')
    def multi():
        evaluate('odoo', "(()=>{document.cookie='cids=2-4; path=/';return true})()")
        show(mapping['ledger'])
        browser('odoo', 'wait', '--fn', "!!document.querySelector('.o_omr_report table') && !/12011|BCA 311|Zahir/.test(document.querySelector('.o_omr_report table').innerText)")
        assert evaluate('odoo', "document.cookie.split('; ').find(x=>x.startsWith('cids='))==='cids=2-4'")
        browser('odoo', 'click', '.o_switch_company_menu button')
    def focus():
        show(mapping['invoices'])
        snapshot = browser('odoo', 'snapshot', '-i')
        ref = next(key for key, value in snapshot['refs'].items() if value.get('role') == 'button' and value.get('name') == 'New')
        browser('odoo', 'click', '@' + ref)
        browser('odoo', 'wait', '--fn', '!!document.querySelector(".o_field_widget[name=partner_id] input")')
        browser('odoo', 'click', '.o_field_widget[name="partner_id"] input')
        browser('odoo', 'fill', '.o_field_widget[name="partner_id"] input', 'Synthetic')
        browser('odoo', 'wait', '--fn', "document.querySelector('.o-autocomplete--dropdown-menu')?.innerText.includes('Synthetic QA Partner')")
    screens['company'] = ('Native company selector', 'Top navigation → Company selection', company)
    screens['multi'] = ('A+C company selection with report; B excluded', 'Company selector → A+C → Reporting → Trial Balance', multi)
    screens['modules'] = ('Installed application inventory and missing proposal modules', 'Apps → application inventory', modules)
    screens['focus'] = ('Customer dropdown in native invoice form', 'Accounting → Customers → Invoices → New → Customer', focus)
    return screens


def run(args):
    SESSIONS['erpnext'], SESSIONS['odoo'] = args.erp_session, args.odoo_session
    output = OUT / 'screens'
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    manifest_path = OUT / 'captures.private.json'
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {'erpnext': {}, 'odoo': {}}
    for app in [args.app] if args.app else ['erpnext', 'odoo']:
        browser(app, 'set', 'viewport', '1600', '1000')
        definitions = erp_screens() if app == 'erpnext' else odoo_screens()
        for key, (title, breadcrumb, prepare) in definitions.items():
            if key == 'restricted' and not args.only: continue
            if args.only and key not in args.only: continue
            if args.resume and key in manifest[app] and manifest[app][key].get('passed'): continue
            try:
                prepare()
                browser(app, 'snapshot', '-i')
                browser(app, 'wait', '--fn', '!document.querySelector(".o_error_dialog, .msgprint-dialog.show")')
                check = evaluate(app, "({url:location.href,title:document.title,text:document.body.innerText,loaded:document.readyState,customVersion:window.frappe?.boot?.versions?.easyrent_multicompany,assets:[...document.scripts].filter(s=>/desk_usability|company_scope/.test(s.src)).map(s=>s.src)})")
                # Keep source financial data out of the portable guide. Entity
                # names in the native company picker are intentionally visible.
                if key not in ['company', 'focus', 'modules', 'sidebar', 'multi'] and 'Zahir Trial - PT EASY RENT BALI MOBILINDO' in check['text']:
                    raise ValueError('Source-company context appeared; review before capturing')
                captured = browser(app, 'screenshot')
                target = output / (app + '-' + key + '.png')
                shutil.copyfile(captured['path'], target)
                if key == 'sidebar':
                    # Only navigation is relevant here; do not distribute the
                    # native Home dashboard's unrelated financial widgets.
                    subprocess.run(['magick', str(target), '-crop', '280x1000+0+0', '+repage', str(target)], check=True)
                target.chmod(0o600)
                manifest[app][key] = {'passed': True, 'title': title, 'breadcrumb': breadcrumb,
                    'url': check['url'], 'captured_at': datetime.now(timezone.utc).isoformat(),
                    'image': target.name, 'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
                    'custom_app_version': check.get('customVersion'), 'custom_assets': check.get('assets', []),
                    'data': 'Synthetic QA examples; screen presence is distinct from end-to-end acceptance'}
                print(app + '/' + key + ' captured', flush=True)
                if app == 'odoo' and key == 'focus':
                    snapshot = browser(app, 'snapshot', '-i')
                    ref = next((key for key, value in snapshot['refs'].items()
                                if value.get('role') == 'button' and value.get('name') == 'Discard all changes'), None)
                    if ref:
                        browser(app, 'press', 'Escape')
                        browser(app, 'click', '@' + ref)
            except Exception as error:
                manifest[app][key] = {'passed': False, 'title': title, 'error': str(error)[:250]}
                print(app + '/' + key + ' FAILED ' + str(error)[:180], flush=True)
            private_json(manifest_path, manifest)
    failed = [(app, key) for app, screens in manifest.items() for key, row in screens.items() if not row.get('passed')]
    print(json.dumps({'capture_count': sum(len(rows) for rows in manifest.values()), 'failures': failed}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--erp-session', required=True)
    parser.add_argument('--odoo-session', required=True)
    parser.add_argument('--app', choices=['erpnext', 'odoo'])
    parser.add_argument('--only', nargs='+')
    parser.add_argument('--resume', action='store_true')
    run(parser.parse_args())
