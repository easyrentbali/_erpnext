"""Named, unposted AIZE/EBM illustration beside immutable imported source books."""
import json
from pathlib import Path
import frappe
ROOT=Path('/home/frappe/frappe-bench/sites/.full-gdb-20261218')
frappe.init(site='full-gdb-20261218',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
try:
    assert frappe.conf.db_name=='accounting_full_gdb_20261218'
    checkpoint=json.loads((ROOT/'erpnext-checkpoint.json').read_text());profile=json.loads((ROOT/'real-profile.private.json').read_text())
    if checkpoint.get('verified_operation_count')!=19675:raise ValueError('Source import must finish first')
    if not frappe.db.exists('Company','PT AIZE'):frappe.get_doc({'doctype':'Company','company_name':'PT AIZE','abbr':'AIZE','country':'Indonesia','default_currency':'IDR'}).insert()
    if not frappe.db.exists('Customer','PT AIZE'):
        frappe.get_doc({'doctype':'Customer','customer_name':'PT AIZE','customer_type':'Company','customer_group':'Zahir Customers','territory':'All Territories','is_internal_customer':1,'represents_company':'PT AIZE','companies':[{'company':'PT EBM'}],'custom_zahir_source_id':'illustration:PT-AIZE:internal-customer','custom_gdb_reference':'ILUSTRASI - BUKAN MASTER DARI GDB'}).insert()
    if not frappe.db.exists('Supplier','PT EBM'):
        frappe.get_doc({'doctype':'Supplier','supplier_name':'PT EBM','supplier_type':'Company','supplier_group':'Zahir Suppliers','is_internal_supplier':1,'represents_company':'PT EBM','companies':[{'company':'PT AIZE'}],'custom_zahir_source_id':'illustration:PT-EBM:internal-supplier','custom_gdb_reference':'ILUSTRASI - BUKAN MASTER DARI GDB'}).insert()
    base={'currency':'IDR','conversion_rate':1,'posting_date':'2026-12-18','due_date':'2026-12-31','remarks':'ILUSTRASI PT EBM pemilik / PT AIZE pengguna. Harga internal Rp250000 belum dikonfirmasi. Bukan transaksi GDB, bukan faktur BUDI PI27900, dan belum diposting.','taxes':[]}
    docs={}
    for kind,company,party,field,amountfield,pricelist in [('Sales Invoice','PT EBM','PT AIZE','customer','income_account','Zahir Selling'),('Purchase Invoice','PT AIZE','PT EBM','supplier','expense_account','Zahir Buying')]:
        key='illustration:AVANZA-PT-EBM-PT-AIZE:'+kind;name=frappe.db.get_value(kind,{'custom_zahir_source_id':key})
        if name:doc=frappe.get_doc(kind,name)
        else:
            account=checkpoint['mapping']['accounts']['41001'] if kind=='Sales Invoice' else frappe.db.get_value('Account',{'company':company,'root_type':'Expense','is_group':0,'disabled':0})
            cost=frappe.db.get_value('Cost Center',{'company':company,'is_group':0})
            values={**base,'doctype':kind,'company':company,field:party,'custom_zahir_source_id':key,'custom_gdb_reference':'ILUSTRASI EBM-AIZE AVANZA','items':[{'item_name':profile['vehicle']['name'],'description':'ILUSTRASI penggunaan '+profile['vehicle']['name'],'qty':1,'rate':250000,'uom':'Day','stock_uom':'Day','conversion_factor':1,'cost_center':cost,amountfield:account}], 'selling_price_list' if kind=='Sales Invoice' else 'buying_price_list':pricelist,'price_list_currency':'IDR','plc_conversion_rate':1,'update_stock':0}
            doc=frappe.get_doc(values).insert()
        if doc.docstatus!=0 or frappe.db.count('GL Entry',{'voucher_type':kind,'voucher_no':doc.name,'is_cancelled':0}):raise ValueError('Illustration must remain an unposted draft')
        docs[kind]={'name':doc.name,'company':company,'state':'Draft','amount':str(doc.grand_total),'illustration_only':True}
    frappe.db.commit();target=ROOT/'erpnext-named-illustration.json';target.write_text(json.dumps({'companies':['PT EBM','PT AIZE'],'drafts':docs,'source_history_changed':False,'intercompany_rule_enabled':False,'price_and_owner_role_unconfirmed':True},indent=2));target.chmod(0o600);print('Real-name illustration setup complete; both documents are unposted drafts')
finally:frappe.db.rollback();frappe.destroy()
