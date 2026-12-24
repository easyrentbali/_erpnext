"""Transactional, draft-only booking adapter for the existing full-GDB site.

No handler creates schema, commits mid-operation or bypasses native permissions.
"""
from contextvars import ContextVar
from functools import wraps
from datetime import date
from decimal import Decimal
from pathlib import Path
import hashlib
import html
import json
import re
from urllib.parse import quote
import frappe
from .api import allowed_companies

SITE = 'full-gdb-20261218'
DATABASE = 'accounting_full_gdb_20261218'
KINDS = ('invoice', 'payment', 'deposit_receipt', 'deposit_release', 'refund')
_internal = ContextVar('erb_booking_sync_internal', default=False)


def _transactional_connector(function):
    @wraps(function)
    def execute(*args, **kwargs):
        token = _internal.set(True)
        try:
            return function(*args, **kwargs)
        finally:
            _internal.reset(token)
    return execute


def _identity(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 200 or any(ord(c) < 32 for c in value):
        frappe.throw('Invalid immutable source identity')
    return value


def _target(expected_database, company=None):
    if expected_database != SITE or frappe.local.site != SITE or frappe.conf.db_name != DATABASE or frappe.session.user == 'Guest':
        frappe.throw('This connector is restricted to the approved full-data site', frappe.PermissionError)
    permitted = [name for name in allowed_companies() if name in ('PT EBM', 'PT AIZE')]
    if company is not None and company not in permitted:
        frappe.throw('Destination company is not permitted', frappe.PermissionError)
    return permitted


def _validate(operation_key, source_id):
    if not re.fullmatch(r'[a-f0-9]{64}', str(operation_key)):
        frappe.throw('Invalid operation identity')
    _identity(source_id)


def _document(document, revision):
    if not isinstance(document, dict) or len(json.dumps(document)) > 32768:
        frappe.throw('Invalid source document')
    _identity(document.get('sourceId')); _identity(document.get('reference'))
    if document.get('description') is not None and (not isinstance(document['description'], str) or len(document['description']) > 2000):
        frappe.throw('Source description exceeds the reviewed limit')
    if not re.fullmatch(r'[a-f0-9]{64}', str(revision)) or document.get('kind') not in KINDS:
        frappe.throw('Invalid source revision or kind')
    if document.get('refundMode') is not None and (document['kind'] != 'refund' or document['refundMode'] not in ('cash', 'credit_note')):
        frappe.throw('Invalid refund classification')
    if date.fromisoformat(document.get('sourceDate', '')).isoformat() != document['sourceDate']:
        frappe.throw('A valid source accounting date is required')
    decimals = document.get('currencyDecimals')
    if type(decimals) is not int or not 0 <= decimals <= 6 or not re.fullmatch(r'[A-Z]{3}', str(document.get('currency'))):
        frappe.throw('Native currency/precision mapping required')
    minor = document.get('amountMinor')
    if not isinstance(minor, str) or not re.fullmatch(r'[1-9][0-9]{0,15}', minor) or int(minor) > 9007199254740991:
        frappe.throw('Source monetary precision requires review')
    lines = document.get('sourceLineIds')
    if not isinstance(lines, list) or len(lines) > 1000 or len(lines) != len(set(lines)) or (document['kind'] == 'invoice' and not lines):
        frappe.throw('Invalid immutable line membership')
    for line in lines:
        _identity(line)
    if document['kind'] != 'invoice':
        _identity(document.get('recordedSettlementId'))
    if document['kind'] in ('refund', 'deposit_release'):
        _identity(document.get('originalDocumentId'))
    fingerprint = hashlib.sha256(json.dumps([document, revision], sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return Decimal(minor).scaleb(-decimals), fingerprint


def _minor(value, decimals):
    value = Decimal(str(value)).scaleb(decimals)
    if not value.is_finite() or value != value.to_integral_value():
        frappe.throw('Native monetary precision differs')
    return str(int(value))


def _scope(company, source_id, kind):
    return hashlib.sha256(json.dumps([DATABASE, company, source_id, kind], separators=(',', ':')).encode()).hexdigest()


def _read_operation(filters):
    names = frappe.get_list('ERB Booking Sync', filters=filters, pluck='name', limit_page_length=2)
    if len(names) > 1:
        frappe.throw('Ambiguous native operation identity')
    if not names:
        return None
    doc = frappe.get_doc('ERB Booking Sync', names[0]); doc.check_permission('read')
    return doc


def _result(operation):
    source = json.loads(operation.source_payload)
    native = frappe.get_doc(operation.native_doctype, operation.native_name); native.check_permission('read')
    mapping = frappe.get_doc('ERB Sync Mapping', operation.mapping); mapping.check_permission('read')
    if native.company != operation.company or str(native.posting_date) != source['sourceDate']:
        return {'review_code': 'SOURCE_CHANGED'}
    currency = native.currency if operation.native_doctype == 'Sales Invoice' else native.paid_from_account_currency if operation.native_doctype == 'Payment Entry' else frappe.get_cached_value('Company', native.company, 'default_currency')
    amount = abs(Decimal(str(native.grand_total))) if operation.native_doctype == 'Sales Invoice' else Decimal(str(native.paid_amount)) if operation.native_doctype == 'Payment Entry' else Decimal(str(native.total_debit))
    if currency != source['currency'] or _minor(amount, source['currencyDecimals']) != source['amountMinor']:
        return {'review_code': 'SOURCE_CHANGED'}
    if operation.native_doctype == 'Sales Invoice' and bool(native.is_return) != (source['kind'] == 'refund'):
        return {'review_code': 'SOURCE_CHANGED'}
    if operation.native_doctype == 'Sales Invoice' and native.customer != mapping.customer:
        return {'review_code': 'SOURCE_CHANGED'}
    expected_direction = 'Pay' if source.get('refundMode') == 'cash' else 'Receive'
    if operation.native_doctype == 'Payment Entry' and (native.payment_type != expected_direction or native.party_type != 'Customer' or native.party != mapping.customer):
        return {'review_code': 'SOURCE_CHANGED'}
    result = {'operationKey': operation.operation_key, 'sourceId': operation.source_id,
        'state': {0: 'draft', 1: 'posted'}.get(native.docstatus, 'needs_review'), 'destinationId': native.name,
        'destinationUrl': 'https://erpnext.intra.easyrentbali.com/full-data-document/' + frappe.scrub(operation.native_doctype).replace('_', '-') + '/' + quote(native.name, safe=''),
        'amountMinor': source['amountMinor'], 'currency': currency}
    if operation.native_doctype == 'Sales Invoice':
        result['residualMinor'] = _minor(abs(Decimal(str(native.outstanding_amount))), source['currencyDecimals'])
    return result


def _imported_matches(native, source_id, source_sha):
    path = Path('/home/frappe/frappe-bench/sites/.full-gdb-20261218/erpnext-checkpoint.json')
    if not source_id or not source_sha or len(source_sha) != 64 or not path.is_file() or path.stat().st_size > 16 * 1024 * 1024:
        return False
    evidence = json.loads(path.read_text()); original = evidence.get('operations', {}).get(source_id, {})
    return evidence.get('source_sha256') == source_sha and original.get('doctype') == native.doctype and original.get('name') == native.name and native.custom_zahir_source_id == source_id


def _original(mapping, source):
    if mapping.original_doctype not in ('Sales Invoice', 'Payment Entry', 'Journal Entry') or not mapping.original_name or not source.get('originalDocumentId'):
        return None
    native = frappe.get_doc(mapping.original_doctype, mapping.original_name); native.check_permission('read')
    if native.company != mapping.company or native.docstatus != 1:
        return None
    operation = _read_operation({'company': mapping.company, 'source_id': source['originalDocumentId']})
    if operation:
        return native if operation.native_doctype == native.doctype and operation.native_name == native.name else None
    return native if _imported_matches(native, source['originalDocumentId'], mapping.legacy_source_sha256) else None


@frappe.whitelist(methods=['POST'])
def companies(expected_database):
    return [{'id': name, 'name': name} for name in _target(expected_database)]


@frappe.whitelist(methods=['POST'])
def readback(operation_key, source_id, company, expected_database):
    _target(expected_database, company); _validate(operation_key, source_id)
    operation = _read_operation({'operation_key': operation_key, 'source_id': source_id, 'company': company})
    return _result(operation) if operation else None


def _account(name, company, root_type=None, account_type=None):
    if not name:
        return False
    account = frappe.get_doc('Account', name); account.check_permission('read')
    if root_type == 'Liability' and account.account_type in ('Payable', 'Receivable'):
        return False
    return account.company == company and not account.is_group and account.account_currency == frappe.get_cached_value('Company', company, 'default_currency') and (not root_type or account.root_type == root_type) and (not account_type or account.account_type == account_type)


def _legacy_reference_candidates(reference):
    compact = re.sub(r'\s+', '', str(reference)).upper()
    match = re.fullmatch(r'(?:(?:PI|INV)-?)?(\d+)(?:[.-]\d+)?', compact)
    labels = {str(reference), compact}
    if match:
        root = match.group(1)
        labels.update((root, 'PI' + root, 'PI ' + root, 'INV' + root))
    return sorted(labels)


def _owned_distinct_invoice(name, document):
    if document['kind'] != 'invoice':
        return False
    candidate = frappe.get_doc('Sales Invoice', name); candidate.check_permission('read')
    if candidate.custom_gdb_reference or candidate.custom_zahir_source_id:
        return False
    owned = _read_operation({'native_doctype': 'Sales Invoice', 'native_name': name, 'company': candidate.company, 'kind': 'invoice'})
    if not owned or candidate.custom_erb_sync_operation != owned.operation_key:
        return False
    mapping = frappe.get_doc('ERB Sync Mapping', owned.mapping); mapping.check_permission('read')
    if mapping.legacy_doctype or mapping.legacy_name:
        return False
    original = json.loads(owned.source_payload)
    if original.get('reference') == document['reference'] or original.get('sourceId') == document['sourceId']:
        return False
    first, second = set(original.get('sourceLineIds', [])), set(document['sourceLineIds'])
    result = _result(owned)
    return bool(first and second and first.isdisjoint(second) and result.get('state') in ('draft', 'posted') and not result.get('review_code'))


@frappe.whitelist(methods=['POST'])
@_transactional_connector
def create_draft(operation_key, document, company, source_revision, expected_database):
    _target(expected_database, company)
    document = frappe.parse_json(document) if isinstance(document, str) else document
    amount, fingerprint = _document(document, source_revision); _validate(operation_key, document['sourceId'])
    # Native permission check preceded the short company-row lock; transaction ends with the HTTP request.
    frappe.db.sql('SELECT name FROM `tabCompany` WHERE name=%s FOR UPDATE', (company,))
    scope = _scope(company, document['sourceId'], document['kind'])
    existing = _read_operation({'source_scope': scope})
    if existing:
        if existing.operation_key != operation_key or existing.source_fingerprint != fingerprint:
            return {'review_code': 'SOURCE_CHANGED'}
        return _result(existing)
    if not frappe.get_list('ERB Sync Company', filters={'company': company, 'enabled': 1}, pluck='name', limit_page_length=1):
        return {'review_code': 'TARGET_DISABLED'}
    names = frappe.get_list('ERB Sync Mapping', filters={'company': company, 'source_id': document['sourceId'], 'kind': document['kind']}, pluck='name', limit_page_length=2)
    if len(names) != 1:
        return {'review_code': 'MAPPING_REQUIRED'}
    mapping = frappe.get_doc('ERB Sync Mapping', names[0]); mapping.check_permission('read')
    if not mapping.reviewed or not mapping.evidence_reference or not mapping.customer or mapping.currency != document['currency']:
        return {'review_code': 'MAPPING_REQUIRED'}
    base_currency = frappe.get_cached_value('Company', company, 'default_currency')
    if mapping.currency != base_currency or document['currencyDecimals'] != frappe.get_precision('Sales Invoice', 'grand_total', currency=mapping.currency):
        return {'review_code': 'MAPPING_REQUIRED'}
    customer = frappe.get_doc('Customer', mapping.customer); customer.check_permission('read')
    native = None
    if mapping.legacy_doctype and mapping.legacy_name:
        if mapping.legacy_doctype not in ('Sales Invoice', 'Payment Entry', 'Journal Entry'):
            return {'review_code': 'LEGACY_REVIEW'}
        native = frappe.get_doc(mapping.legacy_doctype, mapping.legacy_name); native.check_permission('read')
        if native.company != company or not _imported_matches(native, mapping.legacy_operation_id, mapping.legacy_source_sha256):
            return {'review_code': 'LEGACY_REVIEW'}
        if document['kind'] in ('invoice', 'refund') and (native.doctype != 'Sales Invoice' or native.customer != mapping.customer):
            return {'review_code': 'LEGACY_REVIEW'}
        if document['kind'] == 'payment' and (native.doctype != 'Payment Entry' or native.payment_type != 'Receive' or native.party_type != 'Customer' or native.party != mapping.customer):
            return {'review_code': 'LEGACY_REVIEW'}
        if document['kind'] in ('deposit_receipt', 'deposit_release') and (native.doctype != 'Journal Entry' or not any(row.party_type == 'Customer' and row.party == mapping.customer for row in native.accounts)):
            return {'review_code': 'LEGACY_REVIEW'}
    elif document['kind'] == 'invoice' or document['kind'] == 'refund' and document.get('refundMode') != 'cash':
        labels = _legacy_reference_candidates(document['reference'])
        candidates = frappe.get_list('Sales Invoice', filters={'company': company, 'docstatus': ['!=', 2]},
            or_filters={'name': ['in', labels], 'custom_gdb_reference': ['in', labels], 'remarks': 'Zahir source ' + document['reference']},
            pluck='name', limit_page_length=51)
        if len(candidates) > 50 or any(not _owned_distinct_invoice(name, document) for name in candidates):
            return {'review_code': 'LEGACY_REVIEW'}
        candidates = frappe.get_list('Sales Invoice', filters={'company': company, 'docstatus': ['!=', 2],
            'custom_zahir_source_id': ['is', 'set'], 'customer': mapping.customer, 'posting_date': document['sourceDate'],
            'currency': mapping.currency, 'grand_total': float(amount)}, pluck='name', limit_page_length=1)
        if candidates:
            return {'review_code': 'LEGACY_REVIEW'}
        if mapping.tax_policy != 'explicit_no_tax' or not _account(mapping.income_account, company, 'Income') or not _account(mapping.receivable_account, company, account_type='Receivable') or not mapping.cost_center or not mapping.uom or not mapping.price_list:
            return {'review_code': 'MAPPING_REQUIRED'}
        cost = frappe.get_doc('Cost Center', mapping.cost_center); cost.check_permission('read')
        price = frappe.get_doc('Price List', mapping.price_list); price.check_permission('read')
        if cost.company != company or cost.is_group or price.currency != mapping.currency or not price.selling:
            return {'review_code': 'MAPPING_REQUIRED'}
        original = _original(mapping, document) if document['kind'] == 'refund' else None
        if document['kind'] == 'refund' and (not original or original.doctype != 'Sales Invoice' or original.customer != mapping.customer):
            return {'review_code': 'POSTING_REQUIRED'}
        values = {'doctype': 'Sales Invoice', 'company': company, 'customer': mapping.customer, 'posting_date': document['sourceDate'],
            'set_posting_time': 1, 'posting_time': '00:00:00', 'due_date': document['sourceDate'], 'currency': mapping.currency,
            'conversion_rate': 1, 'selling_price_list': mapping.price_list, 'price_list_currency': mapping.currency, 'plc_conversion_rate': 1,
            'update_stock': 0, 'taxes_and_charges': None, 'taxes': [], 'debit_to': mapping.receivable_account,
            'items': [{'item_name': (document.get('description') or document['reference'])[:140], 'description': html.escape(document.get('description') or document['reference']), 'qty': -1 if original else 1,
                'rate': float(amount), 'uom': mapping.uom, 'stock_uom': mapping.uom, 'conversion_factor': 1,
                'income_account': mapping.income_account, 'cost_center': mapping.cost_center}],
            'custom_erb_sync_operation': operation_key, 'custom_erb_source_reference': document['reference'], 'remarks': 'ERP sync ' + operation_key}
        if original:
            values.update(is_return=1, return_against=original.name)
        native = frappe.get_doc(values).insert()
    elif document['kind'] == 'payment' or document['kind'] == 'refund' and document.get('refundMode') == 'cash':
        cash_refund = document.get('refundMode') == 'cash'
        original = _original(mapping, document) if document.get('originalDocumentId') else None
        if document.get('originalDocumentId') and (not original or (not cash_refund and (original.doctype != 'Sales Invoice' or original.customer != mapping.customer))):
            return {'review_code': 'POSTING_REQUIRED'}
        if not _account(mapping.receivable_account, company, account_type='Receivable') or not _account(mapping.bank_account, company, account_type='Bank'):
            return {'review_code': 'MAPPING_REQUIRED'}
        if cash_refund:
            if not original or original.doctype != 'Payment Entry' or original.payment_type != 'Receive' or original.party_type != 'Customer' or original.party != mapping.customer or original.paid_from_account_currency != mapping.currency:
                return {'review_code': 'SETTLEMENT_REQUIRED'}
            frappe.db.sql('SELECT name FROM `tabPayment Entry` WHERE name=%s FOR UPDATE', (original.name,))
            refunds = frappe.get_list('ERB Booking Sync', filters={'company': company, 'kind': 'refund', 'original_name': original.name},
                fields=['source_payload', 'native_doctype', 'native_name'], limit_page_length=1001)
            if len(refunds) > 1000:
                return {'review_code': 'SETTLEMENT_REQUIRED'}
            reserved = Decimal(0)
            for refund in refunds:
                old = json.loads(refund.source_payload)
                if old.get('refundMode') == 'cash' and frappe.db.get_value(refund.native_doctype, refund.native_name, 'docstatus') != 2:
                    reserved += Decimal(old['amountMinor']).scaleb(-old['currencyDecimals'])
            if amount + reserved > Decimal(str(original.paid_amount)):
                return {'review_code': 'SETTLEMENT_REQUIRED'}
        if frappe.get_list('Payment Entry', filters={'company': company, 'reference_no': document['reference']}, pluck='name', limit_page_length=1):
            return {'review_code': 'LEGACY_REVIEW'}
        if frappe.get_list('Payment Entry', filters={'company': company, 'docstatus': ['!=', 2],
            'custom_zahir_source_id': ['is', 'set'], 'party_type': 'Customer', 'party': mapping.customer,
            'posting_date': document['sourceDate'], 'paid_from_account_currency': mapping.currency,
            'paid_amount': float(amount)}, pluck='name', limit_page_length=1):
            return {'review_code': 'LEGACY_REVIEW'}
        # Allocation is deliberately deferred to native Finance review; no manual paid flag creates it.
        native = frappe.get_doc({'doctype': 'Payment Entry', 'payment_type': 'Pay' if cash_refund else 'Receive', 'party_type': 'Customer', 'party': mapping.customer,
            'company': company, 'posting_date': document['sourceDate'], 'paid_from': mapping.bank_account if cash_refund else mapping.receivable_account, 'paid_to': mapping.receivable_account if cash_refund else mapping.bank_account,
            'paid_from_account_currency': mapping.currency, 'paid_to_account_currency': mapping.currency, 'paid_amount': float(amount),
            'received_amount': float(amount), 'source_exchange_rate': 1, 'target_exchange_rate': 1,
            'reference_no': document['reference'], 'reference_date': document['sourceDate'], 'custom_erb_sync_operation': operation_key,
            'custom_erb_source_reference': document['reference']}).insert()
    else:
        if not _account(mapping.liability_account, company, 'Liability') or not _account(mapping.bank_account, company, account_type='Bank'):
            return {'review_code': 'MAPPING_REQUIRED'}
        inbound = document['kind'] == 'deposit_receipt'
        original = _original(mapping, document) if not inbound else None
        if not inbound:
            if not original or original.doctype != 'Journal Entry':
                return {'review_code': 'POSTING_REQUIRED'}
            available = sum(Decimal(str(row.credit_in_account_currency or 0)) - Decimal(str(row.debit_in_account_currency or 0)) for row in original.accounts if row.account == mapping.liability_account)
            releases = frappe.get_list('ERB Booking Sync', filters={'company': company, 'kind': 'deposit_release', 'original_name': original.name}, fields=['source_payload', 'native_doctype', 'native_name'], limit_page_length=1001)
            if len(releases) > 1000:
                return {'review_code': 'SETTLEMENT_REQUIRED'}
            reserved = Decimal(0)
            for release in releases:
                if frappe.db.get_value(release.native_doctype, release.native_name, 'docstatus') != 2:
                    old = json.loads(release.source_payload); reserved += Decimal(old['amountMinor']).scaleb(-old['currencyDecimals'])
            if available <= 0 or amount + reserved > available:
                return {'review_code': 'SETTLEMENT_REQUIRED'}
        debit, credit = (mapping.bank_account, mapping.liability_account) if inbound else (mapping.liability_account, mapping.bank_account)
        native = frappe.get_doc({'doctype': 'Journal Entry', 'company': company, 'posting_date': document['sourceDate'], 'voucher_type': 'Journal Entry',
            'accounts': [{'account': account, 'debit_in_account_currency': float(amount) if is_debit else 0,
                'credit_in_account_currency': 0 if is_debit else float(amount), 'account_currency': mapping.currency, 'exchange_rate': 1} for account, is_debit in [(debit, True), (credit, False)]],
            'custom_erb_sync_operation': operation_key, 'custom_erb_source_reference': document['reference'], 'user_remark': document['reference'] + ' / ' + customer.customer_name}).insert()
    token = _internal.set(True)
    try:
        operation = frappe.get_doc({'doctype': 'ERB Booking Sync', 'operation_key': operation_key, 'source_scope': scope,
            'company': company, 'source_id': document['sourceId'], 'kind': document['kind'], 'source_revision': source_revision,
            'source_payload': json.dumps(document, sort_keys=True), 'source_fingerprint': fingerprint, 'mapping': mapping.name,
            'native_doctype': native.doctype, 'native_name': native.name, 'original_name': mapping.original_name}).insert()
    finally:
        _internal.reset(token)
    result = _result(operation)
    if result.get('review_code'):
        frappe.throw('Native draft differs from the accepted source. This operation was rolled back.')
    return result


def protect_operation(doc, method=None):
    if not _internal.get():
        frappe.throw('Sync operation identities and evidence are immutable', frappe.PermissionError)


def protect_mapping(doc, method=None):
    if doc.is_new():
        return
    if frappe.db.exists('ERB Booking Sync', {'mapping': doc.name}):
        before = doc.get_doc_before_save()
        for field in doc.meta.fields:
            if field.fieldname != 'reviewed' and before and doc.get(field.fieldname) != before.get(field.fieldname):
                frappe.throw('A used mapping cannot be retargeted; retain its existing operation for review')


def draft_only(doc, method=None):
    fields = ('custom_erb_sync_operation', 'custom_erb_source_reference')
    before = doc.get_doc_before_save()
    if not _internal.get() and any(doc.get(field) and (doc.is_new() or (before and doc.get(field) != before.get(field))) for field in fields):
        frappe.throw('Sync links are managed only by the transactional connector', frappe.PermissionError)
    # Frappe Administrator resolves every role, including this dedicated bot role.
    if frappe.session.user != 'Administrator' and 'ERB Sync Bot' in frappe.get_roles() and doc.docstatus != 0:
        frappe.throw('Connector accounts create drafts only. Native Finance approval is required.', frappe.PermissionError)
