"""Native synthetic accounting regression cases, isolated from imported books."""
import csv
import io
import json
import os
from pathlib import Path
import frappe

ROOT = Path("/home/frappe/frappe-bench/sites/.accounting-inputs")
frappe.init(site="erpnext-trial.easyrentbali.com", sites_path="/home/frappe/frappe-bench/sites")
frappe.connect()
frappe.set_user("Administrator")
COMPANY = "QA Accounting A"
receipt_path = ROOT / "native-qa.json"
receipt = json.loads(receipt_path.read_text()) if receipt_path.exists() else {"company": COMPANY, "cases": {}}


def case(name, function):
    if receipt["cases"].get(name, {}).get("passed") and os.environ.get('ACCOUNTING_QA_RECHECK') != '1':
        return
    frappe.db.savepoint("qa_case")
    try:
        data = function()
        frappe.db.commit()
        receipt["cases"][name] = {"passed": True, **(data or {})}
    except Exception as error:
        frappe.db.rollback(save_point="qa_case")
        receipt["cases"][name] = {"passed": False, "error_type": type(error).__name__, "error": str(error)[:800]}
    receipt_path.write_text(json.dumps(receipt, indent=2, default=str) + "\n")
    receipt_path.chmod(0o600)


def account(company, root, kind=None):
    filters = {"company": company, "is_group": 0, "root_type": root}
    if kind: filters["account_type"] = kind
    name = frappe.db.get_value("Account", filters)
    if not name:
        raise ValueError("Synthetic company has no required native account: " + str(filters))
    return name


def root_account(company, root):
    return frappe.db.get_value("Account", {"company": company, "root_type": root, "is_group": 1, "parent_account": ["is", "not set"]})


def custom_account(label, root, kind=""):
    existing = frappe.db.get_value("Account", {"account_name": label, "company": COMPANY})
    if existing: return existing
    return frappe.get_doc({"doctype": "Account", "account_name": label, "company": COMPANY, "root_type": root,
        "report_type": "Profit and Loss" if root in ["Income", "Expense"] else "Balance Sheet",
        "parent_account": root_account(COMPANY, root), "account_type": kind, "is_group": 0}).insert().name


def doc_for(doctype, identity):
    name = frappe.db.get_value(doctype, {"custom_zahir_source_id": identity})
    return frappe.get_doc(doctype, name) if name else None


def ensure_invoice(company, amount, suffix, purchase=False):
    doctype = "Purchase Invoice" if purchase else "Sales Invoice"
    identity = "QA:" + suffix
    document = doc_for(doctype, identity)
    if not document:
        values = {"doctype": doctype, "company": company, "posting_date": "2026-07-05", "set_posting_time": 1,
            "due_date": "2026-07-05", "currency": "IDR", "conversion_rate": 1,
            "supplier" if purchase else "customer": "Synthetic QA Supplier" if purchase else "Synthetic QA Customer",
            "buying_price_list" if purchase else "selling_price_list": "Zahir Buying" if purchase else "Zahir Selling",
            "price_list_currency": "IDR", "plc_conversion_rate": 1, "custom_zahir_source_id": identity,
            "credit_to" if purchase else "debit_to": account(company, "Liability" if purchase else "Asset", "Payable" if purchase else "Receivable"),
            "items": [{"item_name": "Synthetic QA Service", "description": "Synthetic QA Service", "qty": 1, "rate": amount,
                "uom": "Nos", "stock_uom": "Nos", "conversion_factor": 1,
                "cost_center": frappe.get_cached_value("Company", company, "cost_center"),
                "expense_account" if purchase else "income_account": account(company, "Expense" if purchase else "Income")}]}
        if purchase: values.update({"bill_no": "QA-BILL-001", "bill_date": "2026-07-05"})
        document = frappe.get_doc(values).insert()
    if document.docstatus == 0: document.submit()
    assert document.docstatus == 1 and document.grand_total == amount
    return document


def masters_case():
    custom_account("QA Bank", "Asset", "Bank")
    if not frappe.db.exists("Customer", "Synthetic QA Customer"):
        frappe.get_doc({"doctype": "Customer", "customer_name": "Synthetic QA Customer", "customer_type": "Individual",
            "customer_group": "Zahir Customers", "territory": "All Territories"}).insert()
    if not frappe.db.exists("Supplier", "Synthetic QA Supplier"):
        frappe.get_doc({"doctype": "Supplier", "supplier_name": "Synthetic QA Supplier", "supplier_group": "Zahir Suppliers", "supplier_type": "Individual"}).insert()
    for label, amount in [("A", 1000), ("B", 2000), ("C", 3000)]:
        ensure_invoice("QA Accounting " + label, amount, "SALES-" + label)
    ensure_invoice(COMPANY, 500, "BILL-A", purchase=True)
    return {"synthetic_sales_companies": ["A", "B", "C"], "native_purchase_bill": True}


def payment_case():
    custom_account("QA Bank", "Asset", "Bank")
    invoice = ensure_invoice(COMPANY, 1000, "PARTIAL-INVOICE-A")
    payment = doc_for("Payment Entry", "QA:PARTIAL-A")
    if not payment:
        payment = frappe.get_doc({"doctype": "Payment Entry", "payment_type": "Receive", "company": COMPANY,
            "posting_date": "2026-07-06", "party_type": "Customer", "party": "Synthetic QA Customer",
            "paid_from": invoice.debit_to, "paid_to": account(COMPANY, "Asset", "Bank"),
            "paid_amount": 400, "received_amount": 400, "source_exchange_rate": 1, "target_exchange_rate": 1,
            "reference_no": "QA-PARTIAL-001", "reference_date": "2026-07-06", "custom_zahir_source_id": "QA:PARTIAL-A",
            "references": [{"reference_doctype": "Sales Invoice", "reference_name": invoice.name, "allocated_amount": 400}]}).insert()
    if payment.docstatus == 0: payment.submit()
    invoice.reload()
    assert invoice.outstanding_amount == 600
    return {"payment": payment.name, "invoice_outstanding": invoice.outstanding_amount}


def refund_case():
    from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_sales_return
    invoice = doc_for("Sales Invoice", "QA:SALES-A")
    credit = doc_for("Sales Invoice", "QA:REFUND-A")
    if not credit:
        credit = make_sales_return(invoice.name)
        credit.custom_zahir_source_id = "QA:REFUND-A"
        credit.posting_date = "2026-07-07"
        credit.due_date = "2026-07-07"
        credit.insert()
    if credit.docstatus == 0: credit.submit()
    assert credit.is_return and credit.grand_total == -1000
    return {"credit_note": credit.name, "amount": credit.grand_total}


def bank_case():
    custom_account("QA Bank", "Asset", "Bank")
    if not frappe.db.exists("Bank", "Synthetic QA Bank"):
        frappe.get_doc({"doctype": "Bank", "bank_name": "Synthetic QA Bank"}).insert()
    bank_account = frappe.db.get_value("Bank Account", {"account_name": "Synthetic QA Account", "company": COMPANY})
    if not bank_account:
        bank_account = frappe.get_doc({"doctype": "Bank Account", "account_name": "Synthetic QA Account", "bank": "Synthetic QA Bank",
            "company": COMPANY, "is_company_account": 1, "account": account(COMPANY, "Asset", "Bank"), "bank_account_no": "QA0001"}).insert().name
    transaction = frappe.db.get_value("Bank Transaction", {"transaction_id": "QA-BANK-001", "bank_account": bank_account})
    if not transaction:
        from frappe.utils.file_manager import save_file
        from erpnext.accounts.doctype.bank_statement_import.bank_statement_import import start_import
        template = io.StringIO()
        writer = csv.writer(template)
        writer.writerow(["Date", "Deposit", "Withdrawal", "Description", "Reference Number", "Transaction ID", "Bank Account", "Currency"])
        writer.writerow(["2026-07-06", 400, 0, "Synthetic QA receipt", "QA-PARTIAL-001", "QA-BANK-001", bank_account, "IDR"])
        document = frappe.get_doc({"doctype": "Bank Statement Import", "company": COMPANY, "bank": "Synthetic QA Bank", "bank_account": bank_account,
            "reference_doctype": "Bank Transaction", "import_type": "Insert New Records", "submit_after_import": 1, "mute_emails": 1}).insert()
        file = save_file("qa-bank-statement.csv", template.getvalue(), "Bank Statement Import", document.name, is_private=1)
        document.import_file = file.file_url
        document.save()
        start_import(document.name, bank_account, file.file_url, None, document.bank, document.template_options)
        document.reload()
        if document.status != "Success":
            raise ValueError("Native statement import status=" + document.status)
        transaction = frappe.db.get_value("Bank Transaction", {"transaction_id": "QA-BANK-001", "bank_account": bank_account})
    if not transaction: raise ValueError("Imported bank transaction missing")
    from erpnext.accounts.doctype.bank_reconciliation_tool.bank_reconciliation_tool import reconcile_vouchers
    payment = doc_for("Payment Entry", "QA:PARTIAL-A")
    bank = frappe.get_doc("Bank Transaction", transaction)
    if bank.docstatus == 0: bank.submit()
    if bank.unallocated_amount:
        reconcile_vouchers(bank.name, json.dumps([{"payment_doctype": "Payment Entry", "payment_name": payment.name, "amount": 400}]))
    bank.reload()
    assert bank.unallocated_amount == 0 and bank.allocated_amount == 400
    return {"bank_transaction": bank.name, "imported_and_reconciled": True}


def budget_case():
    existing = frappe.db.get_value("Budget", {"company": COMPANY, "from_fiscal_year": "2026"})
    if existing:
        document = frappe.get_doc("Budget", existing)
    else:
        document = frappe.get_doc({"doctype": "Budget", "company": COMPANY, "from_fiscal_year": "2026", "to_fiscal_year": "2026", "budget_against": "Cost Center",
            "cost_center": frappe.get_cached_value("Company", COMPANY, "cost_center"),
            "account": account(COMPANY, "Expense"), "budget_amount": 1000, "distribution_frequency": "Monthly"}).insert()
    if document.docstatus == 0: document.submit()
    assert document.docstatus == 1
    return {"budget": document.name, "amount": document.budget_amount, "distribution_rows": len(document.budget_distribution)}


def recurring_case():
    from frappe.utils import add_months, today
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    make_property_setter("Sales Invoice", None, "allow_auto_repeat", "1", "Check", for_doctype=True)
    reference = doc_for("Sales Invoice", "QA:SALES-C")
    repeat = frappe.db.get_value("Auto Repeat", {"reference_document": reference.name, "reference_doctype": "Sales Invoice"})
    if not repeat:
        repeat = frappe.get_doc({"doctype": "Auto Repeat", "reference_doctype": "Sales Invoice", "reference_document": reference.name,
            "start_date": today(), "end_date": add_months(today(), 2), "frequency": "Monthly", "submit_on_creation": 0, "notify_by_email": 0,
            "disabled": 1}).insert().name
    document = frappe.get_doc("Auto Repeat", repeat)
    assert document.frequency == "Monthly" and document.disabled
    return {"auto_repeat": repeat, "future_execution_disabled": True}


def asset_case():
    category = "Synthetic QA Equipment"
    fixed = custom_account("QA Fixed Assets", "Asset", "Fixed Asset")
    accumulated = custom_account("QA Accumulated Depreciation", "Asset", "Accumulated Depreciation")
    expense = custom_account("QA Depreciation Expense", "Expense", "Depreciation")
    if not frappe.db.exists("Asset Category", category):
        frappe.get_doc({"doctype": "Asset Category", "asset_category_name": category,
            "accounts": [{"company_name": COMPANY, "fixed_asset_account": fixed, "accumulated_depreciation_account": accumulated,
                "depreciation_expense_account": expense}],
            "finance_books": [{"depreciation_method": "Straight Line", "total_number_of_depreciations": 12, "frequency_of_depreciation": 1}]}).insert()
    if not frappe.db.exists("Item", "QA-ASSET-001"):
        frappe.get_doc({"doctype": "Item", "item_code": "QA-ASSET-001", "item_name": "Synthetic QA Equipment", "item_group": "All Item Groups",
            "stock_uom": "Nos", "is_stock_item": 0, "is_fixed_asset": 1, "asset_category": category}).insert()
    if not frappe.db.exists("Location", "Synthetic QA Office"):
        frappe.get_doc({"doctype": "Location", "location_name": "Synthetic QA Office", "is_group": 0}).insert()
    existing = frappe.db.get_value("Asset", {"asset_name": "Synthetic QA Equipment", "company": COMPANY})
    if existing:
        asset = frappe.get_doc("Asset", existing)
    else:
        asset = frappe.get_doc({"doctype": "Asset", "asset_name": "Synthetic QA Equipment", "item_code": "QA-ASSET-001", "company": COMPANY,
            "asset_category": category, "asset_owner": "Company", "is_existing_asset": 1, "net_purchase_amount": 1200, "asset_quantity": 1,
            "location": "Synthetic QA Office",
            "purchase_date": "2026-07-01", "available_for_use_date": "2026-07-01", "calculate_depreciation": 1,
            "opening_accumulated_depreciation": 0, "opening_number_of_booked_depreciations": 0,
            "finance_books": [{"depreciation_method": "Straight Line", "total_number_of_depreciations": 12, "frequency_of_depreciation": 1,
                "depreciation_start_date": "2026-07-31", "expected_value_after_useful_life": 0}]}).insert()
    if asset.docstatus == 0: asset.submit()
    schedule = frappe.db.get_value("Asset Depreciation Schedule", {"asset": asset.name, "docstatus": 1})
    if not schedule: raise ValueError("Native depreciation schedule missing")
    from erpnext.assets.doctype.asset.depreciation import make_depreciation_entry
    document = frappe.get_doc("Asset Depreciation Schedule", schedule)
    if not document.depreciation_schedule[0].journal_entry:
        make_depreciation_entry(schedule, date="2026-07-31", sch_start_idx=0, sch_end_idx=0)
    document.reload()
    assert document.depreciation_schedule[0].journal_entry
    return {"asset": asset.name, "schedule": schedule, "schedule_rows": len(document.depreciation_schedule), "first_depreciation_posted": True}


def closing_case():
    custom_account("QA Bank", "Asset", "Bank")
    abbreviation = frappe.get_cached_value('Company', COMPANY, 'abbr')
    name = frappe.db.get_value("Accounting Period", {
        "period_name": ["in", ["QA Closed June", "QA Closed June - " + abbreviation]], "company": COMPANY})
    if not name:
        name = frappe.get_doc({"doctype": "Accounting Period", "period_name": "QA Closed June", "company": COMPANY,
            "start_date": "2026-06-01", "end_date": "2026-06-30", "closed_documents": [{"document_type": "Journal Entry", "closed": 1}]}).insert().name
    rejected = False
    frappe.db.savepoint("closed_period_probe")
    try:
        document = frappe.get_doc({"doctype": "Journal Entry", "company": COMPANY, "posting_date": "2026-06-15", "voucher_type": "Journal Entry",
            "accounts": [{"account": account(COMPANY, "Asset", "Bank"), "debit_in_account_currency": 1},
                         {"account": account(COMPANY, "Income"), "credit_in_account_currency": 1, "cost_center": frappe.get_cached_value("Company", COMPANY, "cost_center")}]}).insert()
        document.submit()
    except Exception as error:
        if "closed" not in str(error).lower() and "accounting period" not in str(error).lower(): raise
        rejected = True
    finally:
        frappe.db.rollback(save_point="closed_period_probe")
    assert rejected
    return {"accounting_period": name, "prior_period_posting_rejected": True}


try:
    for name, function in [("QA-INVOICE-BILL-COMPANIES", masters_case), ("QA-PARTIAL-PAYMENT", payment_case),
            ("QA-BANK-IMPORT-RECONCILIATION", bank_case), ("QA-REFUND", refund_case), ("QA-BUDGET", budget_case),
            ("QA-RECURRING-DRAFT", recurring_case), ("QA-ASSET-DEPRECIATION", asset_case), ("QA-CLOSING", closing_case)]:
        case(name, function)
    print("NATIVE_QA=" + json.dumps(receipt))
    if not all(row['passed'] for row in receipt['cases'].values()):
        raise AssertionError('Native QA has failed cases; inspect private receipt')
finally:
    frappe.db.rollback()
    frappe.destroy()
