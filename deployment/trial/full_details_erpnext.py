"""Add native source references/details without changing imported financial amounts."""
import html
import json
from pathlib import Path
import re
import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
ROOT=Path('/home/frappe/frappe-bench/sites/.full-gdb-20261218');SHA='7891b475853bfba86dad22e4f4d45fe2707e5301de8a9d6e0febe50bd90c966a'
frappe.init(site='full-gdb-20261218',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
try:
    if frappe.conf.db_name!='accounting_full_gdb_20261218':raise ValueError('Wrong details target')
    details=json.loads((ROOT/'source-details.private.json').read_text());checkpoint=json.loads((ROOT/'erpnext-checkpoint.json').read_text())
    models=['Account','Customer','Supplier','Contact','Item','Sales Invoice','Purchase Invoice','Payment Entry','Journal Entry']
    fields={model:[{'fieldname':'custom_gdb_reference','label':'Referensi Zahir Asli','fieldtype':'Data','read_only':1,'in_list_view':int(model in ['Sales Invoice','Purchase Invoice','Journal Entry','Payment Entry']),'insert_after':{'Sales Invoice':'customer','Purchase Invoice':'supplier','Payment Entry':'party','Journal Entry':'company','Account':'account_name','Customer':'customer_name','Supplier':'supplier_name','Contact':'first_name','Item':'item_name'}[model]},
      {'fieldname':'custom_gdb_source_section','label':'Arsip Sumber GDB','fieldtype':'Section Break','collapsible':1,'insert_after':next(f.fieldname for f in reversed(frappe.get_meta(model).fields) if not f.fieldname.startswith('custom_gdb_'))},
      {'fieldname':'custom_gdb_source_details','label':'Data Sumber GDB Lengkap','fieldtype':'Code','options':'JSON','read_only':1,'collapsible':1,'insert_after':'custom_gdb_source_section'}] for model in models}
    create_custom_fields(fields)
    for key,target in checkpoint['mapping']['parties'].items():
        original=details['CARDFILE'][key];values=original['values'];doc=frappe.get_doc(target['doctype'],target['name']);doc.custom_gdb_reference=values.get('KODE') or key;doc.custom_gdb_source_details=json.dumps(original['typed_source'],ensure_ascii=True,indent=2)
        if doc.doctype in ['Customer','Supplier']:
            field='customer_details' if doc.doctype=='Customer' else 'supplier_details'
            if values.get('CATATAN'):doc.set(field,'<pre>'+html.escape(values['CATATAN'])+'</pre>')
        doc.save()
        if (values.get('ALAMAT1') or values.get('ALAMAT2')) and values.get('KOTA') and values.get('NEGARA'):
            title='GDB '+key+' '+target['name'];exists=frappe.db.get_value('Address',{'address_title':title})
            if not exists:
                country=values.get('NEGARA');country='Indonesia' if country.upper() in ['ID','INA','INDONESIA'] else country
                if not frappe.db.exists('Country',country):continue
                address={'doctype':'Address','address_title':title,'address_type':'Billing','address_line1':values.get('ALAMAT1') or values.get('ALAMAT2'),'address_line2':values.get('ALAMAT2') if values.get('ALAMAT1') else '', 'city':values['KOTA'],'country':country,'pincode':values.get('KODEPOS'),'links':[{'link_doctype':target['doctype'],'link_name':target['name']}]}
                if values.get('EMAIL') and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',values['EMAIL']):address['email_id']=values['EMAIL']
                if values.get('TELPON1'):address['phone']=values['TELPON1']
                frappe.get_doc(address).insert()
        frappe.db.commit()
    for relation,model,key_field,source_kind in [('INVENTOR','Item','NOINDEX','item'),('KIRAAN','Account','KODE','account')]:
        for key,original in details[relation].items():
            target=frappe.db.get_value(model,{'custom_zahir_source_id':'zahir:'+SHA+':'+source_kind+':'+key})
            if not target:raise ValueError('Source master mapping missing')
            frappe.db.set_value(model,target,{'custom_gdb_reference':original['values'].get('KODE') or key,'custom_gdb_source_details':json.dumps(original['typed_source'],indent=2)},update_modified=False)
        frappe.db.commit()
    for key,target in checkpoint['operations'].items():
        source_id=key.rsplit(':',1)[1];header=details['G_JURNAL'][source_id];docdata={'header':header['typed_source']}
        frappe.db.set_value(target['doctype'],target['name'],{'custom_gdb_reference':header['values'].get('NOJURNAL') or source_id,'custom_gdb_source_details':json.dumps(docdata,indent=2)},update_modified=False)
    settings=frappe.get_single('System Settings');settings.language='id';settings.save()
    for user in frappe.get_all('User',filters={'enabled':1,'user_type':'System User'},pluck='name'):
        doc=frappe.get_doc('User',user);doc.language='id';doc.default_workspace='Accounting';doc.save();frappe.clear_cache(user=user)
    frappe.db.commit();frappe.clear_cache()
    target=ROOT/'erpnext-source-details-receipt.json';target.write_text(json.dumps({'masters':{k:len(details[k]) for k in ['CARDFILE','INVENTOR','KIRAAN']},'document_references':len(checkpoint['operations']),'financial_amounts_modified':False,'default_language':'id'}));target.chmod(0o600)
    print('ERP original references/master fields linked; Indonesian default restored')
finally:frappe.db.rollback();frappe.destroy()
