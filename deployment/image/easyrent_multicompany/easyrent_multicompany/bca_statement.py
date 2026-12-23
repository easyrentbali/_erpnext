"""Private BCA normalization and user-triggered native import queue; no recurring jobs."""
from contextvars import ContextVar
from decimal import Decimal
import base64
import csv
import hashlib
import io
import json
import subprocess
import frappe

_internal = ContextVar('erb_bca_internal', default=False)
FORMATS = {'csv', 'xlsx', 'pdf'}


def _authorize(name, write=True):
    if frappe.session.user == 'Guest':
        frappe.throw('Native Finance authentication required', frappe.PermissionError)
    review = frappe.get_doc('ERB BCA Review', name); review.check_permission('write' if write else 'read')
    company = frappe.get_doc('Company', review.company); company.check_permission('read')
    account = frappe.get_doc('Bank Account', review.bank_account); account.check_permission('read')
    if account.company != review.company or not account.is_company_account or not account.account:
        frappe.throw('Choose the permitted company bank account')
    if company.default_currency != 'IDR' or not account.bank_account_no or not review.account_number:
        frappe.throw('IDR company currency and bank account identity are required')
    if ''.join(filter(str.isdigit, account.bank_account_no)) != ''.join(filter(str.isdigit, review.account_number)):
        frappe.throw('The selected native bank account differs from the private statement account')
    return review, account


def _source(review):
    files = frappe.get_list('File', filters={'file_url': review.source_file, 'attached_to_doctype': review.doctype,
        'attached_to_name': review.name, 'attached_to_field': 'source_file', 'is_private': 1}, pluck='name', limit_page_length=2)
    if len(files) != 1:
        frappe.throw('Attach exactly one private statement source file to this review')
    file = frappe.get_doc('File', files[0]); file.check_permission('read')
    content = file.get_content(); content = content.encode() if isinstance(content, str) else content
    if not content or len(content) > 10 * 1024 * 1024:
        frappe.throw('Statement file must be at most10MiB')
    return content


def _context(review):
    return {'bank': 'BCA', 'company': review.company, 'account': review.account_number, 'currency': 'IDR',
        'period_start': str(review.period_start), 'period_end': str(review.period_end), 'number_format': review.number_format,
        'opening_balance': review.opening_balance, 'closing_balance': review.closing_balance,
        'account_verified_from_source': bool(review.account_verified), 'unmarked_amounts_are_credit': bool(review.unmarked_credit),
        'corrections': json.loads(review.corrections_json or '{}'), 'summary_corrections': json.loads(review.summary_corrections_json or '{}')}


def _parse(review, selection=None):
    if review.format not in FORMATS:
        frappe.throw('Only CSV, XLSX and PDF statements are supported')
    request = {'content_base64': base64.b64encode(_source(review)).decode(), 'format': review.format, 'context': _context(review)}
    if selection is not None:
        request.update(selected_ids=selection, confirmed_ocr_ids=[row.source_row_id for row in review.rows if row.ocr_confirmed])
    try:
        result = subprocess.run(['/opt/erb-bank-python/bin/python', '/opt/erb-bank-parser/cli.py'],
            input=json.dumps(request).encode(), capture_output=True, timeout=90, check=False)
        if result.returncode or len(result.stdout) > 8 * 1024 * 1024:
            raise ValueError('Parser review required')
        parsed = json.loads(result.stdout)
        if parsed.get('error'):
            raise ValueError('Parser review required')
        return parsed
    except (ValueError, OSError, subprocess.SubprocessError):
        frappe.throw('BCA parsing needs review. Check the private file, period, account, number format and balances. Source bytes are retained.')


def _revision(parsed, review):
    return hashlib.sha256(json.dumps([{key: value for key, value in parsed.items() if key != 'selected_rows'}, _context(review)], sort_keys=True, default=str).encode()).hexdigest()


@frappe.whitelist(methods=['POST'])
def parse_review(name):
    review, account = _authorize(name)
    if review.native_import or review.status == 'Imported':
        frappe.throw('Retain imported sources and native results; do not reparse them')
    parsed = _parse(review)
    source_scope = hashlib.sha256(json.dumps([review.company, review.bank_account, parsed['source_sha256']]).encode()).hexdigest()
    existing = frappe.get_list('ERB BCA Review', filters={'source_scope': source_scope, 'name': ['!=', review.name]}, pluck='name', limit_page_length=1)
    if existing:
        frappe.throw('This exact source is already retained in BCA review ' + existing[0])
    overlaps = frappe.get_list('ERB BCA Review', filters={'company': review.company, 'bank_account': review.bank_account,
        'name': ['!=', review.name], 'source_sha256': ['is', 'set'], 'period_start': ['<=', review.period_end], 'period_end': ['>=', review.period_start]}, pluck='name', limit_page_length=101)
    if len(overlaps) > 100:
        frappe.throw('Overlap review budget exceeded; narrow the period')
    choices = {row.source_row_id: (row.selected, row.ocr_confirmed) for row in review.rows}
    token = _internal.set(True)
    try:
        review.rows = []
        for row in parsed['rows']:
            selected, confirmed = choices.get(row['id'], (0, 0))
            review.append('rows', {'source_row_id': row['id'], 'source_rows': json.dumps(row['source_rows']), 'page': row['page'],
                'statement_date': row.get('date'), 'description': row['description'], 'direction': row.get('direction'),
                'amount': float(Decimal(row.get('amount_minor', 0)) / 100), 'balance': float(Decimal(row.get('running_balance_minor', 0)) / 100),
                'ocr': row['ocr'], 'ocr_confidence': row.get('ocr_confidence'), 'ocr_confirmed': confirmed, 'selected': selected and row['valid'],
                'errors': '\n'.join(row['errors'])})
        review.update({'source_sha256': parsed['source_sha256'], 'source_scope': source_scope, 'review_revision': _revision(parsed, review),
            'parsed_json': json.dumps(parsed, sort_keys=True), 'status': 'Ready' if parsed['valid'] else 'Needs review',
            'issues': '\n'.join(parsed['issues']), 'overlaps': '\n'.join(overlaps)})
        review.save()
    finally:
        _internal.reset(token)
    return {'name': review.name, 'status': review.status, 'rows': len(review.rows)}


def same_source_cell(fieldtype, current, original):
    # JSON forms carry ISO dates; the database driver returns date objects.
    if fieldtype == 'Date' and current is not None and original is not None:
        return str(current) == str(original)
    # Native form validation normalizes empty Link/Data cells to an empty
    # string while stored unassigned links remain NULL. Both mean no value.
    if fieldtype in ('Data', 'Link', 'Small Text', 'Text', 'Long Text', 'Code', 'Select'):
        if current in (None, '') and original in (None, ''):
            return True
    return current == original


def protect_review(doc, method=None):
    if _internal.get():
        return
    managed = ('source_sha256', 'source_scope', 'review_revision', 'parsed_json', 'status', 'issues', 'overlaps', 'native_import', 'accepted_selection_json', 'accepted_actor')
    if doc.is_new():
        if any(doc.get(key) for key in managed if key != 'status') or doc.status not in (None, '', 'Upload') or doc.rows:
            frappe.throw('Parser and import evidence is managed by the BCA workflow', frappe.PermissionError)
        return
    before = doc.get_doc_before_save()
    if not before:
        return
    if any(not same_source_cell(doc.meta.get_field(key).fieldtype, doc.get(key), before.get(key)) for key in managed):
        frappe.throw('Parser and import evidence is immutable outside its workflow', frappe.PermissionError)
    old_rows = {row.name: row for row in before.rows}
    if len(doc.rows) != len(before.rows):
        frappe.throw('Source row membership is immutable', frappe.PermissionError)
    for row in doc.rows:
        old = old_rows.get(row.name)
        if not old:
            frappe.throw('Source row identity changed', frappe.PermissionError)
        for field in row.meta.fields:
            if field.fieldname not in ('selected', 'ocr_confirmed') and not same_source_cell(field.fieldtype, row.get(field.fieldname), old.get(field.fieldname)):
                frappe.throw('Use explicit corrections and parse again; source row provenance is immutable', frappe.PermissionError)
    if before.native_import:
        if any(row.selected != old_rows[row.name].selected or row.ocr_confirmed != old_rows[row.name].ocr_confirmed for row in doc.rows):
            frappe.throw('Retain the accepted import selection and OCR confirmations')
        fields = [field.fieldname for field in doc.meta.fields if field.fieldtype != 'Table']
        if any(not same_source_cell(doc.meta.get_field(key).fieldtype, doc.get(key), before.get(key)) for key in fields):
            frappe.throw('Imported bank sources and corrections cannot be changed')
    immutable_context = ('company', 'bank_account', 'source_file', 'format', 'number_format', 'account_number', 'period_start', 'period_end',
        'opening_balance', 'closing_balance', 'account_verified', 'unmarked_credit', 'corrections_json', 'summary_corrections_json', 'is_sample', 'genuine_evidence_reference')
    if any(not same_source_cell(doc.meta.get_field(key).fieldtype, doc.get(key), before.get(key)) for key in immutable_context):
        doc.status = 'Upload'; doc.review_revision = None


def protect_source_delete(doc, method=None):
    if doc.native_import:
        frappe.throw('Retain imported bank statement source and native import evidence', frappe.PermissionError)


def protect_source_file(doc, method=None):
    before = None if doc.is_new() else frappe.db.get_value('File', doc.name,
        ['attached_to_doctype', 'attached_to_name', 'file_url', 'file_name', 'is_private'], as_dict=True)
    links = [(doc.attached_to_doctype, doc.attached_to_name)]
    if before:
        links.append((before.attached_to_doctype, before.attached_to_name))
    for doctype, name in links:
        if doctype != 'ERB BCA Review' or not name:
            continue
        if not doc.is_private:
            frappe.throw('BCA statement source files must remain private', frappe.PermissionError)
        if frappe.db.get_value(doctype, name, 'native_import'):
            if method == 'on_trash' or (before and any(doc.get(key) != before.get(key) for key in before)) or doc.get('content'):
                frappe.throw('Retain the private source of the accepted bank import', frappe.PermissionError)


@frappe.whitelist(methods=['POST'])
def queue_import(name):
    review, account = _authorize(name)
    frappe.db.sql('SELECT name FROM `tabERB BCA Review` WHERE name=%s FOR UPDATE', (review.name,))
    review.reload()
    if review.native_import:
        if review.status == 'Queued':
            # A lost queue delivery never authorizes a new import identity. Inspect every exact source key first.
            parsed = _parse(review, json.loads(review.accepted_selection_json))
            existing = []
            for row in parsed['selected_rows']:
                key = hashlib.sha256(json.dumps([review.company, review.bank_account, row['id']]).encode()).hexdigest()
                existing.extend(frappe.get_list('Bank Transaction', filters={'transaction_id': 'ERB-BCA-' + key, 'bank_account': account.name}, pluck='name', limit_page_length=2))
            if existing:
                frappe.throw('Native import effects already exist. Retain this exact import and inspect its native logs before recovery; no rows were replayed.')
            from frappe.utils.background_jobs import is_job_enqueued
            if not is_job_enqueued('erb-bca:' + review.name):
                frappe.enqueue('easyrent_multicompany.bca_statement.run_reviewed_import', queue='default', timeout=180,
                    job_id='erb-bca:' + review.name, enqueue_after_commit=True, review_name=review.name, actor=review.accepted_actor)
        return {'review': review.name, 'native_import': review.native_import, 'status': review.status}
    if review.status != 'Ready' or not review.review_revision:
        frappe.throw('Parse, review and validate the private statement before import')
    if review.overlaps and not review.acknowledge_overlap:
        frappe.throw('Review overlapping statement periods before selecting rows')
    if review.is_sample and not frappe.local.site.startswith('bca-qa-'):
        frappe.throw('Reconstructed samples may be imported only in the isolated bank test site')
    if not review.is_sample and not review.genuine_evidence_reference:
        frappe.throw('Live bank imports require genuine private statement evidence')
    selection = [row.source_row_id for row in review.rows if row.selected]
    parsed = _parse(review, selection)
    if _revision(parsed, review) != review.review_revision:
        frappe.throw('Source or corrections changed; parse and review again')
    # Native importer consumes a private normalized file; the original is retained separately.
    native = frappe.get_doc({'doctype': 'Bank Statement Import', 'company': review.company, 'bank_account': review.bank_account,
        'bank': account.bank, 'reference_doctype': 'Bank Transaction', 'import_type': 'Insert New Records', 'submit_after_import': 1, 'mute_emails': 1}).insert()
    output = io.StringIO(); writer = csv.writer(output)
    columns = ['Date', 'Deposit', 'Withdrawal', 'Description', 'Reference Number', 'Transaction ID', 'Bank Account', 'Currency', 'ERP BCA Source Key']
    writer.writerow(columns)
    for row in parsed['selected_rows']:
        key = hashlib.sha256(json.dumps([review.company, review.bank_account, row['id']]).encode()).hexdigest()
        amount = str(Decimal(row['amount_minor']) / 100)
        writer.writerow([row['date'], amount if row['direction'] == 'CR' else '0', amount if row['direction'] == 'DB' else '0',
            row['description'], row.get('reference') or row['id'], 'ERB-BCA-' + key, review.bank_account, 'IDR', key])
    from frappe.utils.file_manager import save_file
    file = save_file('reviewed-bca-' + review.source_sha256[:12] + '.csv', output.getvalue(), native.doctype, native.name, is_private=1)
    native.import_file = file.file_url; native.save()
    # Frappe's native importer maps zero-based column indices, not header strings.
    mapping = dict(zip(map(str, range(len(columns))), ['date', 'deposit', 'withdrawal', 'description', 'reference_number', 'transaction_id', 'bank_account', 'currency', 'custom_erb_bca_source_key']))
    native.db_set('template_options', json.dumps({'column_to_field_map': mapping}))
    token = _internal.set(True)
    try:
        review.update({'status': 'Queued', 'native_import': native.name, 'accepted_selection_json': json.dumps(selection), 'accepted_actor': frappe.session.user})
        review.save()
    finally:
        _internal.reset(token)
    frappe.enqueue('easyrent_multicompany.bca_statement.run_reviewed_import', queue='default', timeout=180,
        job_id='erb-bca:' + review.name, enqueue_after_commit=True, review_name=review.name, actor=frappe.session.user)
    return {'review': review.name, 'native_import': native.name, 'status': 'Queued'}


def run_reviewed_import(review_name, actor):
    previous = frappe.session.user
    try:
        if not frappe.db.get_value('User', actor, 'enabled'):
            frappe.throw('The original Finance user is no longer enabled', frappe.PermissionError)
        frappe.set_user(actor)
        review, account = _authorize(review_name)
        frappe.db.sql('SELECT name FROM `tabBank Account` WHERE name=%s FOR UPDATE', (account.name,))
        native = frappe.get_doc('Bank Statement Import', review.native_import); native.check_permission('write')
        if review.status == 'Imported':
            return
        parsed = _parse(review, json.loads(review.accepted_selection_json))
        if _revision(parsed, review) != review.review_revision:
            frappe.throw('Accepted source revision changed; retain the queued operation for review')
        # Use native importer directly. The upstream module-level wrapper rewrites global Bank mappings;
        # neither that rewrite nor its scheduler-admission requirement belongs to this user-triggered import.
        if native.status != 'Success':
            # A previous execution may have committed some native rows. Never replay uncertain effects.
            existing = any(frappe.db.exists('Bank Transaction', {'bank_account': account.name,
                'transaction_id': 'ERB-BCA-' + hashlib.sha256(json.dumps([review.company, review.bank_account, row['id']]).encode()).hexdigest()})
                for row in parsed['selected_rows'])
            if existing or native.status != 'Pending':
                frappe.throw('Inspect the existing native import logs and exact row identities before recovery; no rows were replayed.')
            from frappe.core.doctype.data_import.importer import Importer
            Importer('Bank Transaction', data_import=native).import_data()
            native.reload()
        complete = native.status == 'Success'
        for row in parsed['selected_rows']:
            key = hashlib.sha256(json.dumps([review.company, review.bank_account, row['id']]).encode()).hexdigest()
            names = frappe.get_list('Bank Transaction', filters={'transaction_id': 'ERB-BCA-' + key, 'bank_account': account.name}, pluck='name', limit_page_length=2)
            if len(names) != 1:
                complete = False; continue
            transaction = frappe.get_doc('Bank Transaction', names[0]); transaction.check_permission('read')
            expected_deposit = Decimal(row['amount_minor']) / 100 if row['direction'] == 'CR' else Decimal(0)
            expected_withdrawal = Decimal(row['amount_minor']) / 100 if row['direction'] == 'DB' else Decimal(0)
            if (str(transaction.date) != row['date'] or transaction.currency != 'IDR' or transaction.docstatus != 1
                or transaction.custom_erb_bca_source_key not in (None, '', key)
                or Decimal(str(transaction.deposit)) != expected_deposit or Decimal(str(transaction.withdrawal)) != expected_withdrawal):
                complete = False; continue
            if not transaction.custom_erb_bca_source_key:
                # Recover provenance from this exact accepted operation, without changing financial fields.
                transaction.db_set('custom_erb_bca_source_key', key, update_modified=False)
            child = next(item for item in review.rows if item.source_row_id == row['id'])
            child.bank_transaction = transaction.name
        token = _internal.set(True)
        try:
            review.status = 'Imported' if complete else 'Needs review'; review.save()
        finally:
            _internal.reset(token)
        frappe.publish_realtime('doc_update', {'doctype': review.doctype, 'name': review.name}, user=actor)
    finally:
        frappe.set_user(previous)


@frappe.whitelist(methods=['POST'])
def refresh_import(name):
    review, _ = _authorize(name)
    if not review.native_import or frappe.db.get_value('Bank Statement Import', review.native_import, 'status') != 'Success':
        frappe.throw('Only completed native imports can be verified here; inspect pending or partial import logs')
    # Success is terminal: run_reviewed_import only reads back its existing rows in this path.
    run_reviewed_import(review.name, frappe.session.user)
    review.reload()
    return {'review': review.name, 'status': review.status, 'native_import': review.native_import}
