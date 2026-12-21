"""Restricted native source archive index in the new ERPNext database only."""
import hashlib
import json
from pathlib import Path
import frappe
ROOT=Path('/home/frappe/frappe-bench/sites/.full-gdb-20261218')
frappe.init(site='full-gdb-20261218',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
try:
    if frappe.conf.db_name!='accounting_full_gdb_20261218':raise ValueError('Wrong archive target')
    manifest=json.loads((ROOT/'archive/manifest.private.json').read_text())
    if not manifest['all_source_fields_retained'] or manifest['rows']!=441496:raise ValueError('Full archive not complete')
    if not frappe.db.exists('DocType','GDB Source Archive'):
        frappe.get_doc({'doctype':'DocType','name':'GDB Source Archive','module':'Custom','custom':1,'autoname':'field:source_relation','track_changes':1,
          'fields':[{'fieldname':'source_relation','label':'Tabel / View Sumber','fieldtype':'Data','reqd':1,'unique':1,'in_list_view':1},
                    {'fieldname':'source_rows','label':'Jumlah Baris','fieldtype':'Int','read_only':1,'in_list_view':1},
                    {'fieldname':'source_kind','label':'Jenis','fieldtype':'Data','read_only':1,'in_list_view':1},
                    {'fieldname':'source_hash','label':'SHA256 Arsip','fieldtype':'Data','read_only':1},
                    {'fieldname':'archive_file','label':'Arsip Lengkap Privat','fieldtype':'Attach','read_only':1},
                    {'fieldname':'metadata_json','label':'Metadata Sumber','fieldtype':'Code','options':'JSON','read_only':1}],
          'permissions':[{'role':'System Manager','read':1,'create':1,'write':1,'export':1}]}).insert()
        frappe.db.commit()
    receipt={}
    for relation,record in manifest['relations'].items():
        file=ROOT/'archive'/record['file'];data=file.read_bytes()
        if hashlib.sha256(data).hexdigest()!=record['archive_sha256']:raise ValueError('Archive hash differs')
        doc=frappe.get_doc('GDB Source Archive',relation) if frappe.db.exists('GDB Source Archive',relation) else frappe.get_doc({'doctype':'GDB Source Archive','source_relation':relation}).insert()
        attached=frappe.get_all('File',filters={'attached_to_doctype':'GDB Source Archive','attached_to_name':doc.name,'is_private':1},fields=['name','file_url'])
        if not attached:
            f=frappe.get_doc({'doctype':'File','file_name':record['file'],'is_private':1,'attached_to_doctype':'GDB Source Archive','attached_to_name':doc.name,'content':data}).insert()
            url=f.file_url
        elif len(attached)==1:url=attached[0].file_url
        else:raise ValueError('Duplicate table attachment')
        doc.update({'source_rows':record['rows'],'source_kind':'View turunan' if record['is_view'] else 'Tabel sumber','source_hash':record['archive_sha256'],'archive_file':url,'metadata_json':json.dumps({**record,'source_sha256':manifest['source_sha256'],'policy':manifest['security_policy']},indent=2)});doc.save();frappe.db.commit()
        saved=frappe.get_doc('File',{'file_url':url});assert hashlib.sha256(saved.get_content()).hexdigest()==record['archive_sha256']
        receipt[relation]={'rows':record['rows'],'archive_sha256':record['archive_sha256'],'private_file':True,'native_archive_record':doc.name}
    out=ROOT/'erpnext-archive-receipt.json';out.write_text(json.dumps({'tables':len(receipt),'rows':sum(r['rows'] for r in receipt.values()),'admin_only':True,'relations':receipt},indent=2));out.chmod(0o600)
    print('ERP complete archive verified',len(receipt),sum(r['rows'] for r in receipt.values()))
finally:frappe.db.rollback();frappe.destroy()
