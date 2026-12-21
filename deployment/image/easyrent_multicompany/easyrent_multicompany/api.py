from __future__ import annotations
import hashlib
import json
from decimal import Decimal

import frappe
from .scope import validate_selection, append_company_filter

ACCOUNTING_DOCTYPES = frozenset({"Sales Invoice", "Purchase Invoice", "Payment Entry", "Journal Entry",
    "Bank Transaction", "Asset", "Budget", "Account", "Bank Account", "GL Entry"})


def allowed_companies():
    if frappe.session.user == "Guest":
        frappe.throw("Sign in to choose companies", frappe.PermissionError)
    rows = frappe.get_list("Company", fields=["name"], order_by="name", limit_page_length=501)
    if len(rows) > 500:
        frappe.throw("Company inventory exceeds this trial's reviewed limit")
    return [row.name for row in rows]


def key():
    sid = str(frappe.session.sid)
    return "easyrent-company-scope:" + frappe.session.user + ":" + hashlib.sha256(sid.encode()).hexdigest()


@frappe.whitelist()
def state():
    allowed = allowed_companies()
    if not allowed:
        return {"allowed": [], "selected": [], "posting": None, "revision": 0}
    cached = frappe.cache.get_value(key()) or {}
    selected = [company for company in cached.get("selected", []) if company in allowed]
    default = frappe.defaults.get_user_default("Company")
    posting = cached.get("posting")
    if posting not in allowed:
        posting = default if default in allowed else allowed[0]
    return {"allowed": allowed, "selected": selected or [posting], "posting": posting,
            "revision": cached.get("revision", 0)}


@frappe.whitelist(methods=["POST"])
def select(companies, posting_company):
    companies = frappe.parse_json(companies) if isinstance(companies, str) else companies
    try:
        checked = validate_selection(allowed_companies(), companies, posting_company)
    except PermissionError:
        frappe.throw("A selected company is not permitted", frappe.PermissionError)
    except ValueError as error:
        frappe.throw(str(error))
    current = state()
    frappe.cache.set_value(key(), {**checked, "revision": current["revision"] + 1}, expires_in_sec=43200)
    return state()


def boot_session(bootinfo):
    scope = state()
    bootinfo.easyrent_company_scope = scope
    bootinfo.user.defaults['Company'] = scope['posting']
    bootinfo.user.defaults['company'] = scope['posting']


def scoped_list(original):
    request = frappe.local.form_dict
    doctype = request.get("doctype")
    if doctype not in ACCOUNTING_DOCTYPES or not frappe.get_meta(doctype).has_field("company"):
        return original()
    selected = state()["selected"]
    if not selected:
        frappe.throw("No permitted viewing company", frappe.PermissionError)
    filters = frappe.parse_json(request.get("filters") or "[]")
    filters = append_company_filter(doctype, filters, selected)
    try:
        frappe.local.form_dict = frappe._dict({**request, "filters": json.dumps(filters)})
        return original()
    finally:
        frappe.local.form_dict = request


@frappe.whitelist()
def list_get(**kwargs):
    from frappe.desk.reportview import get
    return scoped_list(get)


@frappe.whitelist()
def list_count(**kwargs):
    from frappe.desk.reportview import get_count
    return scoped_list(get_count)


@frappe.whitelist()
def list_export(**kwargs):
    from frappe.desk.reportview import export_query
    return scoped_list(export_query)


@frappe.whitelist()
def dashboard(from_date="2026-07-01", to_date="2026-07-31"):
    from frappe.utils import getdate
    if getdate(from_date) > getdate(to_date):
        frappe.throw("From date must precede to date")
    scope = state()
    if not scope["selected"] or not frappe.has_permission("GL Entry", "read"):
        frappe.throw("Accounting read permission required", frappe.PermissionError)
    entries = frappe.get_list("GL Entry", filters={"company": ["in", scope["selected"]],
        "posting_date": ["between", [from_date, to_date]], "is_cancelled": 0},
        fields=["company", "account", "debit", "credit"], limit_page_length=50001)
    if len(entries) > 50000:
        frappe.throw("Date range exceeds the reviewed dashboard limit; narrow it")
    accounts = frappe.get_list("Account", filters={"company": ["in", scope["selected"]]},
        fields=["name", "root_type", "account_type"], limit_page_length=20001)
    if len(accounts) > 20000:
        frappe.throw("Account inventory exceeds reviewed limit")
    account_map = {row.name: row for row in accounts}
    result = []
    for company in scope["selected"]:
        values = {"company": company, "currency": frappe.get_cached_value("Company", company, "default_currency"),
                  "income": Decimal(0), "expense": Decimal(0), "bank_debit": Decimal(0), "bank_credit": Decimal(0)}
        for entry in entries:
            if entry.company != company:
                continue
            account = account_map.get(entry.account)
            if not account:
                continue
            debit, credit = Decimal(str(entry.debit)), Decimal(str(entry.credit))
            if account.root_type == "Income": values["income"] += credit - debit
            if account.root_type == "Expense": values["expense"] += debit - credit
            if account.account_type in ["Bank", "Cash"]:
                values["bank_debit"] += debit
                values["bank_credit"] += credit
        values["profit"] = values["income"] - values["expense"]
        for doctype, field in [("Sales Invoice", "sales_invoices"), ("Purchase Invoice", "purchase_bills"), ("Payment Entry", "payment_entries")]:
            values[field] = frappe.get_list(doctype, filters={"company": company, "docstatus": 1,
                "posting_date": ["between", [from_date, to_date]]}, fields=[{"COUNT": "name", "as": "total"}], limit_page_length=1)[0].total
        result.append(values)
    return {"rows": result, "from_date": from_date, "to_date": to_date, "scope": scope,
            "notice": "Period movements only. Historical openings are uncertified. Bank movements do not imply connected bank feeds. Budgets and assets without source data are tested in separate QA companies."}
