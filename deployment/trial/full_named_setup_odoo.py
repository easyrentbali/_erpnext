"""Named but unposted illustration; imported GDB money is never relabelled."""
import json
from pathlib import Path
assert env.cr.dbname=='accounting_full_gdb_20261218'
ROOT=Path('/var/lib/odoo/.full-gdb-20261218');checkpoint=json.loads((ROOT/'odoo-checkpoint.json').read_text());profile=json.loads((ROOT/'real-profile.private.json').read_text())
if checkpoint.get('verified_operation_count')!=19675:raise ValueError('Source import must finish first')
aize=env['res.company'].search([('name','=','PT AIZE')])
if not aize:aize=env['res.company'].create({'name':'PT AIZE','country_id':env.ref('base.id').id,'currency_id':env.ref('base.IDR').id})
ebm=env['res.company'].browse(1);context={**env.context,'allowed_company_ids':[1,aize.id]};target=env(context=context)
for user in target['res.users'].search([('share','=',False)]):user.company_ids=[(4,aize.id)]
if 'rate_interval' in aize._fields:aize.rate_interval='manual'
accounts={}
for code,name,kind,reconcile in [('AIZE110','Piutang Usaha PT AIZE','asset_receivable',True),('AIZE210','Utang Usaha PT AIZE','liability_payable',True),('AIZE410','Pendapatan Sewa Kendaraan PT AIZE','income',False),('AIZE510','Beban Sewa Kendaraan PT AIZE','expense',False)]:
    record=target['account.account'].search([('company_ids','in',[aize.id]),('code','=',code)])
    if not record:record=target['account.account'].create({'company_ids':[(6,0,[aize.id])],'name':name,'code':code,'account_type':kind,'reconcile':reconcile})
    accounts[kind]=record
purchase=target['account.journal'].search([('company_id','=',aize.id),('type','=','purchase')],limit=1)
if not purchase:purchase=target['account.journal'].create({'name':'Pembelian PT AIZE','code':'AIZB','type':'purchase','company_id':aize.id})
ebm.partner_id.company_id=False;aize.partner_id.company_id=False
ebm.partner_id.with_company(aize).write({'supplier_rank':1,'property_account_payable_id':accounts['liability_payable'].id})
sale=target['account.journal'].search([('company_id','=',1),('code','=','ZSL')],limit=1);income=target['account.account'].with_company(ebm).search([('company_ids','in',[1]),('code','=','41001')]);receivable=target['account.account'].with_company(ebm).search([('company_ids','in',[1]),('code','=','13010')]);aize.partner_id.with_company(ebm).write({'customer_rank':1,'property_account_receivable_id':receivable.id})
refs={}
for kind,company,partner,journal,account in [('out_invoice',ebm,aize.partner_id,sale,income),('in_invoice',aize,ebm.partner_id,purchase,accounts['expense'])]:
    ref='ILUSTRASI-EBM-AIZE-AVANZA-'+kind;doc=target['account.move'].search([('company_id','=',company.id),('ref','=',ref)])
    if not doc:doc=target['account.move'].with_company(company).create({'company_id':company.id,'move_type':kind,'journal_id':journal.id,'partner_id':partner.id,'date':'2026-12-18','invoice_date':'2026-12-18','invoice_date_due':'2026-12-31','currency_id':env.ref('base.IDR').id,'ref':ref,'x_gdb_reference':'ILUSTRASI - BUKAN TRANSAKSI GDB','narration':'Harga internal Rp250000 dan peran pemilik/pengguna adalah ilustrasi belum dikonfirmasi. Bukan faktur BUDI PI27900. Belum diposting.','invoice_line_ids':[(0,0,{'name':'ILUSTRASI '+profile['vehicle']['name'],'quantity':1,'price_unit':250000,'account_id':account.id,'tax_ids':[(6,0,[])]})]})
    if doc.state!='draft':raise ValueError('Illustration must remain unposted')
    refs[kind]={'id':doc.id,'company':company.name,'amount':str(doc.amount_total),'state':doc.state,'illustration_only':True}
target['ir.cron'].search([]).write({'active':False});env.cr.commit();file=ROOT/'odoo-named-illustration.json';file.write_text(json.dumps({'companies':['PT EBM','PT AIZE'],'drafts':refs,'source_history_changed':False,'intercompany_rule_enabled':False,'price_and_owner_role_unconfirmed':True},indent=2));file.chmod(0o600);print('Named illustration setup complete; both documents remain drafts')
