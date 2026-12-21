"""Native intercompany QA: explicit mapper action, not an automatic-submit adapter.
Run in the owned backend with IC_PHASE=draft or post. Preserves original books.
"""
import hashlib
import json
import os
from pathlib import Path
import frappe

frappe.init(site='erpnext-trial.easyrentbali.com', sites_path='/home/frappe/frappe-bench/sites')
frappe.connect()
frappe.set_user('Administrator')
ROOT = Path('/home/frappe/frappe-bench/sites/.accounting-inputs')
KEY = 'QA:IC-VEHICLE-20261216-B-A-001'
A, B = 'QA Accounting A', 'QA Accounting B'
AMOUNT = 1000000
receipt_path = ROOT / 'intercompany-vehicle.json'
receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {'operation': KEY, 'phases': {}}


def source_digest():
    company = frappe.db.get_value('Company', {'name': ['like', 'Zahir Trial%']})
    assert company and company not in [A, B]
    rows = frappe.get_all('GL Entry', filters={'company': company}, fields=['name', 'modified', 'account', 'debit', 'credit', 'voucher_type', 'voucher_no', 'is_cancelled'], order_by='name', limit_page_length=10000)
    assert len(rows) < 10000
    return {'rows': len(rows), 'sha256': hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()}


def get_source(doctype, identity):
    names = frappe.get_all(doctype, filters={'custom_zahir_source_id': identity}, pluck='name')
    assert len(names) <= 1, 'Duplicate operation identity'
    return frappe.get_doc(doctype, names[0]) if names else None


def account(company, kind):
    name = frappe.db.get_value('Account', {'company': company, 'account_type': kind, 'is_group': 0})
    assert name
    return name


def named_account(company, label, root):
    name = frappe.db.get_value('Account', {'company': company, 'account_name': label})
    if not name:
        parent = frappe.db.get_value('Account', {'company': company, 'root_type': root, 'is_group': 1, 'parent_account': ['is', 'not set']})
        name = frappe.get_doc({'doctype': 'Account', 'company': company, 'account_name': label,
            'parent_account': parent, 'root_type': root, 'report_type': 'Profit and Loss', 'is_group': 0}).insert().name
    return name


def gl(doctype, name):
    return frappe.get_all('GL Entry', filters={'voucher_type': doctype, 'voucher_no': name, 'is_cancelled': 0},
        fields=['company', 'account', 'party_type', 'party', 'debit', 'credit'], order_by='name')


def verify_posted(doc, debit_account, credit_account):
    rows = gl(doc.doctype, doc.name)
    assert doc.docstatus == 1 and doc.company in [A, B]
    assert len(rows) == 2 and all(r.company == doc.company for r in rows), rows
    assert sum(r.debit for r in rows if r.account == debit_account) == AMOUNT
    assert sum(r.credit for r in rows if r.account == credit_account) == AMOUNT
    assert sum(r.debit for r in rows) == sum(r.credit for r in rows) == AMOUNT
    return rows


try:
    before = source_digest()
    if 'source_before' in receipt:
        assert before == receipt['source_before'], 'Source ledger changed since fixture started'
    else: receipt['source_before'] = before
    assert all(frappe.db.get_value('Company', c, 'default_currency') == 'IDR' for c in [A, B])
    phase = os.environ.get('IC_PHASE', 'draft')
    if phase == 'draft':
        income = named_account(B, 'QA Intercompany Vehicle Rental Income', 'Income')
        expense = named_account(A, 'QA Intercompany Vehicle Rental Expense', 'Expense')
        customer, supplier = 'QA IC Vehicle User A', 'QA IC Vehicle Owner B'
        if not frappe.db.exists('Customer', customer):
            frappe.get_doc({'doctype': 'Customer', 'customer_name': customer, 'customer_type': 'Company', 'customer_group': 'Zahir Customers', 'territory': 'All Territories',
                'is_internal_customer': 1, 'represents_company': A, 'companies': [{'company': B}], 'allowed_companies': [{'company': B}]}).insert()
        if not frappe.db.exists('Supplier', supplier):
            frappe.get_doc({'doctype': 'Supplier', 'supplier_name': supplier, 'supplier_type': 'Company', 'supplier_group': 'Zahir Suppliers',
                'is_internal_supplier': 1, 'represents_company': B, 'companies': [{'company': A}], 'allowed_companies': [{'company': A}]}).insert()
        price = 'QA Intercompany Vehicle IDR'
        if not frappe.db.exists('Price List', price):
            frappe.get_doc({'doctype': 'Price List', 'price_list_name': price, 'currency': 'IDR', 'buying': 1, 'selling': 1, 'enabled': 1}).insert()
        item = 'QA-IC-VEHICLE-HIRE'
        if not frappe.db.exists('Item', item):
            frappe.get_doc({'doctype': 'Item', 'item_code': item, 'item_name': 'QA vehicle hire: B owner / A user', 'item_group': 'All Item Groups', 'stock_uom': 'Nos', 'is_stock_item': 0,
                'item_defaults': [{'company': B, 'income_account': income, 'selling_cost_center': frappe.get_cached_value('Company', B, 'cost_center')},
                                  {'company': A, 'expense_account': expense, 'buying_cost_center': frappe.get_cached_value('Company', A, 'cost_center')}]}).insert()
        invoice = get_source('Sales Invoice', KEY)
        if not invoice:
            invoice = frappe.get_doc({'doctype': 'Sales Invoice', 'company': B, 'customer': customer,
                'posting_date': '2026-12-16', 'set_posting_time': 1, 'due_date': '2026-12-16', 'currency': 'IDR', 'conversion_rate': 1,
                'selling_price_list': price, 'price_list_currency': 'IDR', 'plc_conversion_rate': 1, 'custom_zahir_source_id': KEY,
                'debit_to': account(B, 'Receivable'), 'remarks': KEY + ' | Synthetic vehicle owner B invoices user A. No real vehicle or tax.',
                'items': [{'item_code': item, 'qty': 1, 'rate': AMOUNT, 'income_account': income, 'cost_center': frappe.get_cached_value('Company', B, 'cost_center')}]}).insert()
        if invoice.docstatus == 0: invoice.submit()
        assert invoice.company == B and invoice.customer == customer and invoice.grand_total == AMOUNT
        bill = get_source('Purchase Invoice', KEY + ':BILL')
        if 'automatic_after_invoice_submit' not in receipt:
            existing = frappe.get_all('Purchase Invoice', filters={'company': A, 'inter_company_invoice_reference': invoice.name}, pluck='name')
            receipt['automatic_after_invoice_submit'] = bool(existing)
            receipt['automatic_counterparts'] = existing
        if not bill:
            from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_inter_company_purchase_invoice
            bill = make_inter_company_purchase_invoice(invoice.name)
            assert bill.company == A and bill.supplier == supplier
            bill.custom_zahir_source_id = KEY + ':BILL'
            bill.posting_date = '2026-12-16'; bill.set_posting_time = 1; bill.due_date = '2026-12-16'
            bill.bill_no = invoice.name; bill.bill_date = '2026-12-16'
            bill.insert()
        assert bill.docstatus == 0 and bill.grand_total == AMOUNT and bill.inter_company_invoice_reference == invoice.name
        assert not gl('Purchase Invoice', bill.name), 'Draft bill must not affect books'
        receipt['phases']['draft'] = {'passed': True, 'invoice': invoice.name, 'invoice_company': B, 'invoice_gl': verify_posted(invoice, invoice.debit_to, income),
            'bill': bill.name, 'bill_company': A, 'bill_state': 'Draft', 'bill_gl_rows': 0, 'bill_amount': bill.grand_total,
            'counterpart_creation': 'Explicit native Inter Company Invoice mapper action; fields copied without re-entry',
            'linked_source': bill.inter_company_invoice_reference}
    elif phase == 'post':
        frappe.set_user('internal@team.easyrentbali.com')
        assert 'System Manager' not in frappe.get_roles()
        invoice = get_source('Sales Invoice', KEY); bill = get_source('Purchase Invoice', KEY + ':BILL')
        assert invoice and bill and bill.company == A and invoice.company == B and bill.inter_company_invoice_reference == invoice.name
        if bill.docstatus == 0: bill.submit()
        bill.reload();invoice.reload()
        rows = verify_posted(bill, bill.items[0].expense_account, bill.credit_to)
        assert invoice.outstanding_amount == bill.outstanding_amount == AMOUNT
        from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_inter_company_purchase_invoice
        duplicate_rejected = False
        frappe.db.savepoint('duplicate_probe')
        try: make_inter_company_purchase_invoice(invoice.name)
        except frappe.ValidationError: duplicate_rejected = True
        finally: frappe.db.rollback(save_point='duplicate_probe')
        assert duplicate_rejected
        receipt['phases']['posted'] = {'passed': True, 'invoice': invoice.name, 'bill': bill.name, 'bill_state': 'Submitted', 'bill_gl': rows,
            'receivable': invoice.outstanding_amount, 'payable': bill.outstanding_amount, 'matched': True, 'native_duplicate_mapper_rejected': True, 'approved_by': frappe.session.user, 'system_manager': False}
    else: raise ValueError('Unknown phase')
    assert source_digest() == before
    receipt['source_unchanged'] = True
    frappe.db.commit()
    receipt_path.write_text(json.dumps(receipt, indent=2, default=str)+'\n'); receipt_path.chmod(0o600)
    print('INTERCOMPANY=' + json.dumps(receipt, default=str))
except Exception:
    frappe.db.rollback()
    raise
finally: frappe.destroy()
