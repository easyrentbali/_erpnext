"""Run only inside the new Odoo full-import database; configure native defaults."""
import json
from pathlib import Path
assert env.cr.dbname=='accounting_full_gdb_20261218'
country=env.ref('base.id');idr=env.ref('base.IDR');idr.active=True
company=env['res.company'].browse(1);company.write({'name':'PT EBM','country_id':country.id,'currency_id':idr.id})
# Existing trial accounts are reused by identity/password only; legacy GDB
# security records are archived inert and never become login credentials.
bootstrap=globals()['BOOTSTRAP'];admin=env.ref('base.user_admin');admin.login=bootstrap['admin_login'];admin.password=bootstrap['admin_password']
accountant=env.ref('account.group_account_manager');internal=env.ref('base.group_user')
finance=env['res.users'].search([('login','=',bootstrap['finance_login'])])
if not finance:finance=env['res.users'].with_context(no_reset_password=True,mail_create_nosubscribe=True).create({'name':'Finance EBM','login':bootstrap['finance_login'],'password':bootstrap['finance_password'],'company_id':1,'company_ids':[(6,0,[1])],'group_ids':[(6,0,[internal.id,accountant.id])]})
indonesian=env['res.lang'].with_context(active_test=False).search([('code','=','id_ID')])
if not indonesian.active:env['base.language.install'].create({'lang_ids':[(6,0,indonesian.ids)],'overwrite':False}).lang_install()
env['res.users'].search([('share','=',False)]).write({'lang':'id_ID'})
env['ir.default'].set('res.partner','lang','id_ID')
env['ir.cron'].search([]).write({'active':False})
env['ir.mail_server'].search([]).write({'active':False})
for server in env['fetchmail.server'].search([]):server.active=False
if 'rate_interval' in company._fields:company.rate_interval='manual'
env['ir.config_parameter'].set_param('web.base.url','https://odoo-trial.easyrentbali.com')
env['ir.config_parameter'].set_param('web.base.url.freeze','True')
env.cr.commit();print('Full Odoo bootstrap ready; PT EBM, Indonesian, native Finance login, all cron/mail disabled')
