"""Provision a draft-only native connector identity; retain one-time credentials privately.

Existing human identities, company admission and financial documents are unchanged.
An uncertain setup is read back by its native checkpoint, never by issuing another key.
"""
from pathlib import Path
import argparse
import json
from access import Kube, STATE, private_json

LOGIN = 'erp-booking-sync@team.easyrentbali.com'
DATABASE = 'accounting_full_gdb_20261218'

ODOO = '''import json,os,datetime
from pathlib import Path
assert env.cr.dbname=='accounting_full_gdb_20261218'
checkpoint=Path('/var/lib/odoo/.erp-booking-sync/access.private.json')
login='erp-booking-sync@team.easyrentbali.com'
users=env['res.users'].with_context(active_test=False).search([('login','=',login)])
if checkpoint.exists():
 receipt=json.loads(checkpoint.read_text())
 assert len(users)==1 and users.id==receipt['user_id'] and users.active
 assert env['res.users.apikeys']._check_credentials(scope='rpc',key=receipt['token'])==users.id
else:
 assert not users,'Existing connector identity has no exact credential checkpoint; inspect, do not rotate'
 company=env['res.company'].search([('name','=','PT EBM')]);assert len(company)==1
 group=env.ref('erb_booking_sync.group_sync_bot')
 users=env['res.users'].with_context(no_reset_password=True,mail_create_nosubscribe=True,tracking_disable=True).create({'name':'ERP booking connector — drafts only','login':login,'email':False,'company_id':company.id,'company_ids':[(6,0,company.ids)],'group_ids':[(6,0,[env.ref('base.group_user').id,group.id])]})
 expires=datetime.datetime.now()+datetime.timedelta(days=90)
 token=env['res.users.apikeys'].with_user(users).sudo()._generate('rpc','ERP booking connector 20261223',expires)
 receipt={'operation_id':'native-sync-access-20261223-1','database':env.cr.dbname,'user_id':users.id,'token':token,'company_ids':company.ids,'expires_at':expires.isoformat(),'draft_only':True}
 checkpoint.parent.mkdir(mode=0o700,exist_ok=True)
 fd=os.open(checkpoint,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'w')as stream:json.dump(receipt,stream)
 env.cr.commit()
assert users.has_group('erb_booking_sync.group_sync_bot')
assert not users.has_group('base.group_system')
assert users.company_ids.mapped('name')==['PT EBM']
print('SYNC_ACCESS_PRIVATE='+json.dumps(receipt))
'''

ERP = '''import frappe,json,os
from pathlib import Path
from frappe.utils.password import set_encrypted_password,get_decrypted_password
frappe.init(site='full-gdb-20261218',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
try:
 assert frappe.conf.db_name=='accounting_full_gdb_20261218' and frappe.conf.pause_scheduler and frappe.conf.mute_emails
 checkpoint=Path('/home/frappe/frappe-bench/sites/.erp-booking-sync/access.private.json');login='erp-booking-sync@team.easyrentbali.com'
 if checkpoint.exists():
  receipt=json.loads(checkpoint.read_text());user=frappe.get_doc('User',login)
  assert user.enabled and user.api_key==receipt['token'].split(':')[0]
  assert get_decrypted_password('User',login,'api_secret')==receipt['token'].split(':')[1]
 else:
  assert not frappe.db.exists('User',login),'Existing connector identity has no exact credential checkpoint; inspect, do not rotate'
  user=frappe.get_doc({'doctype':'User','email':login,'first_name':'ERP booking connector','last_name':'drafts only','send_welcome_email':0,'roles':[{'role':'Accounts User'},{'role':'ERB Sync Bot'}]}).insert()
  frappe.get_doc({'doctype':'User Permission','user':login,'allow':'Company','for_value':'PT EBM','apply_to_all_doctypes':1}).insert()
  key=frappe.generate_hash(length=32);secret=frappe.generate_hash(length=32)
  user.api_key=key;user.save();set_encrypted_password('User',login,secret,'api_secret')
  receipt={'operation_id':'native-sync-access-20261223-1','database':frappe.conf.db_name,'site':frappe.local.site,'user_id':login,'token':key+':'+secret,'companies':['PT EBM'],'draft_only':True}
  checkpoint.parent.mkdir(mode=0o700,exist_ok=True)
  fd=os.open(checkpoint,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,'w')as stream:json.dump(receipt,stream)
  frappe.db.commit()
 assert 'ERB Sync Bot'in frappe.get_roles(login) and 'System Manager'not in frappe.get_roles(login)
 assert frappe.get_all('User Permission',filters={'user':login,'allow':'Company'},pluck='for_value')==['PT EBM']
 print('SYNC_ACCESS_PRIVATE='+json.dumps(receipt))
finally:frappe.destroy()
'''


def target_image(app, deployment, image):
    containers = deployment['spec']['template']['spec']['containers']
    name = 'odoo' if app == 'odoo' else 'backend'
    matches = [row for row in containers if row['name'] == name]
    if len(matches) != 1 or matches[0]['image'] != image or not deployment['status'].get('readyReplicas'):
        raise ValueError('The ready application/image differs from the reviewed target')
    return name


def run(app):
    if app not in ('odoo', 'erpnext'):
        raise ValueError('Unknown accounting application')
    image = json.loads((STATE / (app + '-image.private.json')).read_text())
    output = STATE.parent / 'sync-20261222' / (app + '-connector-access.private.json')
    k = Kube()
    try:
        ns = 'accounting-' + app
        deployment = k.request('/apis/apps/v1/namespaces/' + ns + '/deployments/' + app)
        container = target_image(app, deployment, image['image'])
        command = ['odoo', 'shell', '--config=/run/odoo/odoo.conf', '--no-http', '-d', DATABASE] if app == 'odoo' else ['/home/frappe/frappe-bench/env/bin/python', '-']
        result = k.kubectl(['-n', ns, 'exec', '-i', 'deployment/' + app, '-c', container, '--', *command],
                           input=ODOO if app == 'odoo' else ERP, capture_output=True, text=True)
        lines = [line.split('SYNC_ACCESS_PRIVATE=', 1)[1] for line in result.stdout.splitlines() if line.startswith('SYNC_ACCESS_PRIVATE=')]
        if len(lines) != 1:
            raise ValueError('Credential readback is uncertain; retain the native checkpoint before another operation')
        receipt = json.loads(lines[0])
        if receipt['database'] != DATABASE or not receipt['draft_only']:
            raise ValueError('Native identity readback differs')
        private_json(output, {**receipt, 'image': image['image'], 'source_commit': image['source_commit']})
        print(app + ': draft-only account verified; private credential checkpoint retained; company admission unchanged')
    finally:
        k.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('app', choices=['odoo', 'erpnext'])
    run(parser.parse_args().app)
