"""Reviewed Indonesian menu terminology and native accounting label inventory."""
import json,re
from pathlib import Path
assert env.cr.dbname=='accounting_trial'
# Persist only a localized metadata value; source module and account names stay intact.
env.ref('account.menu_finance').with_context(lang='id_ID').write({'name':'Akuntansi'})
models=['account.move','account.payment','account.bank.statement','account.asset.asset','crossovered.budget','res.company','account.account','res.partner','erb.intercompany.rule']
report={};suspicious=[]
for model in models:
    fields=env[model].with_context(lang='id_ID').fields_get(attributes=['string'])
    report[model]={'labels':len(fields),'empty':sum(not f.get('string') for f in fields.values())}
    suspicious += [{'model':model,'field':k,'label':v.get('string')} for k,v in fields.items() if re.match(r'^\d+[.)]\s',v.get('string',''))]
assert not suspicious
translated=env['account.move'].with_context(lang='id_ID').fields_get(['erb_intercompany_source_id'],attributes=['string'])['erb_intercompany_source_id']['string']
assert translated=='Faktur sumber otomatis',translated
receipt={'passed':True,'models':report,'suspicious':suspicious,'accounting_menu':env.ref('account.menu_finance').with_context(lang='id_ID').name,'automatic_source_label':translated,'financial_writes':False}
env.cr.commit();env.registry.clear_cache();env.registry.signal_changes()
p=Path('/var/lib/odoo/.accounting-inputs/label-review.json');p.write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n');p.chmod(0o600)
print('LABEL_REVIEW='+json.dumps(receipt,ensure_ascii=False))
