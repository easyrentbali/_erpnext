"""Match one isolated reconstructed bank row to its existing native receipt.

Visible Finance controls perform reconciliation. Read-only exact-operation
checks fence retries and prove that no new payment or ledger entry is created.
"""
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import time

import bca_hosted as bank

SESSION = 'bca-erpnext-reconcile-20261223'
RECEIPT = bank.OUTPUT / 'erpnext-bca-reconciliation-browser.private.json'


def run():
    source = json.loads(bank.CHECKPOINT.read_text())
    imports = json.loads(bank.RECEIPT.read_text())
    if (source['stage'] != 'published' or source['site'] != bank.SITE or source['database'] != bank.DATABASE
            or not imports['passed'] or imports['database'] != bank.DATABASE):
        raise ValueError('Exact accepted isolated four-format imports required')
    bank.SESSION = SESSION
    seed = source['seed']; transaction = imports['reviews'][seed['reviews'][0]]['native_transactions'][0]
    receipt = json.loads(RECEIPT.read_text()) if RECEIPT.exists() else {
        'operation_id': 'bca-erpnext-existing-receipt-match-20261223-1', 'database': bank.DATABASE,
        'transaction': transaction, 'payment': seed['payment'], 'image': source['image'],
        'created_at': datetime.now(timezone.utc).isoformat(), 'screenshots': [], 'passed': False}
    if receipt['transaction'] != transaction or receipt['payment'] != seed['payment']:
        raise ValueError('Retain the exact earlier reconciliation operation')
    saved = False

    def save():
        bank.private_json(RECEIPT, receipt)

    def screenshot(label):
        path = bank.OUTPUT / ('erpnext-bca-reconcile-' + label + '-' + str(time.time_ns()) + '.private.png')
        bank.call(SESSION, 'screenshot', str(path)); path.chmod(0o600)
        receipt['screenshots'].append({'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}); save()

    def counts():
        return {doctype: bank.native('frappe.client.get_count', {'doctype': doctype})
                for doctype in ('Payment Entry', 'Bank Transaction', 'GL Entry')}

    def fill_tool_field(field, value):
        # Hidden previous Frappe forms remain in the DOM. Resolve the current
        # page ID instead of filling their first matching input. Link controls
        # themselves have no id or data-fieldname in this native version.
        selector = bank.evaluate("(field=>{const input=cur_frm.fields_dict[field].$input?.get(0);const page=input?.closest('.page-container');if(!page?.id)throw Error('Current native page has no stable ID');return '#'+CSS.escape(page.id)+' [data-fieldname=\"'+field+'\"] input'})(" + json.dumps(field) + ')')
        bank.call(SESSION, 'fill', selector, value)
        if field == 'bank_account':
            # Choose the fetched native Link option so Frappe validates the
            # account and runs its normal currency/date handlers.
            bank.call(SESSION, 'press', 'Control+A')
            bank.call(SESSION, 'press', 'Backspace')
            bank.call(SESSION, 'type', selector, 'SAMPEL')
            bank.call(SESSION, 'wait', '--fn', "[...document.querySelectorAll('.awesomplete [role=option]')].some(x=>x.textContent.startsWith(" + json.dumps(value) + '))')
            snapshot = bank.call(SESSION, 'snapshot', '-i', '-c')
            refs = [ref for ref, row in snapshot['refs'].items() if row.get('role') == 'option' and row.get('name', '').startswith(value)]
            if len(refs) != 1: raise ValueError('Expected the exact native QA bank-account option')
            bank.call(SESSION, 'click', '@' + refs[0])
        bank.call(SESSION, 'press', 'Tab')
        bank.call(SESSION, 'wait', '--fn', 'cur_frm.doc.' + field + '===' + json.dumps(value))

    save()
    if bank.call(SESSION, 'session', 'info').get('active'):
        raise ValueError('An owned reconciliation browser is still active')
    try:
        from hosted import load_pdf_credentials
        login = load_pdf_credentials()['erpnext']; origin = 'https://' + bank.HOST
        bank.call(SESSION, 'open', origin + '/login')
        bank.call(SESSION, 'auth', 'save', SESSION, '--url', origin + '/login', '--username', login['username'],
            '--password-stdin', '--username-selector', '#login_email', '--password-selector', '#login_password',
            '--submit-selector', '.es-button', input=login['password']); saved = True
        bank.call(SESSION, 'auth', 'login', SESSION)
        bank.call(SESSION, 'wait', '--fn', 'window.frappe?.boot?.sitename===' + json.dumps(bank.SITE)
            + " && frappe.session?.user!=='Guest' && typeof frappe.call==='function'")
        bank.call(SESSION, 'set', 'viewport', '1800', '1100')
        before = bank.native('frappe.client.get', {'doctype': 'Bank Transaction', 'name': transaction})
        assert before['bank_account'] == seed['bank_account'] and before['deposit'] == 1000000 and before['withdrawal'] == 0
        baseline = counts(); receipt.setdefault('counts_before', baseline); save()
        assert baseline == receipt['counts_before'] and baseline['Payment Entry'] == seed['payment_count']
        if before['status'] != 'Reconciled':
            if receipt.get('matching_dispatched'):
                raise ValueError('Uncertain matching retained; inspect the exact transaction before another click')
            assert not before['payment_entries'] and before['unallocated_amount'] == 1000000
            # Enter through the retained review and its ordinary Finance action.
            bank.call(SESSION, 'open', origin + '/app/erb-bca-review/' + seed['reviews'][0])
            bank.call(SESSION, 'wait', '--fn', 'window.cur_frm?.doc?.name===' + json.dumps(seed['reviews'][0]))
            bank.click('button', 'Pencocokan Finance')
            bank.call(SESSION, 'wait', '--fn', "window.cur_frm?.doc?.doctype==='Bank Reconciliation Tool' && !!document.querySelector('[data-fieldname=bank_account] input')")
            # Native single-tool routing can omit the optional route defaults.
            # Select the exact QA account visibly before its date filters appear.
            if not bank.evaluate('cur_frm.doc.bank_account'):
                fill_tool_field('bank_account', seed['bank_account'])
            assert bank.evaluate('cur_frm.doc.bank_account') == seed['bank_account']
            bank.call(SESSION, 'wait', '--fn', "!!document.querySelector('[data-fieldname=bank_statement_from_date] input')")
            for field, value in [('bank_statement_from_date', '2026-12-01'), ('bank_statement_to_date', '2026-12-31')]:
                fill_tool_field(field, value)
            bank.click('button', bank.evaluate("__('Get Unreconciled Entries')"))
            selector = 'button[data-name="' + transaction + '"]'
            bank.call(SESSION, 'wait', '--fn', '!!document.querySelector(' + json.dumps(selector) + ')')
            bank.call(SESSION, 'scrollintoview', selector)
            screenshot('unmatched')
            bank.call(SESSION, 'snapshot', '-i', '-c'); bank.call(SESSION, 'click', selector)
            bank.call(SESSION, 'wait', '--fn', "!!document.querySelector('.modal.show') && [...document.querySelectorAll('.modal.show .dt-row')].some(row=>row.textContent.includes(" + json.dumps(seed['payment']) + '))')
            snapshot = bank.call(SESSION, 'snapshot', '-i', '-c'); bank.private_json(bank.OUTPUT / 'erpnext-bca-match-dialog.private.json', snapshot)
            rows = bank.evaluate("[...document.querySelectorAll('.modal.show .dt-row')].filter(row=>row.textContent.includes(" + json.dumps(seed['payment']) + ")).map(row=>({index:row.getAttribute('data-row-index'),text:row.textContent}))")
            if len(rows) != 1 or not rows[0]['index']:
                raise ValueError('Expected one exact existing receipt in the native voucher table')
            row = '.modal.show .dt-row[data-row-index="' + rows[0]['index'] + '"] input[type=checkbox]'
            bank.call(SESSION, 'check', row); screenshot('selected-existing-receipt')
            assert bank.evaluate("cur_dialog.get_value('action')") == 'Match Against Voucher'
            receipt['matching_dispatched'] = True; save()
            bank.click('button', bank.evaluate("__('Submit')"))
            deadline = time.monotonic() + 45
            after = before
            while time.monotonic() < deadline:
                after = bank.native('frappe.client.get', {'doctype': 'Bank Transaction', 'name': transaction})
                if after['status'] == 'Reconciled': break
                time.sleep(1)
        else:
            after = before
        assert after['status'] == 'Reconciled' and after['unallocated_amount'] == 0
        assert len(after['payment_entries']) == 1
        allocation = after['payment_entries'][0]
        assert allocation['payment_document'] == 'Payment Entry' and allocation['payment_entry'] == seed['payment']
        assert allocation['allocated_amount'] == 1000000
        assert counts() == receipt['counts_before']
        receipt.update(passed=True, matched_amount=1000000, currency='IDR', remaining_bank_amount=0,
                       reused_payment=seed['payment'], new_payments=0, new_ledger_entries=0)
        bank.call(SESSION, 'open', origin + '/app/bank-transaction/' + transaction)
        bank.call(SESSION, 'wait', '--fn', 'window.cur_frm?.doc?.name===' + json.dumps(transaction) + " && cur_frm.doc.status==='Reconciled'")
        screenshot('reconciled-result'); save()
        print('ERPNext isolated native Finance matching reused the existing receipt;no new payment or GL entry')
    finally:
        try:
            if saved: bank.call(SESSION, 'auth', 'delete', SESSION)
        finally:
            receipt['cleanup'] = bank.close_owned(SESSION); save()


if __name__ == '__main__':
    run()
