"""Preserve full source master fields and readable original document references."""
import json
from pathlib import Path
import re
import odoo_import_job as base
assert env.cr.dbname=='accounting_full_gdb_20261218'
ROOT=Path('/var/lib/odoo/.full-gdb-20261218');details=json.loads((ROOT/'source-details.private.json').read_text())
for model in ['res.partner','product.template','account.account','account.move']:
    for field,kind,label in [('x_gdb_reference','char','Referensi Zahir Asli'),('x_gdb_source_details','text','Data Sumber GDB Lengkap')]:
        if field not in env[model]._fields:
            env['ir.model.fields'].create({'name':field,'model_id':env['ir.model']._get_id(model),'ttype':kind,'field_description':label,'readonly':True,'state':'manual'})
    env.cr.commit()
company=env['res.company'].browse(1)
def xmlname(kind,key):return 'z'+base.SHA[:12]+'_'+kind+'_'+__import__('hashlib').sha256(str(key).encode()).hexdigest()[:24]
def target(kind,key):
    record=env.ref('zahir_trial.'+xmlname(kind,key),raise_if_not_found=False)
    if not record:raise ValueError('Source native mapping missing')
    return record
for key,original in details['CARDFILE'].items():
    doc=target('party',key);v=original['values'];values={'x_gdb_reference':v.get('KODE') or key,'x_gdb_source_details':json.dumps(original['typed_source'],indent=2),'street':v.get('ALAMAT1') or False,'street2':v.get('ALAMAT2') or False,'city':v.get('KOTA') or False,'zip':v.get('KODEPOS') or False,'phone':v.get('TELPON1') or v.get('HANDPHONE') or False,'website':v.get('WEBPAGES') or False,'comment':__import__('markupsafe').escape(v.get('CATATAN') or '')}
    if v.get('EMAIL') and re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v['EMAIL']):values['email']=v['EMAIL']
    if v.get('NEGARA'):
        code=v['NEGARA'].upper();country=env['res.country'].search([('code','=',code)],limit=1) if len(code)==2 else env['res.country'].with_context(lang='en_US').search([('name','=ilike',v['NEGARA'])],limit=1)
        if country:values['country_id']=country.id
    doc.write(values)
env.cr.commit()
for relation,kind in [('INVENTOR','item'),('KIRAAN','account')]:
    for key,original in details[relation].items():target(kind,key).write({'x_gdb_reference':original['values'].get('KODE') or key,'x_gdb_source_details':json.dumps(original['typed_source'],indent=2)})
    env.cr.commit()
checkpoint=json.loads((ROOT/'odoo-checkpoint.json').read_text())
for operation,record in checkpoint['operations'].items():
    doc=env['account.move'].browse(record['move_id']);key=operation.rsplit(':',1)[1];header=details['G_JURNAL'][key]
    doc.write({'x_gdb_reference':header['values'].get('NOJURNAL') or key,'x_gdb_source_details':json.dumps({'header':header['typed_source']},indent=2)})
env.cr.commit()
views=[('account.move','account.view_move_form','//field[@name="partner_id"]'),('res.partner','base.view_partner_form','//sheet/notebook'),('product.template','product.product_template_only_form_view','//sheet/notebook'),('account.account','account.view_account_form','//sheet')]
for model,parent,xpath in views:
    name='gdb.full.source.'+model
    if env['ir.ui.view'].search([('name','=',name)]):continue
    content='<field name="x_gdb_reference" readonly="1"/>'
    if model in ['res.partner','product.template']:arch='<data><xpath expr="'+xpath.replace(chr(34),'&quot;')+'" position="inside"><page string="Sumber GDB"><group>'+content+'<field name="x_gdb_source_details" readonly="1" nolabel="1"/></group></page></xpath></data>'
    else:arch='<data><xpath expr="'+xpath.replace(chr(34),'&quot;')+'" position="after">'+content+'</xpath></data>' if model=='account.move' else '<data><xpath expr="'+xpath.replace(chr(34),'&quot;')+'" position="inside"><group>'+content+'</group></xpath></data>'
    env['ir.ui.view'].create({'name':name,'model':model,'inherit_id':env.ref(parent).id,'arch_db':arch})
env.ref('account.menu_finance').with_context(lang='id_ID').write({'name':'Akuntansi'})
env.cr.commit();env.registry.clear_cache();env.registry.signal_changes()
target_path=ROOT/'odoo-source-details-receipt.json';target_path.write_text(json.dumps({'masters':{k:len(details[k]) for k in ['CARDFILE','INVENTOR','KIRAAN']},'document_references':len(checkpoint['operations']),'financial_amounts_modified':False}));target_path.chmod(0o600)
print('Odoo master details/original references linked without changing financial amounts')
