"""Bounded additive setup, called only by the native migration lifecycle."""
import frappe


def setup():
    if frappe.local.site != 'full-gdb-20261218' or frappe.conf.db_name != 'accounting_full_gdb_20261218':
        return
    if not frappe.db.exists('Role', 'ERB Sync Bot'):
        frappe.get_doc({'doctype': 'Role', 'role_name': 'ERB Sync Bot', 'desk_access': 0}).insert()
    if not frappe.db.exists('Custom DocPerm', {'parent': 'Price List', 'role': 'ERB Sync Bot', 'permlevel': 0}):
        from frappe.permissions import add_permission
        add_permission('Price List', 'ERB Sync Bot', ptype='read')
    def link(name, label, target, required=0):
        return {'fieldname': name, 'label': label, 'fieldtype': 'Link', 'options': target, 'reqd': required}
    def data(name, label, required=0, **extra):
        return {'fieldname': name, 'label': label, 'fieldtype': 'Data', 'reqd': required, **extra}
    definitions = [
        {'name': 'ERB Sync Company', 'autoname': 'field:company', 'fields': [link('company', 'Company', 'Company', 1),
            {'fieldname': 'enabled', 'label': 'Accept new ERP draft syncs', 'fieldtype': 'Check', 'default': '0'}]},
        {'name': 'ERB Sync Mapping', 'autoname': 'hash', 'title_field': 'source_id', 'fields': [
            link('company', 'Company', 'Company', 1), data('source_id', 'Immutable ERP source ID', 1),
            {'fieldname': 'kind', 'label': 'Document kind', 'fieldtype': 'Select', 'options': 'invoice\npayment\ndeposit_receipt\ndeposit_release\nrefund', 'reqd': 1},
            {'fieldname': 'reviewed', 'label': 'Finance reviewed', 'fieldtype': 'Check', 'default': '0'},
            data('evidence_reference', 'Private source and duplicate-review reference'),
            link('customer', 'Customer', 'Customer'), link('currency', 'Currency', 'Currency'),
            link('income_account', 'Income account', 'Account'), link('receivable_account', 'Receivable account', 'Account'),
            link('bank_account', 'Bank account', 'Account'), link('liability_account', 'Refundable-deposit liability', 'Account'),
            link('cost_center', 'Cost center', 'Cost Center'), link('uom', 'UOM', 'UOM'), link('price_list', 'Selling price list', 'Price List'),
            {'fieldname': 'tax_policy', 'label': 'Explicit tax review', 'fieldtype': 'Select', 'options': 'needs_review\nexplicit_no_tax', 'default': 'needs_review', 'reqd': 1},
            {'fieldname': 'original_doctype', 'label': 'Original document type', 'fieldtype': 'Select', 'options': '\nSales Invoice\nPayment Entry\nJournal Entry'},
            {'fieldname': 'original_name', 'label': 'Original invoice/payment/deposit', 'fieldtype': 'Dynamic Link', 'options': 'original_doctype'},
            {'fieldname': 'legacy_doctype', 'label': 'Existing GDB document type', 'fieldtype': 'Select', 'options': '\nSales Invoice\nPayment Entry\nJournal Entry'},
            {'fieldname': 'legacy_name', 'label': 'Existing GDB document', 'fieldtype': 'Dynamic Link', 'options': 'legacy_doctype'},
            data('legacy_operation_id', 'Immutable GDB operation ID'), data('legacy_source_sha256', 'GDB source SHA256')]},
        {'name': 'ERB Booking Sync', 'autoname': 'field:operation_key', 'title_field': 'source_id', 'fields': [
            data('operation_key', 'Immutable operation key', 1, unique=1), data('source_scope', 'Immutable document scope', 1, unique=1),
            link('company', 'Company', 'Company', 1), data('source_id', 'Immutable ERP source ID', 1),
            {'fieldname': 'kind', 'label': 'Kind', 'fieldtype': 'Select', 'options': 'invoice\npayment\ndeposit_receipt\ndeposit_release\nrefund', 'reqd': 1},
            data('source_revision', 'Accepted source revision', 1), data('source_fingerprint', 'Accepted document fingerprint', 1),
            {'fieldname': 'source_payload', 'label': 'Accepted source document', 'fieldtype': 'Code', 'options': 'JSON', 'reqd': 1},
            link('mapping', 'Finance-reviewed mapping', 'ERB Sync Mapping', 1),
            {'fieldname': 'native_doctype', 'label': 'Native type', 'fieldtype': 'Select', 'options': 'Sales Invoice\nPayment Entry\nJournal Entry', 'reqd': 1},
            {'fieldname': 'native_name', 'label': 'Native document', 'fieldtype': 'Dynamic Link', 'options': 'native_doctype', 'reqd': 1},
            data('original_name', 'Original native document reference')]},
    ]
    for definition in definitions:
        name = definition['name']
        if frappe.db.exists('DocType', name):
            continue
        if name == 'ERB Booking Sync':
            permissions = [{'role': 'ERB Sync Bot', 'read': 1, 'create': 1}, {'role': 'Accounts User', 'read': 1}, {'role': 'Accounts Manager', 'read': 1}]
            for field in definition['fields']:
                field['read_only'] = 1
        else:
            permissions = [{'role': 'Accounts User', 'read': 1}, {'role': 'Accounts Manager', 'read': 1, 'write': 1, 'create': 1}]
        frappe.get_doc({'doctype': 'DocType', 'module': 'Easy Rent Finance', 'custom': 1, 'track_changes': 1,
            'permissions': permissions, **definition}).insert()
    frappe.db.add_unique('ERB Sync Mapping', ['company', 'source_id', 'kind'], 'erb_sync_source_unique')
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    create_custom_fields({doctype: [data('custom_erb_sync_operation', 'ERP sync operation', unique=1, read_only=1, no_copy=1),
        data('custom_erb_source_reference', 'ERP source reference', read_only=1, no_copy=1)]
        for doctype in ('Sales Invoice', 'Payment Entry', 'Journal Entry')}, update=True)
