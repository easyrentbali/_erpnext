"""Run only against the named offline restored ERPNext test site; no web server."""
import hashlib
import json
import os
import sys
import trace

if os.environ.get('ERB_SYNC_ISOLATED_ACCEPTANCE') != '1' or os.environ.get('ERB_SYNC_TEST_DB_HOST') != 'accounting-sync-20261222-erp-qa-db':
    raise RuntimeError('Never run this fixture against a live accounting service')

observed_lines = {}
def observe(frame, event, argument):
    filename = frame.f_code.co_filename
    if filename.endswith(('/booking_sync.py', '/booking_sync_install.py')):
        if event == 'line':
            observed_lines.setdefault(filename, set()).add(frame.f_lineno)
        return observe
    return None
sys.settrace(observe)

import frappe
from easyrent_multicompany.booking_sync_install import setup
from easyrent_multicompany import booking_sync as service

SITE = 'full-gdb-20261218'
frappe.init(site=SITE, sites_path='/home/frappe/frappe-bench/sites')
frappe.connect()
try:
    assert frappe.conf.db_host == os.environ['ERB_SYNC_TEST_DB_HOST']
    assert frappe.conf.pause_scheduler and frappe.conf.mute_emails
    frappe.set_user('Administrator')
    setup()
    from easyrent_multicompany.bca_install import setup as setup_bank_review
    from easyrent_multicompany.navigation import setup_sidebar
    setup_bank_review(); setup_sidebar()
    frappe.db.commit()  # Additive module metadata in this isolated restore only.
    company = 'PT EBM'
    income = frappe.get_list('Account', filters={'company': company, 'root_type': 'Income', 'is_group': 0}, pluck='name', limit_page_length=1)[0]
    receivable = frappe.get_list('Account', filters={'company': company, 'account_type': 'Receivable', 'is_group': 0}, pluck='name', limit_page_length=1)[0]
    center = frappe.get_list('Cost Center', filters={'company': company, 'is_group': 0}, pluck='name', limit_page_length=1)[0]
    customer = frappe.get_doc({'doctype': 'Customer', 'customer_name': 'ISOLATED SYNC SAMPLE — BUDI', 'customer_type': 'Individual',
        'customer_group': 'Zahir Customers', 'territory': 'All Territories'}).insert()
    bot_email = 'isolated-sync-bot@team.easyrentbali.com'
    frappe.get_doc({'doctype': 'User', 'email': bot_email, 'first_name': 'Isolated sync bot', 'send_welcome_email': 0,
        'roles': [{'role': 'Accounts User'}, {'role': 'ERB Sync Bot'}]}).insert()
    frappe.get_doc({'doctype': 'User Permission', 'user': bot_email, 'allow': 'Company', 'for_value': company, 'apply_to_all_doctypes': 1}).insert()
    frappe.get_doc({'doctype': 'ERB Sync Company', 'company': company, 'enabled': 1}).insert()
    mapping = frappe.get_doc({'doctype': 'ERB Sync Mapping', 'company': company, 'source_id': 'isolated:line:primary',
        'kind': 'invoice', 'reviewed': 1, 'evidence_reference': 'RECONSTRUCTED ISOLATED FIXTURE — NOT A LIVE BOOKING',
        'customer': customer.name, 'currency': 'IDR', 'income_account': income, 'receivable_account': receivable,
        'cost_center': center, 'uom': 'Nos', 'price_list': 'Zahir Selling', 'tax_policy': 'explicit_no_tax'}).insert()
    decimals = frappe.get_precision('Sales Invoice', 'grand_total', currency='IDR')
    source = {'sourceId': mapping.source_id, 'kind': 'invoice', 'reference': 'ISOLATED-SYNC-PRIMARY',
        'sourceLineIds': ['isolated:primary'], 'sourceDate': '2026-12-01', 'currency': 'IDR', 'currencyDecimals': decimals,
        'amountMinor': str(100000 * 10 ** decimals), 'description': 'Toyota Avanza — BUDI / reconstructed isolated sample'}
    operation = hashlib.sha256(b'isolated-erpnext-primary-v1').hexdigest()
    frappe.set_user(bot_email)
    assert service.readback(operation, mapping.source_id, company, SITE) is None
    result = service.create_draft(operation, source, company, 'a' * 64, SITE)
    assert result['state'] == 'draft' and result['amountMinor'] == source['amountMinor'], result
    assert result['destinationUrl'].startswith('https://erpnext.intra.easyrentbali.com/full-data-document/'), result
    assert service.create_draft(operation, source, company, 'a' * 64, SITE)['destinationId'] == result['destinationId']
    assert service.create_draft(operation, {**source, 'amountMinor': '1'}, company, 'a' * 64, SITE)['review_code'] == 'SOURCE_CHANGED'
    invoice = frappe.get_doc('Sales Invoice', result['destinationId'])
    assert invoice.items[0].item_name == source['description']
    frappe.db.savepoint('bot_post_denial')
    try:
        invoice.submit()
    except frappe.PermissionError:
        frappe.db.rollback(save_point='bot_post_denial')
    else:
        raise AssertionError('Connector bot posted an invoice')
    try:
        service.readback(operation, mapping.source_id, 'PT AIZE', SITE)
    except frappe.PermissionError:
        pass
    else:
        raise AssertionError('Unauthorized company access succeeded')
    frappe.set_user('Administrator')
    invoice.reload(); invoice.submit()
    result = service.readback(operation, mapping.source_id, company, SITE)
    assert result['state'] == 'posted' and result['residualMinor'] == source['amountMinor']
    gl = frappe.get_list('GL Entry', filters={'voucher_type': 'Sales Invoice', 'voucher_no': invoice.name, 'is_cancelled': 0}, fields=['debit', 'credit'], limit_page_length=100)
    assert sum(row.debit for row in gl) == sum(row.credit for row in gl)
    assert frappe.db.count('ERB Booking Sync', {'source_id': mapping.source_id}) == 1
    cases = ['native_additive_install', 'draft_create', 'duplicate_replay', 'changed_source_denial', 'bot_post_denial',
        'company_denial', 'native_finance_post', 'balanced_gl', 'exact_residual_readback']

    def mapped_document(kind, suffix, amount, **extra):
        doc = frappe.get_doc({'doctype': 'ERB Sync Mapping', **{key: mapping.get(key) for key in ('company', 'customer', 'currency', 'income_account', 'receivable_account', 'cost_center', 'uom', 'price_list', 'tax_policy')},
            'source_id': 'isolated:line:' + suffix, 'kind': kind, 'reviewed': 1, 'evidence_reference': 'RECONSTRUCTED ISOLATED FIXTURE', **extra}).insert()
        payload = {**source, 'sourceId': doc.source_id, 'kind': kind, 'reference': 'ISOLATED-SYNC-' + suffix,
            'sourceLineIds': [doc.source_id], 'amountMinor': str(amount * 10 ** decimals)}
        if kind != 'invoice':
            payload['recordedSettlementId'] = 'isolated-recorded-evidence:' + suffix
            payload['originalDocumentId'] = mapping.source_id
        return doc, payload, hashlib.sha256(doc.source_id.encode()).hexdigest()

    for suffix in ('2', '5'):
        mapped, payload, key = mapped_document('invoice', suffix, 25000)
        frappe.set_user(bot_email); created = service.create_draft(key, payload, company, 'a' * 64, SITE)
        assert created['state'] == 'draft'
        frappe.set_user('Administrator'); frappe.get_doc('Sales Invoice', created['destinationId']).submit()
        assert service.readback(key, payload['sourceId'], company, SITE)['state'] == 'posted'
    cases.append('primary_and_multiple_suffixes')
    family = []
    for suffix, reference in [('numeric-primary', '938501'), ('numeric-one', '938501-1'), ('numeric-two', '938501-2')]:
        mapped, payload, key = mapped_document('invoice', suffix, 23000)
        payload['reference'] = reference
        result = service.create_draft(key, payload, company, 'b' * 64, SITE)
        assert result['state'] == 'draft', result
        family.append((mapped, payload, key, result))
    assert len({row[3]['destinationId'] for row in family}) == 3
    mapped, overlap, key = mapped_document('invoice', 'numeric-overlap', 23000)
    overlap['reference'] = '938501-3'; overlap['sourceLineIds'] = family[0][1]['sourceLineIds']
    # ERPNext's native generated names do not normally match source labels;
    # directly exercise the guard used when a candidate does share a parent label.
    assert not service._owned_distinct_invoice(family[0][3]['destinationId'], overlap)
    assert service._owned_distinct_invoice(family[0][3]['destinationId'], family[1][1])
    cases.extend(['numeric_primary_two_suffixes_distinct_owned_records', 'owned_parent_overlapping_lines_blocked'])

    bank = frappe.get_list('Account', filters={'company': company, 'is_group': 0, 'account_type': 'Bank'}, pluck='name', limit_page_length=1)[0]
    mapped, payload, key = mapped_document('payment', 'partial-payment', 40000,
        bank_account=bank, original_doctype='Sales Invoice', original_name=invoice.name)
    frappe.set_user(bot_email); created = service.create_draft(key, payload, company, 'a' * 64, SITE)
    assert created['state'] == 'draft'
    frappe.set_user('Administrator'); payment = frappe.get_doc('Payment Entry', created['destinationId'])
    payment.append('references', {'reference_doctype': 'Sales Invoice', 'reference_name': invoice.name, 'allocated_amount': 40000})
    payment.set_missing_ref_details(force=True); payment.save(); payment.submit()
    invoice.reload(); assert invoice.outstanding_amount == 60000
    assert service.readback(operation, source['sourceId'], company, SITE)['residualMinor'] == str(60000 * 10 ** decimals)
    assert service.create_draft(key, payload, company, 'a' * 64, SITE)['destinationId'] == payment.name
    cases.extend(['separate_payment_draft', 'native_finance_allocation', 'partial_residual', 'existing_payment_reuse'])
    mapped, payload, key = mapped_document('payment', 'unallocated-receipt', 1234, bank_account=bank)
    payload.pop('originalDocumentId')
    frappe.set_user(bot_email); created = service.create_draft(key, payload, company, 'a' * 64, SITE)
    unallocated = frappe.get_doc('Payment Entry', created['destinationId'])
    assert created['state'] == 'draft' and not unallocated.references
    frappe.set_user('Administrator'); invoice.reload(); assert invoice.outstanding_amount == 60000
    cases.append('genuine_unallocated_receipt_draft_without_implicit_allocation')
    mapped, payload, key = mapped_document('refund', 'cash-refund', 1234, bank_account=bank,
        original_doctype='Payment Entry', original_name=payment.name)
    payload.update(refundMode='cash', originalDocumentId='isolated:line:partial-payment')
    frappe.set_user(bot_email); created = service.create_draft(key, payload, company, 'a' * 64, SITE)
    cash_refund = frappe.get_doc('Payment Entry', created['destinationId'])
    assert created['state'] == 'draft' and cash_refund.payment_type == 'Pay' and not cash_refund.references
    frappe.set_user('Administrator'); cash_refund.submit(); invoice.reload(); assert invoice.outstanding_amount == 60000
    assert service.readback(key, payload['sourceId'], company, SITE)['state'] == 'posted'
    ledger = frappe.get_list('GL Entry', filters={'voucher_type': 'Payment Entry', 'voucher_no': cash_refund.name, 'is_cancelled': 0}, fields=['debit', 'credit'], limit_page_length=100)
    assert sum(row.debit for row in ledger) == sum(row.credit for row in ledger)
    mapped, too_much, other_key = mapped_document('refund', 'cash-over-refund', 39000, bank_account=bank,
        original_doctype='Payment Entry', original_name=payment.name)
    too_much.update(refundMode='cash', originalDocumentId='isolated:line:partial-payment')
    frappe.set_user(bot_email)
    assert service.create_draft(other_key, too_much, company, 'a' * 64, SITE)['review_code'] == 'SETTLEMENT_REQUIRED'
    frappe.set_user('Administrator')
    cases.extend(['separate_cash_refund_preserves_invoice', 'native_outbound_refund_readback', 'cash_over_refund_denial'])

    mapped, payload, key = mapped_document('refund', 'credit-note', 10000, original_doctype='Sales Invoice', original_name=invoice.name)
    frappe.set_user(bot_email); created = service.create_draft(key, payload, company, 'a' * 64, SITE)
    frappe.set_user('Administrator'); credit = frappe.get_doc('Sales Invoice', created['destinationId'])
    assert credit.is_return and credit.return_against == invoice.name
    credit.submit()
    cases.append('separate_native_credit_note_with_original_reference')

    liability = frappe.get_list('Account', filters={'company': company, 'is_group': 0, 'root_type': 'Liability', 'account_type': ['not in', ['Payable', 'Receivable']]}, pluck='name', limit_page_length=1)[0]
    deposit_map, payload, key = mapped_document('deposit_receipt', 'deposit', 30000, bank_account=bank, liability_account=liability)
    frappe.set_user(bot_email); created = service.create_draft(key, payload, company, 'a' * 64, SITE)
    frappe.set_user('Administrator'); deposit = frappe.get_doc('Journal Entry', created['destinationId']); deposit.submit()
    assert sum(row.credit_in_account_currency for row in deposit.accounts if row.account == liability) == 30000
    mapped, payload, key = mapped_document('deposit_release', 'deposit-release', 12000, bank_account=bank, liability_account=liability,
        original_doctype='Journal Entry', original_name=deposit.name)
    payload['originalDocumentId'] = deposit_map.source_id
    frappe.set_user(bot_email); created = service.create_draft(key, payload, company, 'a' * 64, SITE)
    frappe.set_user('Administrator'); release = frappe.get_doc('Journal Entry', created['destinationId']); release.submit()
    assert sum(row.debit_in_account_currency for row in release.accounts if row.account == liability) == 12000
    mapped, payload, key = mapped_document('deposit_release', 'deposit-over-release', 20000, bank_account=bank, liability_account=liability,
        original_doctype='Journal Entry', original_name=deposit.name)
    payload['originalDocumentId'] = deposit_map.source_id
    frappe.set_user(bot_email)
    assert service.create_draft(key, payload, company, 'a' * 64, SITE)['review_code'] == 'SETTLEMENT_REQUIRED'
    frappe.set_user('Administrator')
    cases.extend(['deposit_liability_receipt', 'separate_deposit_release', 'over_release_denial'])

    mapped, payload, key = mapped_document('invoice', 'review-guards', 5000)
    mapped.reviewed = 0; mapped.save()
    assert service.create_draft(key, payload, company, 'a' * 64, SITE)['review_code'] == 'MAPPING_REQUIRED'
    mapped.reviewed = 1; mapped.tax_policy = 'needs_review'; mapped.save()
    assert service.create_draft(key, payload, company, 'a' * 64, SITE)['review_code'] == 'MAPPING_REQUIRED'
    mapped.tax_policy = 'explicit_no_tax'; mapped.save()
    assert service.create_draft(key, {**payload, 'currency': 'USD'}, company, 'a' * 64, SITE)['review_code'] == 'MAPPING_REQUIRED'
    admission = frappe.get_doc('ERB Sync Company', company); admission.enabled = 0; admission.save()
    assert service.create_draft(key, payload, company, 'a' * 64, SITE)['review_code'] == 'TARGET_DISABLED'
    assert service.readback(operation, source['sourceId'], company, SITE)['state'] == 'posted'
    admission.enabled = 1; admission.save()
    mapped.legacy_doctype = 'Sales Invoice'; mapped.legacy_name = invoice.name; mapped.save()
    assert service.create_draft(key, payload, company, 'a' * 64, SITE)['review_code'] == 'LEGACY_REVIEW'
    for changed in [{'amountMinor': '-1'}, {'currencyDecimals': True}, {'sourceDate': '2026-02-30'}, {'currency': 'idr'},
            {'sourceLineIds': []}, {'sourceLineIds': ['same', 'same']}, {'kind': 'payment'}, {'kind': 'refund', 'recordedSettlementId': 'evidence'}]:
        try:
            service.create_draft(key, {**payload, **changed}, company, 'a' * 64, SITE)
        except (ValueError, TypeError, frappe.ValidationError):
            pass
        else:
            raise AssertionError('Invalid source payload was accepted')
    cases.extend(['missing_mapping_denial', 'tax_and_fx_review', 'paused_submission_preserves_readback', 'legacy_proof_required', 'invalid_source_denial'])
    legacy = frappe.copy_doc(invoice)
    legacy.docstatus = 0
    legacy.custom_erb_sync_operation = None; legacy.custom_erb_source_reference = None
    legacy.custom_zahir_source_id = 'ISOLATED-GDB-CANDIDATE'; legacy.custom_gdb_reference = 'PI329991'
    legacy.remarks = 'Isolated legacy duplicate candidate'
    for row in legacy.items:
        row.rate = 31415; row.qty = 1
    legacy.insert()
    before = frappe.db.count('Sales Invoice')
    for suffix, reference, amount in [('legacy-prefix', '329991-2', 27182), ('legacy-party-date', '394000', 31415)]:
        mapped, payload, key = mapped_document('invoice', suffix, amount)
        payload['reference'] = reference
        assert service.create_draft(key, payload, company, 'a' * 64, SITE)['review_code'] == 'LEGACY_REVIEW'
        assert frappe.db.count('Sales Invoice') == before
    cases.extend(['gdb_prefix_and_parent_suffix_candidate_blocks', 'gdb_party_date_amount_candidate_blocks'])
    evidence = {'passed': True, 'isolated': True, 'live_financial_writes': False,
        'site': SITE, 'database': frappe.conf.db_name, 'cases': cases,
        'operation_key': operation}
    print('ERB_SYNC_NATIVE_RECEIPT=' + json.dumps(evidence), flush=True)
    sys.settrace(None)
    coverage = {}
    for filename in ('booking_sync.py', 'booking_sync_install.py'):
        path = '/home/frappe/frappe-bench/apps/easyrent_multicompany/easyrent_multicompany/' + filename
        executable = {line for line in trace._find_executable_linenos(path) if isinstance(line, int) and line > 0}
        observed = set().union(*(lines for file, lines in observed_lines.items() if file.endswith('/' + filename)))
        coverage[filename] = {'lines': len(executable), 'covered': len(executable & observed),
            'percent': round(100 * len(executable & observed) / len(executable), 2), 'missing': sorted(executable - observed)}
    print('ERB_SYNC_NATIVE_COVERAGE=' + json.dumps(coverage), flush=True)
finally:
    frappe.db.rollback()
    frappe.destroy()
