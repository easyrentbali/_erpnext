from hashlib import sha256
from pathlib import Path

app_name = "easyrent_multicompany"
app_title = "Easy Rent Finance"
app_publisher = "Easy Rent Bali"
app_description = "Accounting company viewing scope and native financial reports"
app_email = "it@team.easyrentbali.com"
app_license = "MIT"
required_apps = ["erpnext"]
add_to_apps_screen = [{
    "name": "easyrent_multicompany",
    "title": "Accounting",
    "logo": "/assets/erpnext/images/erpnext-logo.svg",
    "route": "/desk/accounts/Workspaces/Accounting",
    "has_permission": "easyrent_multicompany.navigation.has_accounting_access",
}]
_scope_revision = sha256((Path(__file__).parent / "public/js/company_scope.js").read_bytes()).hexdigest()[:12]
app_include_js = [f"/assets/easyrent_multicompany/js/company_scope.js?v={_scope_revision}"]
_desk_revision = sha256((Path(__file__).parent / "public/js/desk_usability.js").read_bytes()).hexdigest()[:12]
app_include_js.append(f"/assets/easyrent_multicompany/js/desk_usability.js?v={_desk_revision}")
_style_revision = sha256((Path(__file__).parent / 'public/css/company_scope.css').read_bytes()).hexdigest()[:12]
app_include_css = [f'/assets/easyrent_multicompany/css/company_scope.css?v={_style_revision}']
boot_session = "easyrent_multicompany.api.boot_session"
after_install = "easyrent_multicompany.install.setup"
after_migrate = "easyrent_multicompany.install.setup"
# Custom BCA DocType controls are installed as one maintained Client Script.
override_whitelisted_methods = {
    "frappe.desk.reportview.get": "easyrent_multicompany.api.list_get",
    "frappe.desk.reportview.get_count": "easyrent_multicompany.api.list_count",
    "frappe.desk.reportview.export_query": "easyrent_multicompany.api.list_export",
}

doc_events = {
    'File': {'before_validate': 'easyrent_multicompany.bca_statement.protect_source_file', 'on_trash': 'easyrent_multicompany.bca_statement.protect_source_file'},
    'ERB BCA Review': {'validate': 'easyrent_multicompany.bca_statement.protect_review', 'on_trash': 'easyrent_multicompany.bca_statement.protect_source_delete'},
    'ERB Booking Sync': {'validate': 'easyrent_multicompany.booking_sync.protect_operation', 'on_trash': 'easyrent_multicompany.booking_sync.protect_operation'},
    'ERB Sync Mapping': {'validate': 'easyrent_multicompany.booking_sync.protect_mapping'},
    "ERB Intercompany Rule": {"validate": "easyrent_multicompany.intercompany.validate_rule"},
    "Sales Invoice": {
        "validate": ["easyrent_multicompany.intercompany.protect_links", "easyrent_multicompany.booking_sync.draft_only"],
        'before_submit': 'easyrent_multicompany.booking_sync.draft_only',
        "on_submit": "easyrent_multicompany.intercompany.create_counterpart",
        "before_cancel": "easyrent_multicompany.intercompany.before_source_cancel",
    },
    "Purchase Invoice": {
        "validate": "easyrent_multicompany.intercompany.protect_links",
        "before_submit": "easyrent_multicompany.intercompany.validate_target",
        "on_trash": "easyrent_multicompany.intercompany.unlink_draft",
    },
    'Payment Entry': {'validate': 'easyrent_multicompany.booking_sync.draft_only', 'before_submit': 'easyrent_multicompany.booking_sync.draft_only'},
    'Journal Entry': {'validate': 'easyrent_multicompany.booking_sync.draft_only', 'before_submit': 'easyrent_multicompany.booking_sync.draft_only'},
}
