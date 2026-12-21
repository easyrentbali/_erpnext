"""Repeatable native multi-company and source item-name acceptance.

Uses only the isolated accounting trial. Corrections are limited to imported
item display names; native financial effects are independently rechecked.
"""
import csv
import io
import json
import sys
import trace
from pathlib import Path
import frappe

ROOT = Path('/home/frappe/frappe-bench/sites/.accounting-inputs')
frappe.init(site='erpnext-trial.easyrentbali.com', sites_path='/home/frappe/frappe-bench/sites')
frappe.connect()
frappe.set_user('Administrator')
from easyrent_multicompany import api, reports
from easyrent_multicompany import scope

# Standard-library executable-line instrumentation, limited to our three
# maintained runtime modules. Upstream ERPNext/Frappe are not the denominator.
coverage_paths = {module.__file__ for module in [api, reports, scope]}
executed = {name: set() for name in coverage_paths}
def record(frame, event, arg):
    name = frame.f_code.co_filename
    if name not in coverage_paths: return None
    if event == 'line': executed[name].add(frame.f_lineno)
    return record
sys.settrace(record)
import importlib
for module in [scope, api, reports]:
    importlib.reload(module)

receipt = {'cases': {}}


def check(name, function):
    try:
        receipt['cases'][name] = {'passed': True, **(function() or {})}
    except Exception as error:
        receipt['cases'][name] = {'passed': False, 'error_type': type(error).__name__, 'error': str(error)[:600]}
    path = ROOT / 'company-acceptance.json'
    path.write_text(json.dumps(receipt, indent=2, default=str) + '\n')
    path.chmod(0o600)


def item_names():
    checkpoint = json.loads((ROOT / 'erpnext-checkpoint.json').read_text())
    items = {row['source_id']: row for row in json.loads((ROOT / 'masters.json').read_text())['items']}
    sources = json.loads((ROOT / 'july-sales-native.json').read_text())['invoices'] + json.loads((ROOT / 'july-nonsales-native.json').read_text())['operations']
    totals, corrections = {'Sales Invoice': 0, 'Purchase Invoice': 0}, 0
    for row in sources:
        target = checkpoint['operations'][row['operation_id']]
        if target['doctype'] not in totals: continue
        doc = frappe.get_doc(target['doctype'], target['name'])
        source_lines = row['items'] if target['doctype'] == 'Purchase Invoice' else row['lines']
        assert len(doc.items) == len(source_lines)
        for source, native in zip(source_lines, doc.items, strict=True):
            expected = source['description'] or items[source.get('source_item_id', source.get('item_source_id'))]['name']
            if native.item_name != expected:
                # Display metadata only; never change quantity, account or money.
                native.db_set({'item_name': expected, 'description': expected}, update_modified=False)
                corrections += 1
            assert frappe.db.get_value(native.doctype, native.name, 'item_name') == expected
            totals[target['doctype']] += 1
    assert totals == {'Sales Invoice': 986, 'Purchase Invoice': 178}
    frappe.db.commit()
    return {'verified_lines': totals, 'display_names_corrected': corrections}


def select_ac():
    user_default = frappe.defaults.get_user_default('Company')
    frappe.session.sid = 'acceptance-session-A'
    result = api.select(['QA Accounting A', 'QA Accounting C'], 'QA Accounting B')
    assert result['selected'] == ['QA Accounting A', 'QA Accounting C'] and result['posting'] == 'QA Accounting B'
    assert frappe.defaults.get_user_default('Company') == user_default
    return {'viewing': result['selected'], 'posting': result['posting']}


def list_case(doctype, export_may_be_denied=False):
    assert frappe.get_meta(doctype).has_field('company'), 'Company field requires explicit adapter'
    frappe.local.form_dict = frappe._dict(doctype=doctype, fields=json.dumps(['name', 'company']), filters='[]', page_length=500)
    result = api.list_get()
    rows = [dict(zip(result['keys'], row)) for row in result['values']] if result else []
    assert all(row['company'] in ['QA Accounting A', 'QA Accounting C'] for row in rows)
    count = api.list_count()
    assert count == len(rows)
    # Native export uses the same server intersection as lists/counts.
    frappe.local.form_dict.update({'file_format_type': 'CSV', 'title': doctype})
    try:
        api.list_export()
    except frappe.PermissionError:
        if not export_may_be_denied: raise
        return {'rows': len(rows), 'count': count, 'native_export_permission_denied': True}
    content = frappe.local.response.get('filecontent', b'')
    if isinstance(content, bytes): content = content.decode('utf-8-sig')
    exported = list(csv.reader(io.StringIO(content)))
    assert not any('QA Accounting B' in row or 'Zahir Trial - PT EASY RENT BALI MOBILINDO' in row for row in exported)
    return {'rows': len(rows), 'count': count, 'export_excludes_B_and_source': True}


def report_case(name):
    columns, rows, *_ = reports.execute(name)
    assert columns and all(row['view_company'] in api.state()['selected'] for row in rows)
    assert all(row['view_currency'] == 'IDR' for row in rows)
    return {'rows': len(rows), 'companies': sorted(set(row['view_company'] for row in rows)), 'currency': 'IDR'}


def dashboard_case():
    result = api.dashboard()
    assert [row['company'] for row in result['rows']] == ['QA Accounting A', 'QA Accounting C']
    assert result['from_date'] == '2026-07-01' and result['to_date'] == '2026-07-31'
    return {'companies': [row['company'] for row in result['rows']], 'july_explicit': True}


def session_case():
    first = api.state()
    frappe.session.sid = 'acceptance-session-B'
    api.select(['QA Accounting A'], 'QA Accounting A')
    frappe.session.sid = 'acceptance-session-A'
    assert api.state() == first
    boot = frappe._dict(user=frappe._dict(defaults={}))
    api.boot_session(boot)
    assert boot.user.defaults['Company'] == first['posting']
    return {'view_and_posting_isolated': True}


def guards_case():
    for selected in [[], ['QA Accounting A', 'QA Accounting A'], 'QA Accounting A', [1]]:
        try: scope.validate_selection(['QA Accounting A'], selected, 'QA Accounting A')
        except ValueError: pass
        else: raise AssertionError('Invalid company selection accepted')
    filters = {'status': ['=', 'Overdue'], 'docstatus': 1}
    result = scope.append_company_filter('Sales Invoice', filters, ['QA Accounting A'])
    assert result[0][2:] == ['=', 'Overdue'] and result[1][2:] == ['=', 1]
    try: scope.append_company_filter('Sales Invoice', 'bad', ['QA Accounting A'])
    except ValueError: pass
    else: raise AssertionError('Invalid filter shape accepted')
    for function in [lambda: api.dashboard('2026-08-01', '2026-07-31'),
                     lambda: reports.execute('unsupported'),
                     lambda: reports.execute('General Ledger', {'from_date': '2026-08-01', 'to_date': '2026-07-31'})]:
        try: function()
        except frappe.ValidationError: pass
        else: raise AssertionError('Invalid report parameters accepted')
    return {'invalid_selections_filters_and_dates_rejected': True}


def restricted_case():
    frappe.set_user('qa-finance-limited@team.easyrentbali.com')
    frappe.session.sid = 'acceptance-limited'
    assert set(api.allowed_companies()) == {'QA Accounting A', 'QA Accounting C'}
    denied = []
    for company in ['QA Accounting B', 'Zahir Trial - PT EASY RENT BALI MOBILINDO']:
        for action in ['select', 'report', 'document', 'tax_preview']:
            try:
                if action == 'select': api.select([company], company)
                elif action == 'report': reports.execute('General Ledger', {'companies': [company]})
                elif action == 'tax_preview':
                    from erpnext_indonesia_localization.erpnext_indonesia_localization.doctype.coretax_xml_exporter.coretax_xml_exporter import get_preview_sales_invoice
                    get_preview_sales_invoice(company, '2026-07-01', '2026-07-31')
                else:
                    name = frappe.db.get_value('Sales Invoice', {'company': company, 'docstatus': 1})
                    frappe.get_doc('Sales Invoice', name).check_permission('read')
            except frappe.PermissionError:
                denied.append(action + ':' + company)
            else: raise AssertionError('Unauthorized company access: ' + action)
    api.select(['QA Accounting A', 'QA Accounting C'], 'QA Accounting A')
    list_case('Sales Invoice', export_may_be_denied=True)
    return {'denied_boundaries': len(denied), 'allowed_list_export_verified': True}


try:
    check('SOURCE-ITEM-NAMES', item_names)
    check('SELECT-AC-POST-B', select_ac)
    for doctype in sorted(api.ACCOUNTING_DOCTYPES):
        check('LIST-COUNT-EXPORT:' + doctype, lambda name=doctype: list_case(name))
    for name in reports.REPORTS:
        check('MULTI-REPORT:' + name, lambda name=name: report_case(name))
    check('DASHBOARD', dashboard_case)
    check('SESSION-ISOLATION', session_case)
    check('INPUT-GUARDS', guards_case)
    check('RESTRICTED-USER', restricted_case)
    frappe.set_user('Administrator')
    frappe.session.sid = 'acceptance-session-A'
    source = 'Zahir Trial - PT EASY RENT BALI MOBILINDO'
    api.select([source], source)
    for name in reports.REPORTS:
        check('JULY-REPORT:' + name, lambda name=name: report_case(name))
    sys.settrace(None)
    receipt['coverage'] = {}
    for name in sorted(coverage_paths):
        executable = {line for line in trace._find_executable_linenos(name) if isinstance(line, int) and line > 0}
        covered = executable & executed[name]
        receipt['coverage'][Path(name).name] = {'executable': len(executable), 'covered': len(covered),
            'percent': round(100 * len(covered) / len(executable), 1), 'missing_lines': sorted(executable - covered)}
    path = ROOT / 'company-acceptance.json'
    path.write_text(json.dumps(receipt, indent=2, default=str) + '\n')
    path.chmod(0o600)
    frappe.db.commit()
    print(json.dumps({'passed': sum(row['passed'] for row in receipt['cases'].values()), 'total': len(receipt['cases']),
        'failures': {key: value for key, value in receipt['cases'].items() if not value['passed']}}))
    if not all(row['passed'] for row in receipt['cases'].values()):
        raise AssertionError('Company acceptance has failed cases; inspect private receipt')
finally:
    frappe.db.rollback()
    frappe.destroy()
