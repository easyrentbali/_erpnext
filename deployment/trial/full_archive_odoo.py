"""Admin-only complete GDB source archive in the new Odoo database."""
import base64
import hashlib
import json
from pathlib import Path
assert env.cr.dbname=='accounting_full_gdb_20261218'
ROOT=Path('/var/lib/odoo/.full-gdb-20261218');manifest=json.loads((ROOT/'archive/manifest.private.json').read_text())
if not manifest['all_source_fields_retained'] or manifest['rows']!=441496:raise ValueError('Archive incomplete')
receipt={}
for relation,record in manifest['relations'].items():
    raw=(ROOT/'archive'/record['file']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=record['archive_sha256']:raise ValueError('Archive source hash differs')
    key='gdb.full.'+manifest['source_sha256'][:12]+'.'+relation
    metadata=env['ir.config_parameter'].search([('key','=',key)])
    payload=json.dumps({**record,'source_sha256':manifest['source_sha256'],'policy':manifest['security_policy']})
    if not metadata:metadata=env['ir.config_parameter'].create({'key':key,'value':payload})
    else:metadata.value=payload
    attachments=env['ir.attachment'].search([('res_model','=','ir.config_parameter'),('res_id','=',metadata.id)])
    if not attachments:attachments=env['ir.attachment'].create({'name':record['file'],'type':'binary','raw':raw,'mimetype':'application/gzip','res_model':'ir.config_parameter','res_id':metadata.id,'public':False,'description':'GDB full source: '+relation+'; '+str(record['rows'])+' rows; SHA256 '+record['archive_sha256']})
    if len(attachments)!=1 or hashlib.sha256(attachments.raw).hexdigest()!=record['archive_sha256']:raise ValueError('Native attached archive differs')
    receipt[relation]={'rows':record['rows'],'archive_sha256':record['archive_sha256'],'attachment_id':attachments.id,'restricted_model':metadata._name};env.cr.commit()
group=env.ref('base.group_system');action=env['ir.actions.act_window'].search([('name','=','Arsip GDB Lengkap')])
if not action:action=env['ir.actions.act_window'].create({'name':'Arsip GDB Lengkap','res_model':'ir.attachment','view_mode':'list,form','domain':"[('res_model','=','ir.config_parameter'),('description','=like','GDB full source:%')]",'context':"{'create':False,'edit':False,'delete':False}"})
if not env['ir.ui.menu'].search([('name','=','Arsip GDB Lengkap')]):env['ir.ui.menu'].create({'name':'Arsip GDB Lengkap','parent_id':env.ref('account.menu_finance_configuration').id,'action':'ir.actions.act_window,'+str(action.id),'group_ids':[(6,0,[group.id])]})
env.cr.commit();target=ROOT/'odoo-archive-receipt.json';target.write_text(json.dumps({'tables':len(receipt),'rows':sum(r['rows'] for r in receipt.values()),'admin_only':True,'relations':receipt},indent=2));target.chmod(0o600)
print('Odoo complete archive verified',len(receipt),sum(r['rows'] for r in receipt.values()))
