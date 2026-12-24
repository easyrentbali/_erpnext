"""Native Bank Statement Import queue acceptance in the named offline scratch site."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import trace

if os.environ.get('ERB_SYNC_ISOLATED_ACCEPTANCE') != '1' or os.environ.get('ERB_SYNC_TEST_DB_HOST') != 'accounting-sync-20261222-erp-qa-db':
    raise RuntimeError('Isolated native BCA test host required')
observed_lines = {}
def observe(frame, event, argument):
    filename = frame.f_code.co_filename
    if filename.endswith(('/bca_statement.py', '/bca_install.py')):
        if event == 'line': observed_lines.setdefault(filename, set()).add(frame.f_lineno)
        return observe
    return None
sys.settrace(observe)
import frappe
from easyrent_multicompany.bca_install import setup
from easyrent_multicompany import bca_statement as service
from frappe.utils.file_manager import save_file
sys.path.insert(0, '/task/production/tests')
from test_bca_parser import CONTEXT, ROWS, csv_fixture, pdf_fixture

SITE = os.environ.get('ERB_BCA_TEST_SITE', 'bca-qa-20261223')
if not SITE.startswith('bca-qa-'):
    raise RuntimeError('Named isolated bank test site required')
frappe.init(site=SITE, sites_path='/home/frappe/frappe-bench/sites'); frappe.connect(); frappe.set_user('Administrator')
try:
    assert frappe.conf.db_host == os.environ['ERB_SYNC_TEST_DB_HOST'] and frappe.conf.pause_scheduler and frappe.conf.mute_emails
    setup(); frappe.db.commit()
    company = 'PT EBM'; bank_ledger = frappe.get_list('Account', filters={'company': company, 'account_type': 'Bank', 'is_group': 0}, pluck='name', limit_page_length=1)[0]
    pending = frappe.get_list('ERB BCA Review', filters={'status': ['in', ['Queued', 'Needs review', 'Imported']], 'format': 'csv', 'native_import': ['is', 'set']}, pluck='name', limit_page_length=2)
    assert len(pending) <= 1, 'Resolve exact queued operation before continuing this test'
    bank_name = frappe.db.get_value('Bank', {'bank_name': 'ISOLATED BCA SAMPLE BANK'})
    bank = frappe.get_doc('Bank', bank_name) if bank_name else frappe.get_doc({'doctype': 'Bank', 'bank_name': 'ISOLATED BCA SAMPLE BANK'}).insert()
    account_name = frappe.db.get_value('Bank Account', {'account_name': 'ISOLATED BCA SAMPLE ACCOUNT', 'company': company})
    account = frappe.get_doc('Bank Account', account_name) if account_name else frappe.get_doc({'doctype': 'Bank Account', 'account_name': 'ISOLATED BCA SAMPLE ACCOUNT', 'bank': bank.name,
        'company': company, 'is_company_account': 1, 'account': bank_ledger, 'bank_account_no': CONTEXT['account']}).insert()
    customer = frappe.get_doc({'doctype': 'Customer', 'customer_name': 'BUDI / RECONSTRUCTED BCA SAMPLE', 'customer_type': 'Individual', 'customer_group': 'Zahir Customers', 'territory': 'All Territories'}).insert()
    receivable = frappe.get_list('Account', filters={'company': company, 'account_type': 'Receivable', 'is_group': 0}, pluck='name', limit_page_length=1)[0]
    payment_name = frappe.db.get_value('Payment Entry', {'company': company, 'reference_no': 'ISOLATED EXISTING RECEIPT'})
    payment = frappe.get_doc('Payment Entry', payment_name) if payment_name else frappe.get_doc({'doctype': 'Payment Entry', 'payment_type': 'Receive', 'party_type': 'Customer', 'party': customer.name,
        'company': company, 'posting_date': '2026-12-01', 'paid_from': receivable, 'paid_to': bank_ledger,
        'paid_from_account_currency': 'IDR', 'paid_to_account_currency': 'IDR', 'paid_amount': 1000000, 'received_amount': 1000000,
        'source_exchange_rate': 1, 'target_exchange_rate': 1, 'reference_no': 'ISOLATED EXISTING RECEIPT', 'reference_date': '2026-12-01'}).insert()
    if payment.docstatus == 0: payment.submit()
    payments_before = frappe.db.count('Payment Entry')

    def review(content, format, selected_account=account, **extra):
        doc = frappe.get_doc({'doctype': 'ERB BCA Review', 'company': company, 'bank_account': selected_account.name,
            'source_file': '/private/files/pending-sample.' + format, 'format': format, 'number_format': 'id-ID',
            'period_start': CONTEXT['period_start'], 'period_end': CONTEXT['period_end'], 'account_number': CONTEXT['account'],
            'account_verified': 1, 'opening_balance': CONTEXT['opening_balance'], 'closing_balance': CONTEXT['closing_balance'],
            'is_sample': 1, **extra}).insert()
        file = save_file('RECONSTRUCTED-BCA-' + doc.name + '.' + format, content, doc.doctype, doc.name, is_private=1, df='source_file')
        doc.source_file = file.file_url; doc.save()
        return doc

    if pending:
        statement = frappe.get_doc('ERB BCA Review', pending[0])
        if frappe.db.get_value('Bank Statement Import', statement.native_import, 'status') == 'Success':
            # Recover the exact earlier native success; never create or replay another import.
            before_recovery = frappe.db.count('Bank Transaction')
            service.refresh_import(statement.name)
            assert frappe.db.count('Bank Transaction') == before_recovery
        else:
            service.queue_import(statement.name)
    else:
        statement = review(csv_fixture(), 'csv')
        service.parse_review(statement.name); statement.reload()
        assert statement.status == 'Ready' and len(statement.rows) == 9
        # Qualify the actual browser JSON boundary, not only same-process ORM edits.
        revision = statement.review_revision
        statement = frappe.get_doc(json.loads(statement.as_json()))
        for row in statement.rows:
            row.selected = 1
        statement.save(); statement.reload()
        assert statement.status == 'Ready' and statement.review_revision == revision
        queued = service.queue_import(statement.name); assert queued['status'] == 'Queued'
    frappe.db.commit()  # Accept one user-triggered job; only this scratch database/Redis is involved.
    worker_code = "from frappe.utils.background_jobs import start_worker;start_worker(queue='default',quiet=True,burst=True)"
    completed = subprocess.run(['/home/frappe/frappe-bench/env/bin/python', '-c', worker_code], cwd='/home/frappe/frappe-bench/sites',
        capture_output=True, timeout=120, check=False)
    Path('/tmp/bca-worker-private.log').write_bytes(completed.stdout + completed.stderr)
    if completed.returncode:
        Path('/tmp/bca-worker-private.log').write_bytes(completed.stdout + completed.stderr)
        raise AssertionError('Isolated native queue worker failed; inspect its private diagnostic')
    frappe.db.rollback(); statement.reload()
    assert statement.status == 'Imported', {'status': statement.status, 'native_import': statement.native_import}
    native = frappe.get_doc('Bank Statement Import', statement.native_import)
    assert native.status == 'Success'
    transactions = [row.bank_transaction for row in statement.rows]
    assert len(set(transactions)) == 9 and all(transactions)
    repeated = [row for row in statement.rows if 'Repeated genuine' in row.description]
    assert len({row.bank_transaction for row in repeated}) == 2
    retry = service.queue_import(statement.name); assert retry['native_import'] == statement.native_import
    assert frappe.db.count('Payment Entry') == payments_before
    from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import reconcile_vouchers
    first = statement.rows[0].bank_transaction
    reconcile_vouchers(first, json.dumps([{'payment_doctype': 'Payment Entry', 'payment_name': payment.name, 'amount': 1000000}]))
    transaction = frappe.get_doc('Bank Transaction', first)
    assert transaction.unallocated_amount == 0 and transaction.status == 'Reconciled'
    assert frappe.db.count('Payment Entry') == payments_before
    duplicate = review(csv_fixture(), 'csv')
    try:
        service.parse_review(duplicate.name)
    except frappe.ValidationError:
        pass
    else:
        raise AssertionError('Exact reupload was accepted')
    overlap = review(csv_fixture() + b'\n', 'csv'); service.parse_review(overlap.name); overlap.reload()
    assert overlap.overlaps
    overlap.rows[0].selected = 1; overlap.save()
    try:
        service.queue_import(overlap.name)
    except frappe.ValidationError:
        pass
    else:
        raise AssertionError('Overlap review was bypassed')
    invalid = review(csv_fixture() + b'\n\n', 'csv', closing_balance='1,00'); service.parse_review(invalid.name); invalid.reload()
    assert invalid.status == 'Needs review'
    assert frappe.conf.pause_scheduler and frappe.conf.mute_emails
    assert not frappe.get_doc('Bank', bank.name).bank_transaction_mapping
    cases = ['native_additive_setup', 'private_source_retained', 'csv_parse_review', 'user_triggered_native_queue', 'paused_scheduler_preserved',
        'native_bank_transaction_import', 'genuine_repeats_preserved', 'exact_reupload_denial', 'overlap_review_gate', 'invalid_balance_denial',
        'accepted_job_retry_reuses_import', 'existing_payment_reconciliation', 'no_duplicate_payment', 'global_bank_mapping_preserved']

    def denied(operation, exception=frappe.ValidationError):
        frappe.db.savepoint('bca_expected_denial')
        try:
            operation()
        except exception:
            frappe.db.rollback(save_point='bca_expected_denial')
        else:
            raise AssertionError('Expected BCA review denial')

    xlsx_script = "import io,json,sys;from openpyxl import Workbook;w=Workbook();s=w.active;s.append(['TANGGAL','KETERANGAN','MUTASI','DB/CR','SALDO']);[s.append(r)for r in json.load(sys.stdin)];b=io.BytesIO();w.save(b);sys.stdout.buffer.write(b.getvalue())"
    xlsx = subprocess.run(['/opt/erb-bank-python/bin/python', '-c', xlsx_script], input=json.dumps(ROWS).encode(), capture_output=True, check=True, timeout=20).stdout
    scan_script = "import io,sys,pypdfium2;d=pypdfium2.PdfDocument(sys.stdin.buffer.read());i=d[0].render(scale=3).to_pil().convert('RGB');b=io.BytesIO();i.save(b,format='PDF',resolution=216);sys.stdout.buffer.write(b.getvalue());d.close()"
    scan = subprocess.run(['/opt/erb-bank-python/bin/python', '-c', scan_script], input=pdf_fixture(), capture_output=True, check=True, timeout=20).stdout
    for label, content, format in [('xlsx', xlsx, 'xlsx'), ('text_pdf', pdf_fixture(), 'pdf'), ('scanned_pdf', scan, 'pdf')]:
        ledger = frappe.get_doc({'doctype': 'Account', 'account_name': 'ISOLATED BCA ' + label,
            'company': company, 'parent_account': frappe.db.get_value('Account', bank_ledger, 'parent_account'),
            'account_type': 'Bank', 'account_currency': 'IDR', 'is_group': 0}).insert()
        other_account = frappe.get_doc({'doctype': 'Bank Account', 'account_name': 'ISOLATED BCA ' + label, 'bank': bank.name,
            'company': company, 'is_company_account': 1, 'account': ledger.name, 'bank_account_no': CONTEXT['account']}).insert()
        other = review(content, format, selected_account=other_account)
        service.parse_review(other.name); other.reload()
        assert other.status == 'Ready' and len(other.rows) == 9
        for row in other.rows:
            row.selected = 1
        other.save()
        if label == 'scanned_pdf':
            assert all(row.ocr for row in other.rows)
            denied(lambda: service.queue_import(other.name))
            other.reload()
            for row in other.rows:
                row.ocr_confirmed = 1
            other.save()
        accepted = service.queue_import(other.name)
        assert accepted['status'] == 'Queued'
        # The CSV case above exercises the real RQ worker. Qualify the same job function here
        # without running unrelated queued work or enabling recurring scheduling.
        service.run_reviewed_import(other.name, frappe.session.user)
        other.reload(); assert other.status == 'Imported'
        assert len({row.bank_transaction for row in other.rows}) == 9
        assert service.refresh_import(other.name)['status'] == 'Imported'
        assert service.queue_import(other.name)['native_import'] == accepted['native_import']
        denied(lambda: service.parse_review(other.name))
        denied(lambda: service.protect_source_delete(other), frappe.PermissionError)
        source_file = frappe.get_doc('File', {'attached_to_doctype': other.doctype, 'attached_to_name': other.name,
            'file_url': other.source_file})
        denied(lambda: source_file.delete(), frappe.PermissionError)
        source_file.is_private = 0
        denied(lambda: source_file.save(), frappe.PermissionError)
        other.rows[0].selected = 0
        denied(lambda: other.save())
        other.reload()
        cases.append('native_' + label + '_review_and_import')
    assert frappe.db.count('Payment Entry') == payments_before
    # Explicit failures cover private-file/account/format and evidence-tampering boundaries.
    bad_account = review(csv_fixture() + b'\n\n\n', 'csv', account_number='9991112222')
    denied(lambda: service.parse_review(bad_account.name))
    from pypdf.errors import PdfReadError
    denied(lambda: review(b'not a valid PDF', 'pdf'), PdfReadError)
    malformed = review(b'not a valid workbook', 'xlsx')
    denied(lambda: service.parse_review(malformed.name))
    missing_file = review(csv_fixture() + b'\n\n\n\n', 'csv')
    missing_file.source_file = '/private/files/absent.csv'; missing_file.save()
    denied(lambda: service.parse_review(missing_file.name))
    forged = review(csv_fixture() + b'\n\n\n\n\n', 'csv')
    forged.status = 'Ready'
    denied(lambda: forged.save(), frappe.PermissionError)
    frappe.set_user('Guest')
    denied(lambda: service.parse_review(statement.name), frappe.PermissionError)
    frappe.set_user('Administrator')
    cases.extend(['ocr_confirmation_required', 'wrong_account_denial', 'malformed_pdf_denial', 'missing_private_source_denial',
        'immutable_parse_and_import_evidence', 'anonymous_denial', 'success_readback_without_reimport'])
    result = {'passed': True, 'isolated': True, 'live_bank_writes': False, 'site': SITE,
        'cases': cases,
        'transactions': len(transactions), 'payments_before': payments_before, 'payments_after': frappe.db.count('Payment Entry'),
        'recurring_scheduler_enabled': False}
    print('ERB_BCA_NATIVE_RECEIPT=' + json.dumps(result), flush=True)
    sys.settrace(None)
    for filename in ('bca_statement.py', 'bca_install.py'):
        file = '/home/frappe/frappe-bench/apps/easyrent_multicompany/easyrent_multicompany/' + filename
        executable = {line for line in trace._find_executable_linenos(file) if isinstance(line, int) and line > 0}
        observed = set().union(*(lines for file, lines in observed_lines.items() if file.endswith('/' + filename)))
        print('ERB_BCA_NATIVE_COVERAGE=' + json.dumps({'file': filename, 'lines': len(executable), 'covered': len(executable & observed),
            'percent': round(100 * len(executable & observed) / len(executable), 2), 'missing': sorted(executable - observed)}), flush=True)
finally:
    frappe.db.rollback(); frappe.destroy()
