"""Post exact source openings only under the user's approved holding policy."""
from collections import defaultdict
from decimal import Decimal
import json
from pathlib import Path
import hashlib
assert env.cr.dbname=='accounting_full_gdb_20261218'
ROOT=Path('/var/lib/odoo/.full-gdb-20261218');policy=json.loads((ROOT/'opening-policy.private.json').read_text());review=json.loads((ROOT/'opening-review.private.json').read_text());sha=review['source_sha256']
if policy.get('choice')!='explicit_migration_holding_contacts' or not policy.get('user_authorized') or policy.get('source_sha256')!=sha:raise ValueError('Opening party policy not authorized')
def lookup(kind,key):return env.ref('zahir_trial.z'+sha[:12]+'_'+kind+'_'+hashlib.sha256(str(key).encode()).hexdigest()[:24])
key='zahir:'+sha+':opening:2025-12-31';move=env['account.move'].search([('ref','=',key),('company_id','=',1)]);expected={};lines=[];technical={}
for row in review['accounts']:
    code=row['account_code'];account=lookup('account',code);expected[account.id]=[Decimal(row['debit']),Decimal(row['credit'])]
    if code=='21010':
        for source in review['exact_opening_ap_bills']:lines.append((0,0,{'account_id':account.id,'partner_id':lookup('party',source['party_id']).id,'debit':0,'credit':float(source['amount']),'name':source['reference']}))
        continue
    values={'account_id':account.id,'debit':float(row['debit']),'credit':float(row['credit']),'name':'Saldo awal GDB '+row['account_name']}
    if row['account_type'] in ['Receivable','Payable']:
        ref='MIGRATION-OPENING-UNASSIGNED-'+code;partner=env['res.partner'].search([('ref','=',ref),('company_id','=',1)])
        if not partner:partner=env['res.partner'].create({'name':'Saldo awal GDB - rincian pihak belum tersedia - '+row['account_name'],'ref':ref,'company_id':1,'comment':'Label teknis migrasi yang disetujui pengguna; bukan pihak sebenarnya dari GDB. Rincian pihak belum tersedia.','customer_rank':int(row['account_type']=='Receivable'),'supplier_rank':int(row['account_type']=='Payable')})
        values['partner_id']=partner.id;technical[code]={'id':partner.id,'name':partner.name}
    lines.append((0,0,values))
if not move:move=env['account.move'].create({'company_id':1,'move_type':'entry','journal_id':lookup('journal','general').id,'date':'2025-12-31','ref':key,'line_ids':lines,'x_gdb_reference':'SALDO AWAL GDB 2025-12-31','x_gdb_source_details':json.dumps({'source':review,'authorization':policy},indent=2)})
if len(move)!=1:raise ValueError('Duplicate native opening entry')
if move.state=='draft':move.action_post()
actual=defaultdict(lambda:[Decimal(0),Decimal(0)])
for row in move.line_ids:
    if row.account_id:actual[row.account_id.id][0]+=Decimal(str(row.debit)).quantize(Decimal('.01'));actual[row.account_id.id][1]+=Decimal(str(row.credit)).quantize(Decimal('.01'))
if dict(actual)!=expected or move.state!='posted':raise ValueError('Opening account readback differs')
env.cr.commit();receipt={'passed':True,'move_id':move.id,'source_opening_accounts':len(expected),'all_amounts_match':True,'technical_holding_contacts':technical,'user_policy':policy,'historical_party_detail_pending':True};target=ROOT/'odoo-opening-receipt.json';target.write_text(json.dumps(receipt,indent=2));target.chmod(0o600);print('Reviewed opening balances posted and verified',move.name)
