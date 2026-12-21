"""Install shipped Indonesian terms and native per-user/default preferences."""
import json
from pathlib import Path

assert env.cr.dbname=='accounting_trial'
indonesian=env['res.lang'].with_context(active_test=False).search([('code','=','id_ID')])
english=env['res.lang'].with_context(active_test=False).search([('code','=','en_US')])
assert len(indonesian)==len(english)==1
if not indonesian.active:
    env['base.language.install'].create({'lang_ids':[(6,0,indonesian.ids)],'overwrite':False}).lang_install()
users=env['res.users'].search([('share','=',False)])
before={u.login:u.lang for u in users}
users.write({'lang':'id_ID'})
# Native defaults affect future user/partner creation; existing customers and
# supplier language properties are preserved.
env['ir.default'].set('res.partner','lang','id_ID')
template=env.ref('base.default_user',raise_if_not_found=False)
if template:template.lang='id_ID'
assert english.active and indonesian.active
translated=env['ir.model.fields'].with_context(lang='id_ID').search([('model','=','account.move'),('name','=','partner_id')],limit=1).field_description
result={'passed':True,'language':'id_ID','user_count':len(users),'user_languages':{u.login:u.lang for u in users},'before':before,
    'new_partner_language_default':env['ir.default']._get('res.partner','lang'),'default_user_template':bool(template),'new_internal_user_default':env['res.users'].with_context(lang='id_ID').default_get(['lang']).get('lang'),
    'sample_partner_field':translated,'english_available':english.active,'financial_writes':False}
env.cr.commit()
env.registry.clear_cache()
env.registry.signal_changes()
path=Path('/var/lib/odoo/.accounting-inputs/indonesian-language.json');path.write_text(json.dumps(result,indent=2)+'\n');path.chmod(0o600)
print('LANGUAGE='+json.dumps(result))
