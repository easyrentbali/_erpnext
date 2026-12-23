"""Native Finance browser acceptance in the exact isolated BCA QA site.

Import mutations use visible form controls. Readback is restricted to native
read methods; accepted import identities survive a failed browser operation.
"""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import sys
import time

PRODUCTION = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PRODUCTION))
from bca_qa_host import CHECKPOINT, DATABASE, HOST, SITE
from access import STATE, TRIAL, private_json
sys.path.insert(0, str(TRIAL / 'tests'))
from owned_browser_cleanup import close_owned

SESSION = 'bca-erpnext-browser-20261223'
OUTPUT = STATE.parent / 'sync-20261222'
RECEIPT = OUTPUT / 'erpnext-bca-browser-acceptance.private.json'


def call(*args, **kwargs):
    # Load the existing PDF-credential/browser tooling only after target guards.
    from hosted import call as native_call
    return native_call(*args, **kwargs)


def evaluate(code):
    return call(SESSION, 'eval', '--stdin', input=code)['result']


def click(role, name):
    call(SESSION, 'wait', '--fn', '!document.querySelector("#freeze")')
    snapshot = call(SESSION, 'snapshot', '-i', '-c')
    matches = [ref for ref, row in snapshot['refs'].items() if row.get('role') == role and row.get('name') == name]
    if len(matches) != 1:
        raise AssertionError('Expected one current native QA control: ' + name)
    call(SESSION, 'click', '@' + matches[0])


def native(method, args):
    if method not in ('frappe.client.get', 'frappe.client.get_list', 'frappe.client.get_count'):
        raise ValueError('Hosted readback cannot dispatch import or posting APIs')
    return evaluate("(async()=>{if(frappe.boot.sitename!==" + json.dumps(SITE)
        + ")throw Error('Wrong isolated QA site');const r=await frappe.call("
        + json.dumps({'method': method, 'args': args}) + ");return r.message})()")


def capture(label):
    path = OUTPUT / ('erpnext-bca-' + label + '-' + str(time.time_ns()) + '.private.png')
    call(SESSION, 'screenshot', str(path)); path.chmod(0o600)
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def current(name):
    return native('frappe.client.get', {'doctype': 'ERB BCA Review', 'name': name})


def assert_fixture_row(row, expected, label):
    for field in ('statement_date', 'direction', 'amount', 'balance'):
        assert row[field] == expected[field], 'Parsed sample differs from retained source: ' + field
    # The retained synthetic PDF generator writes an ASCII hyphen in place of
    # the CSV's em dash. Compare with that original PDF text, not another format.
    description = expected['description']
    if label in ('pdf-text', 'pdf-scan'):
        description = description.replace('—', '-')
    assert ' '.join(row['description'].casefold().split()) == ' '.join(description.casefold().split()), 'Check OCR against the retained original before confirming'


def run():
    source = json.loads(CHECKPOINT.read_text())
    if source['stage'] != 'published' or source['database'] != DATABASE or source['site'] != SITE:
        raise ValueError('Exact published isolated fixture required')
    receipt = json.loads(RECEIPT.read_text()) if RECEIPT.exists() else {
        'operation_id': 'bca-erpnext-hosted-20261223-1', 'database': DATABASE,
        'origin': 'https://' + HOST, 'image': source['image'], 'image_source': source['image_source'],
        'created_at': datetime.now(timezone.utc).isoformat(), 'reviews': {}, 'screenshots': [],
        'cases': [], 'live_financial_writes': False, 'new_payments': 0, 'passed': False}
    if receipt['database'] != DATABASE or receipt['image'] != source['image']:
        raise ValueError('Bank acceptance checkpoint differs')
    private_json(RECEIPT, receipt); saved = False
    try:
        if call(SESSION, 'session', 'info').get('active'):
            raise ValueError('Another owned browser operation is active')
        from hosted import load_pdf_credentials
        login = load_pdf_credentials()['erpnext']; url = receipt['origin'] + '/login'
        call(SESSION, 'open', url)
        call(SESSION, 'auth', 'save', SESSION, '--url', url, '--username', login['username'],
            '--password-stdin', '--username-selector', '#login_email', '--password-selector', '#login_password',
            '--submit-selector', '.es-button', input=login['password']); saved = True
        call(SESSION, 'auth', 'login', SESSION)
        call(SESSION, 'wait', '--fn', "window.frappe?.session?.user!=='Guest' && !!window.frappe?.boot?.user && typeof window.frappe.call==='function'")
        call(SESSION, 'set', 'viewport', '1800', '1100')
        assert evaluate('frappe.boot.sitename') == SITE
        count = lambda: native('frappe.client.get_count', {'doctype': 'Payment Entry'})
        assert count() == source['seed']['payment_count']
        # The native list is the entry point; open each existing source through its visible link.
        call(SESSION, 'open', receipt['origin'] + '/app/erb-bca-review')
        call(SESSION, 'wait', '--fn', "window.cur_list?.doctype==='ERB BCA Review' && document.querySelectorAll('.list-row').length>=4")
        receipt['cases'] = list(dict.fromkeys(receipt['cases'] + ['native_finance_login', 'native_review_list']))
        for index, name in enumerate(source['seed']['reviews']):
            label = ['csv', 'xlsx', 'pdf-text', 'pdf-scan'][index]
            before = current(name)
            assert before['is_sample'] and before['company'] == 'PT EBM'
            entry = receipt['reviews'].setdefault(name, {'format': label})
            if index:
                call(SESSION, 'open', receipt['origin'] + '/app/erb-bca-review')
            # Frappe retains cur_list while the next route's list is loading.
            # Wait for this visible record, not the previous route's global.
            call(SESSION, 'wait', '--fn', "window.cur_list?.doctype==='ERB BCA Review' && [...document.querySelectorAll('.list-row a')].some(a=>a.textContent.trim()===" + json.dumps(name) + ")")
            click('link', name)
            call(SESSION, 'wait', '--fn', 'window.cur_frm?.doc?.name===' + json.dumps(name))
            call(SESSION, 'wait', '--fn', '!document.querySelector("#freeze")')
            if before['status'] == 'Upload':
                if entry.get('parse_dispatched'):
                    raise ValueError('Uncertain parse; inspect existing source before another click')
                entry['parse_dispatched'] = True; private_json(RECEIPT, receipt)
                started = time.monotonic(); click('button', 'Parse / validasi BCA')
                call(SESSION, 'wait', '--fn', "window.cur_frm?.doc?.rows?.length===9 && ['Ready','Needs review'].includes(cur_frm.doc.status)")
                entry['parse_duration_seconds'] = round(time.monotonic() - started, 3)
                call(SESSION, 'wait', '--fn', '!document.querySelector("#freeze")')
            observed = current(name)
            assert observed['status'] in ('Ready', 'Queued', 'Imported') and len(observed['rows']) == 9
            assert not observed.get('issues') and all(not row.get('errors') for row in observed['rows'])
            if index:
                original = current(source['seed']['reviews'][0])
                for row, expected in zip(observed['rows'], original['rows'], strict=True):
                    assert_fixture_row(row, expected, label)
            entry['source_sha256'] = observed['source_sha256']
            entry['rows'] = [{key: row.get(key) for key in ('source_row_id', 'statement_date', 'description',
                'direction', 'amount', 'balance', 'ocr', 'ocr_confidence')} for row in observed['rows']]
            receipt['screenshots'].append(capture('parsed-' + label)); private_json(RECEIPT, receipt)
            if observed['status'] == 'Ready':
                # Each source occurrence is selected individually; header selection would only select grid rows.
                for position, row in enumerate(observed['rows'], 1):
                    selector = '[data-fieldname="rows"] .grid-row[data-idx="' + str(position) + '"]'
                    # Static Check cells contain disabled display checkboxes.
                    # Enter the native editable cell before selecting its input.
                    call(SESSION, 'click', selector + ' [data-fieldname="selected"]')
                    call(SESSION, 'check', selector + ' .field-area input[data-fieldname="selected"]')
                    if row['ocr']:
                        call(SESSION, 'click', selector + ' [data-fieldname="ocr_confirmed"]')
                        call(SESSION, 'check', selector + ' .field-area input[data-fieldname="ocr_confirmed"]')
                    assert evaluate('Boolean(cur_frm.doc.rows[' + str(position - 1) + '].selected)')
                if observed.get('overlaps') and not observed.get('acknowledge_overlap'):
                    call(SESSION, 'check', 'input[data-fieldname="acknowledge_overlap"]')
                receipt['screenshots'].append(capture('selection-' + label))
                if entry.get('import_dispatched'):
                    raise ValueError('Uncertain accepted import; read its retained native identity before another click')
                entry['import_dispatched'] = True; private_json(RECEIPT, receipt)
                click('button', 'Impor baris terpilih')
                call(SESSION, 'wait', '--fn', '!!window.cur_frm?.doc?.native_import || !!document.querySelector(".modal.show")')
                if not evaluate('!!window.cur_frm?.doc?.native_import'):
                    entry['native_review_message'] = evaluate('document.querySelector(".modal.show")?.innerText')
                    private_json(RECEIPT, receipt)
                    raise ValueError('Native Finance rejected import; inspect retained review message before continuation')
            observed = current(name); entry['native_import'] = observed['native_import']; private_json(RECEIPT, receipt)
            deadline = time.monotonic() + 180
            while observed['status'] != 'Imported' and time.monotonic() < deadline:
                time.sleep(3); observed = current(name)
            assert observed['status'] == 'Imported', 'Retain queued/native import evidence; do not replay'
            native_import = native('frappe.client.get', {'doctype': 'Bank Statement Import', 'name': entry['native_import']})
            assert native_import['status'] == 'Success'
            transactions = [row['bank_transaction'] for row in observed['rows']]
            assert len(set(transactions)) == 9 and all(transactions)
            for row in observed['rows']:
                transaction = native('frappe.client.get', {'doctype': 'Bank Transaction', 'name': row['bank_transaction']})
                assert transaction['docstatus'] == 1 and transaction['currency'] == 'IDR'
                assert transaction['date'] == row['statement_date']
                assert transaction['deposit'] == (row['amount'] if row['direction'] == 'CR' else 0)
                assert transaction['withdrawal'] == (row['amount'] if row['direction'] == 'DB' else 0)
            assert count() == source['seed']['payment_count']
            entry['native_transactions'] = transactions; entry['passed'] = True; private_json(RECEIPT, receipt)
            call(SESSION, 'reload'); call(SESSION, 'wait', '--fn', "window.cur_frm?.doc?.status==='Imported'")
            receipt['screenshots'].append(capture('imported-' + label))
        receipt['passed'] = True; receipt['cases'].append('four_formats_36_rows_no_new_payments')
        private_json(RECEIPT, receipt)
        print('Isolated ERPNext Finance browser import and exact native row readback passed')
    finally:
        try:
            if saved:
                call(SESSION, 'auth', 'delete', SESSION)
        finally:
            receipt['cleanup'] = close_owned(SESSION); private_json(RECEIPT, receipt)


if __name__ == '__main__':
    run()
