"""Opt-in, atomic intercompany draft creation using ERPNext's native mapper."""
from contextlib import contextmanager
from contextvars import ContextVar
import frappe

_internal = ContextVar('erb_intercompany_internal', default=False)
RULE = 'ERB Intercompany Rule'
SOURCE = 'custom_erb_ic_source'
COUNTERPART = 'custom_erb_ic_counterpart'
RULE_FIELD = 'custom_erb_ic_rule'


@contextmanager
def internal_update():
    token = _internal.set(True)
    try:
        yield
    finally:
        _internal.reset(token)


def validate_rule(doc, method=None):
    if doc.source_company == doc.target_company:
        frappe.throw('Intercompany source and target must be different companies.')
    for company in [doc.source_company, doc.target_company]:
        frappe.get_doc('Company', company).check_permission('read')
    if frappe.db.get_value('Company', doc.source_company, 'default_currency') != frappe.db.get_value('Company', doc.target_company, 'default_currency'):
        frappe.throw('Automatic intercompany pairs currently require the same base currency.')
    customer = frappe.get_doc('Customer', doc.customer)
    supplier = frappe.get_doc('Supplier', doc.supplier)
    if not customer.is_internal_customer or customer.represents_company != doc.target_company:
        frappe.throw('Customer must represent the target company.')
    if not supplier.is_internal_supplier or supplier.represents_company != doc.source_company:
        frappe.throw('Supplier must represent the source company.')
    if doc.source_company not in [r.company for r in customer.companies] or doc.target_company not in [r.company for r in supplier.companies]:
        frappe.throw('Internal parties must allow the configured source and target companies.')
    other = frappe.db.get_value(RULE, {'source_company': doc.source_company, 'customer': doc.customer, 'enabled': 1, 'name': ['!=', doc.name or '']})
    if doc.enabled and other:
        frappe.throw('An enabled rule already exists for this source company and customer.')
    if not doc.is_new() and any(doc.has_value_changed(f) for f in ['source_company', 'target_company', 'customer', 'supplier']):
        if frappe.db.exists('Purchase Invoice', {RULE_FIELD: doc.name}):
            frappe.throw('A used rule cannot be retargeted. Disable it and create another rule.')


def source_rule(doc):
    names = frappe.get_all(RULE, filters={'enabled': 1, 'source_company': doc.company, 'customer': doc.customer}, pluck='name', limit_page_length=2)
    if len(names) > 1:
        frappe.throw('Multiple intercompany rules match; ask an administrator to resolve the configuration.')
    return frappe.get_doc(RULE, names[0]) if names else None


def protect_links(doc, method=None):
    if _internal.get():
        return
    field = COUNTERPART if doc.doctype == 'Sales Invoice' else SOURCE
    if (doc.is_new() and doc.get(field)) or (not doc.is_new() and doc.has_value_changed(field)):
        frappe.throw('Automatic intercompany source links are managed by the application.')
    if doc.doctype == 'Purchase Invoice' and doc.get(SOURCE):
        if doc.has_value_changed(RULE_FIELD):
            frappe.throw('The intercompany rule cannot be changed on a generated bill.')


def supported_source(doc, rule):
    if doc.is_return or doc.grand_total <= 0 or doc.update_stock:
        frappe.throw('Automatic intercompany billing supports positive service invoices only; refunds and stock transfers need a separately reviewed workflow.')
    currency = frappe.db.get_value('Company', rule.target_company, 'default_currency')
    if doc.currency != currency or doc.currency != frappe.db.get_value('Company', doc.company, 'default_currency'):
        frappe.throw('Automatic intercompany invoices must use both companies’ shared base currency.')
    if doc.total_taxes_and_charges or any(row.tax_amount for row in doc.taxes):
        frappe.throw('Taxed intercompany invoices need reviewed tax mappings before automatic creation can be enabled.')


def create_counterpart(doc, method=None):
    if _internal.get():
        return
    rule = source_rule(doc)
    if not rule:
        return
    doc.check_permission('submit')
    frappe.get_doc('Company', rule.target_company).check_permission('read')
    supported_source(doc, rule)
    # Serialize all creation attempts for this exact native source document.
    frappe.db.sql('SELECT name FROM `tabSales Invoice` WHERE name=%s FOR UPDATE', (doc.name,))
    existing = frappe.get_all('Purchase Invoice', filters={'inter_company_invoice_reference': doc.name, 'docstatus': ['<', 2]}, pluck='name', limit_page_length=2)
    if existing:
        if len(existing) != 1 or frappe.db.get_value('Purchase Invoice', existing[0], SOURCE) != doc.name:
            frappe.throw('An existing counterpart needs review; automatic billing will not create another bill.')
        return existing[0]
    if doc.get(COUNTERPART):
        frappe.throw('This invoice already had an automatic counterpart. Use a new source invoice after cancellation.')
    from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_inter_company_purchase_invoice
    bill = make_inter_company_purchase_invoice(doc.name)
    if bill.company != rule.target_company or bill.supplier != rule.supplier:
        frappe.throw('Native intercompany mapping differs from the approved company pair.')
    bill.posting_date = doc.posting_date
    bill.set_posting_time = 1
    bill.bill_no = doc.name
    bill.bill_date = doc.posting_date
    bill.set(SOURCE, doc.name)
    bill.set(RULE_FIELD, rule.name)
    bill.check_permission('create')
    with internal_update():
        bill.insert()
        if bill.currency != doc.currency or bill.grand_total != doc.grand_total or bill.docstatus != 0:
            frappe.throw('Counterpart totals differ; the source invoice has not been posted.')
        doc.db_set(COUNTERPART, bill.name, update_modified=False)
    return bill.name


def validate_target(doc, method=None):
    if doc.is_return and doc.return_against and frappe.db.get_value('Purchase Invoice', doc.return_against, SOURCE):
        frappe.throw('Automatic intercompany refunds need a separately reviewed two-company workflow.')
    if not doc.get(SOURCE):
        # Prevent manually creating an extra native counterpart for an automatic source.
        source = doc.inter_company_invoice_reference
        if source and frappe.db.get_value('Sales Invoice', source, COUNTERPART):
            frappe.throw('This source already has an automatic counterpart; open the linked bill.')
        return
    source = frappe.get_doc('Sales Invoice', doc.get(SOURCE))
    rule = frappe.get_doc(RULE, doc.get(RULE_FIELD))
    if source.docstatus != 1 or source.get(COUNTERPART) != doc.name:
        frappe.throw('The intercompany source must be posted and linked to this exact bill.')
    if doc.company != rule.target_company or source.company != rule.source_company or doc.supplier != rule.supplier or source.customer != rule.customer:
        frappe.throw('Intercompany company or party identity differs from the approved pair.')
    signature = lambda invoice: [(row.item_code, row.qty, row.rate, row.amount) for row in invoice.items]
    if doc.currency != source.currency or doc.grand_total != source.grand_total or signature(doc) != signature(source) or doc.total_taxes_and_charges:
        frappe.throw('Counterpart lines and total must match the source invoice before Finance posts it.')


def before_source_cancel(doc, method=None):
    name = frappe.db.get_value('Sales Invoice', doc.name, COUNTERPART)
    if name and frappe.db.get_value('Purchase Invoice', name, 'docstatus') in [0, 1]:
        frappe.throw('Resolve the A-company counterpart first: delete its draft or cancel its posted bill before cancelling this source invoice.')


def unlink_draft(doc, method=None):
    if doc.get(SOURCE) and doc.docstatus == 0:
        # Native delete authorization is checked by Frappe before this hook.
        if frappe.db.get_value('Sales Invoice', doc.get(SOURCE), COUNTERPART) == doc.name:
            with internal_update():
                frappe.db.set_value('Sales Invoice', doc.get(SOURCE), COUNTERPART, None, update_modified=False)
