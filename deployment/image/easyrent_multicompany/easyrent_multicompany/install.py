from pathlib import Path
import frappe


def setup():
    setup_intercompany()
    from .booking_sync_install import setup as setup_booking_sync
    setup_booking_sync()
    from .bca_install import setup as setup_bca
    setup_bca()
    from frappe.custom.doctype.property_setter.property_setter import make_property_setter
    # Source items are inactive, so migrated lines are native free-text items.
    # Put their complete stored names in the grid; Item Code remains in row details.
    for doctype in ['Sales Invoice Item', 'Purchase Invoice Item']:
        for field, columns in [('item_name', 4), ('qty', 2), ('rate', 2), ('amount', 2)]:
            make_property_setter(doctype, field, 'in_list_view', '1', 'Check')
            make_property_setter(doctype, field, 'columns', str(columns), 'Int')
        for field in ['item_code', 'warehouse']:
            make_property_setter(doctype, field, 'in_list_view', '0', 'Check')
    # Standard application definitions use the supported source-file importer,
    # rather than enabling Developer Mode to create standard Pages through ORM.
    import json
    from frappe.modules.import_file import import_file_by_path
    module = Path(__file__).parent / "easy_rent_finance"
    files = [module / "page/erb_company_accounting/erb_company_accounting.json",
             *sorted((module / "report").glob("*/*.json")),
             module / "workspace/easy_rent_finance/easy_rent_finance.json"]
    for path in files:
        definition = json.loads(path.read_text())
        if not frappe.db.exists(definition["doctype"], definition["name"]):
            import_file_by_path(str(path), force=True)
    from easyrent_multicompany.navigation import setup_defaults, setup_sidebar
    setup_defaults()
    setup_sidebar()


def setup_intercompany():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    name = 'ERB Intercompany Rule'
    if not frappe.db.exists('DocType', name):
        frappe.get_doc({'doctype': 'DocType', 'name': name, 'module': 'Easy Rent Finance', 'custom': 1,
            'autoname': 'hash', 'title_field': 'target_company', 'track_changes': 1,
            'fields': [
                {'fieldname':'enabled','label':'Enable automatic draft creation','fieldtype':'Check','default':'0','in_list_view':1},
                *[{'fieldname':key,'label':label,'fieldtype':'Link','options':dt,'reqd':1,'in_list_view':1} for key,label,dt in [
                    ('source_company','Source billing company','Company'),('target_company','Target buyer company','Company'),
                    ('customer','Internal customer representing target','Customer'),('supplier','Internal supplier representing source','Supplier')]],
                {'fieldname':'limits','fieldtype':'HTML','options':'Positive untaxed service invoices in the shared base currency. The invoicing user must be authorized for both companies. Draft bills require separate Finance approval.'}],
            'permissions':[{'role':'System Manager','read':1,'write':1,'create':1,'delete':1},
                           {'role':'Accounts Manager','read':1},{'role':'Accounts User','read':1}]}).insert()
    create_custom_fields({
        'Sales Invoice':[{'fieldname':'custom_erb_ic_counterpart','label':'Automatic intercompany bill','fieldtype':'Link',
                          'options':'Purchase Invoice','insert_after':'customer','read_only':1,'no_copy':1}],
        'Purchase Invoice':[
            {'fieldname':'custom_erb_ic_source','label':'Automatic source invoice','fieldtype':'Link','options':'Sales Invoice','insert_after':'supplier','read_only':1,'no_copy':1},
            {'fieldname':'custom_erb_ic_rule','label':'Automatic company pair','fieldtype':'Link','options':name,'insert_after':'custom_erb_ic_source','read_only':1,'no_copy':1}]
    }, update=True)
