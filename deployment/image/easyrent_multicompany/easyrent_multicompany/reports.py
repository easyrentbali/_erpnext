"""Run native financial reports once per authorized company, preserving semantics."""
from importlib import import_module
import frappe
from frappe.utils import getdate
from .api import state

REPORTS = {
    "General Ledger": "general_ledger",
    "Trial Balance": "trial_balance",
    "Balance Sheet": "balance_sheet",
    "Profit and Loss Statement": "profit_and_loss_statement",
    "Cash Flow": "cash_flow",
    "Accounts Receivable": "accounts_receivable",
    "Accounts Payable": "accounts_payable",
}


def execute(native_name, filters=None):
    if native_name not in REPORTS:
        frappe.throw("Unsupported accounting report")
    filters = frappe._dict(filters or {})
    scope = state()
    selected = frappe.parse_json(filters.get("companies")) if isinstance(filters.get("companies"), str) else filters.get("companies")
    selected = selected or scope["selected"]
    if not isinstance(selected, list) or not selected or not set(selected).issubset(set(scope["allowed"])):
        frappe.throw("Report company selection is not permitted", frappe.PermissionError)
    if not frappe.has_permission("Report", "read", doc=frappe.get_doc("Report", native_name)):
        frappe.throw("Native report permission required", frappe.PermissionError)
    start = getdate(filters.get("from_date") or "2026-07-01")
    end = getdate(filters.get("to_date") or "2026-07-31")
    if start > end:
        frappe.throw("From date must precede to date")
    columns, rows = None, []
    module = import_module(f"erpnext.accounts.report.{REPORTS[native_name]}.{REPORTS[native_name]}")
    from erpnext.accounts.utils import get_fiscal_year
    for company in selected:
        currency = frappe.get_cached_value("Company", company, "default_currency")
        native_filters = frappe._dict({**filters, "company": company, "from_date": start, "to_date": end,
            "period_start_date": start, "period_end_date": end, "filter_based_on": "Date Range",
            "periodicity": "Yearly", "report_date": end, "age_as_on": "Report Date",
            "fiscal_year": get_fiscal_year(end, company=company)[0],
            "range1": 30, "range2": 60, "range3": 90, "range4": 120,
            "accumulated_values": 0, "show_zero_values": 0, "include_default_book_entries": 1,
            "party_type": "Customer" if native_name == "Accounts Receivable" else "Supplier"})
        native_filters.pop("companies", None)
        result = module.execute(native_filters)
        native_columns, native_rows = result[:2]
        if any(not isinstance(column, dict) for column in native_columns):
            frappe.throw("Native report column contract changed; review adapter")
        # Different currencies and company subtotals are deliberately labelled,
        # rather than silently adding unlike currencies or duplicate subtotal rows.
        if columns is None:
            columns = [{"fieldname": "view_company", "label": "Company", "fieldtype": "Link", "options": "Company", "width": 240},
                       {"fieldname": "view_currency", "label": "Currency", "fieldtype": "Link", "options": "Currency", "width": 90}, *native_columns]
        elif [c.get("fieldname") for c in columns[2:]] != [c.get("fieldname") for c in native_columns]:
            frappe.throw("Companies have incompatible reporting columns; use separate reports")
        fields = [column.get("fieldname") for column in native_columns]
        for row in native_rows:
            values = dict(row) if isinstance(row, dict) else dict(zip(fields, row))
            rows.append({**values, "view_company": company, "view_currency": currency})
    return columns or [], rows, "Company subtotals retain native reporting semantics. Historical openings are uncertified for the imported trial."
