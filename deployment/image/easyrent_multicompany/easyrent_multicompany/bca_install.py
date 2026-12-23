"""Native additive BCA review metadata. Never executed on ordinary requests."""
import frappe
from pathlib import Path


def install_form_script():
    """Custom DocTypes skip doctype_js hooks in Frappe 16."""
    name = 'Easy Rent BCA Review - maintained Finance controls'
    source = (Path(__file__).parent / 'public/js/bca_review.js').read_text()
    values = {'dt': 'ERB BCA Review', 'view': 'Form', 'enabled': 1, 'script': source}
    if frappe.db.exists('Client Script', name):
        doc = frappe.get_doc('Client Script', name)
        if doc.dt != values['dt'] or doc.view != 'Form':
            frappe.throw('Maintained BCA client script identity differs')
        if any(doc.get(key) != value for key, value in values.items()):
            doc.update(values); doc.save()
    else:
        frappe.get_doc({'doctype': 'Client Script', 'name': name, **values}).insert()
    frappe.clear_cache(doctype='ERB BCA Review')


def setup():
    if frappe.local.site != 'full-gdb-20261218' and not frappe.local.site.startswith('bca-qa-'):
        return
    child = 'ERB BCA Review Row'
    if not frappe.db.exists('DocType', child):
        fields = [
            {'fieldname': 'selected', 'label': 'Import this row', 'fieldtype': 'Check', 'in_list_view': 1},
            {'fieldname': 'ocr_confirmed', 'label': 'OCR checked against original', 'fieldtype': 'Check', 'in_list_view': 1},
            {'fieldname': 'source_row_id', 'label': 'Immutable source row ID', 'fieldtype': 'Data', 'reqd': 1, 'read_only': 1},
            {'fieldname': 'statement_date', 'label': 'Date', 'fieldtype': 'Date', 'read_only': 1, 'in_list_view': 1},
            {'fieldname': 'description', 'label': 'Description', 'fieldtype': 'Small Text', 'read_only': 1, 'in_list_view': 1},
            {'fieldname': 'direction', 'label': 'DB/CR', 'fieldtype': 'Data', 'read_only': 1, 'in_list_view': 1},
            *[{'fieldname': key, 'label': label, 'fieldtype': 'Currency', 'options': 'IDR', 'read_only': 1, 'in_list_view': 1} for key, label in [('amount', 'Amount'), ('balance', 'Balance')]],
            {'fieldname': 'page', 'label': 'Source page', 'fieldtype': 'Int', 'read_only': 1},
            {'fieldname': 'source_rows', 'label': 'Source lines', 'fieldtype': 'Data', 'read_only': 1},
            {'fieldname': 'ocr', 'label': 'OCR source', 'fieldtype': 'Check', 'read_only': 1},
            {'fieldname': 'ocr_confidence', 'label': 'OCR confidence', 'fieldtype': 'Float', 'read_only': 1},
            {'fieldname': 'errors', 'label': 'Validation issues', 'fieldtype': 'Small Text', 'read_only': 1},
            {'fieldname': 'bank_transaction', 'label': 'Imported native transaction', 'fieldtype': 'Link', 'options': 'Bank Transaction', 'read_only': 1},
        ]
        frappe.get_doc({'doctype': 'DocType', 'name': child, 'module': 'Easy Rent Finance', 'custom': 1, 'istable': 1, 'editable_grid': 1, 'fields': fields}).insert()
    name = 'ERB BCA Review'
    if not frappe.db.exists('DocType', name):
        fields = [
            {'fieldname': 'company', 'label': 'Company', 'fieldtype': 'Link', 'options': 'Company', 'reqd': 1, 'in_list_view': 1},
            {'fieldname': 'bank_account', 'label': 'Company bank account', 'fieldtype': 'Link', 'options': 'Bank Account', 'reqd': 1},
            {'fieldname': 'source_file', 'label': 'Private statement source', 'fieldtype': 'Attach', 'reqd': 1},
            {'fieldname': 'format', 'label': 'File format', 'fieldtype': 'Select', 'options': 'csv\nxlsx\npdf', 'reqd': 1},
            {'fieldname': 'number_format', 'label': 'Number format', 'fieldtype': 'Select', 'options': 'id-ID\nen-US', 'reqd': 1},
            {'fieldname': 'account_number', 'label': 'Statement account number', 'fieldtype': 'Data', 'reqd': 1},
            {'fieldname': 'account_verified', 'label': 'Account checked against private source', 'fieldtype': 'Check'},
            {'fieldname': 'unmarked_credit', 'label': 'Reviewed source format uses unmarked credits', 'fieldtype': 'Check'},
            *[{'fieldname': key, 'label': label, 'fieldtype': 'Date', 'reqd': 1, 'in_list_view': 1} for key, label in [('period_start', 'Period start'), ('period_end', 'Period end')]],
            *[{'fieldname': key, 'label': label, 'fieldtype': 'Data', 'reqd': 1} for key, label in [('opening_balance', 'Opening balance — selected number format'), ('closing_balance', 'Closing balance — selected number format')]],
            {'fieldname': 'is_sample', 'label': 'Reconstructed sample', 'fieldtype': 'Check', 'default': '1'},
            {'fieldname': 'genuine_evidence_reference', 'label': 'Genuine private statement evidence reference', 'fieldtype': 'Data'},
            {'fieldname': 'acknowledge_overlap', 'label': 'Finance reviewed the listed overlapping periods', 'fieldtype': 'Check'},
            {'fieldname': 'corrections_json', 'label': 'Verified cell corrections by immutable row ID', 'fieldtype': 'Code', 'options': 'JSON', 'default': '{}'},
            {'fieldname': 'summary_corrections_json', 'label': 'Verified printed-summary corrections', 'fieldtype': 'Code', 'options': 'JSON', 'default': '{}'},
            {'fieldname': 'rows', 'label': 'Source row review and selection', 'fieldtype': 'Table', 'options': child},
            {'fieldname': 'status', 'label': 'Import stage', 'fieldtype': 'Select', 'options': 'Upload\nNeeds review\nReady\nQueued\nImported', 'default': 'Upload', 'read_only': 1, 'in_list_view': 1},
            {'fieldname': 'issues', 'label': 'Validation issues', 'fieldtype': 'Small Text', 'read_only': 1},
            {'fieldname': 'overlaps', 'label': 'Overlapping private statement reviews', 'fieldtype': 'Small Text', 'read_only': 1},
            {'fieldname': 'source_sha256', 'label': 'Original file SHA256', 'fieldtype': 'Data', 'read_only': 1},
            {'fieldname': 'source_scope', 'label': 'Immutable company/account/source scope', 'fieldtype': 'Data', 'read_only': 1, 'unique': 1},
            {'fieldname': 'review_revision', 'label': 'Accepted parse revision', 'fieldtype': 'Data', 'read_only': 1},
            {'fieldname': 'parsed_json', 'label': 'Original cells and normalization evidence', 'fieldtype': 'Code', 'options': 'JSON', 'read_only': 1},
            {'fieldname': 'accepted_selection_json', 'label': 'Accepted row selection', 'fieldtype': 'Code', 'options': 'JSON', 'read_only': 1},
            {'fieldname': 'accepted_actor', 'label': 'Finance import user', 'fieldtype': 'Link', 'options': 'User', 'read_only': 1},
            {'fieldname': 'native_import', 'label': 'Native Bank Statement Import', 'fieldtype': 'Link', 'options': 'Bank Statement Import', 'read_only': 1},
        ]
        frappe.get_doc({'doctype': 'DocType', 'name': name, 'module': 'Easy Rent Finance', 'custom': 1, 'autoname': 'hash',
            'track_changes': 1, 'fields': fields, 'permissions': [{'role': 'Accounts User', 'read': 1, 'write': 1, 'create': 1},
                {'role': 'Accounts Manager', 'read': 1, 'write': 1, 'create': 1}]}).insert()
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    create_custom_fields({'Bank Transaction': [{'fieldname': 'custom_erb_bca_source_key', 'label': 'ERP BCA immutable source row',
        'fieldtype': 'Data', 'read_only': 1, 'unique': 1, 'no_copy': 1}]}, update=True)
    install_form_script()
