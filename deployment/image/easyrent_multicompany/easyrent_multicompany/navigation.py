"""Native accounting entry points; preferences never grant document access."""
import frappe

ACCOUNTING_ROLES = {"Accounts User", "Accounts Manager", "Auditor"}


def has_accounting_access():
    return frappe.session.user == "Administrator" or bool(
        ACCOUNTING_ROLES.intersection(frappe.get_roles())
    )


def setup_defaults():
    """Fill empty finance homes without overriding an explicit user preference."""
    for user in frappe.get_all("User", filters={"enabled": 1, "user_type": "System User"},
                               fields=["name", "default_workspace", "default_app"]):
        if user.name == "Administrator" or ACCOUNTING_ROLES.intersection(frappe.get_roles(user.name)):
            values = {}
            if not user.default_workspace:
                values["default_workspace"] = "Accounting"
            if not user.default_app:
                values["default_app"] = "easyrent_multicompany"
            if values:
                frappe.db.set_value("User", user.name, values, update_modified=False)
                frappe.clear_cache(user=user.name)


def setup_sidebar():
    """Keep the company dashboard next to native accounting operations."""
    from frappe.desk.doctype.custom_sidebar.custom_sidebar import add_site_sidebar_item
    # The native site layer preserves upstream/sidebar and user customizations;
    # the supported helper deduplicates and filters additions by permissions.
    entries = [
        ("Page", "Company Accounting", "erb-company-accounting"),
        ("DocType", "Automatic Intercompany Pairs", "ERB Intercompany Rule"),
        ("DocType", "Bank Transactions", "Bank Transaction"),
        ("DocType", "Bank Statement Import", "Bank Statement Import"),
        ("DocType", "Payment Reconciliation", "Payment Reconciliation"),
        ("DocType", "Assets", "Asset"),
        ("DocType", "Recurring Documents", "Auto Repeat"),
        ("DocType", "Accounting Periods", "Accounting Period"),
        ("DocType", "Period Closing", "Period Closing Voucher"),
        ("DocType", "Coretax XML Export", "Coretax XML Exporter"),
    ]
    for label, target in [("Booking sync operations", "ERB Booking Sync"), ("ERP sync mappings", "ERB Sync Mapping"),
                          ("ERP sync companies", "ERB Sync Company"), ("Review e-Statement BCA", "ERB BCA Review")]:
        if frappe.db.exists("DocType", target):
            entries.append(("DocType", label, target))
    for kind, label, target in entries:
        add_site_sidebar_item("Accounts", {"label": label, "item_type": kind,
            "link_type": kind, "link_doctype": kind, "link_to": target,
            "type": "Link", "icon": "landmark"})
