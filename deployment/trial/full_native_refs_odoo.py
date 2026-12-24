"""Read only native imported profile identities in the new Odoo database."""
import json
from pathlib import Path
import hashlib
assert env.cr.dbname=='accounting_full_gdb_20261218'
ROOT=Path('/var/lib/odoo/.full-gdb-20261218');profile=json.loads((ROOT/'real-profile.private.json').read_text());checkpoint=json.loads((ROOT/'odoo-checkpoint.json').read_text());sha=checkpoint['source_sha256'];refs={}
def lookup(kind,key):return env.ref('zahir_trial.z'+sha[:12]+'_'+kind+'_'+hashlib.sha256(str(key).encode()).hexdigest()[:24])
for key in ['budi','partial_invoice','unpaid_invoice','bill','deposit','accrual','original_31210']:
    operation=profile[key]['operation_id'];record=checkpoint['operations'].get(operation)
    if not record:raise ValueError('Profile source record not imported: '+key)
    doc=env['account.move'].browse(record['move_id'])
    if doc.state!='posted' or doc.company_id.id!=1:raise ValueError('Native profile status differs')
    refs[key]={'id':doc.id,'model':doc._name,'move_type':doc.move_type,'name':doc.name,'original_reference':profile[key]['reference']}
refs['budi_payment']={'model':'account.payment','id':lookup('payment',profile['budi_payment']['operation_id']).id}
refs['budi_customer']={'model':'res.partner','id':lookup('party','205').id}
refs['vehicle']={'model':'product.template','id':lookup('item',profile['vehicle']['source_id']).id}
masters=json.loads((ROOT/'masters.json').read_text());refs['accounts']={r['code']:lookup('account',r['code']).id for r in masters['accounts']}
refund=env['account.move'].search([('company_id','=',1),('line_ids.name','ilike','Refund Deposit Tamu:')],limit=1)
if not refund:raise ValueError('No native source refund journal')
refs['refund']={'id':refund.id,'model':refund._name,'name':refund.name}
menus=[]
for menu in env['ir.ui.menu'].with_context(lang='en_US').search([]):
 action=menu.action
 if action and action._name in ['ir.actions.act_window','ir.actions.client']:
  menus.append({'label':menu.name,'action_id':action.id,'model':getattr(action,'res_model',None),'tag':getattr(action,'tag',None),'xmlid':menu.get_external_id().get(menu.id)})
refs['menus']=menus
target=ROOT/'odoo-real-refs.json';target.write_text(json.dumps(refs,indent=2));target.chmod(0o600);print('Real Odoo source references verified',len(refs));env.cr.rollback()
