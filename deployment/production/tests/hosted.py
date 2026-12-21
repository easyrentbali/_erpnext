"""Read-only hosted dataset/permission/real-document regression on both apps."""
import json,subprocess,os,hashlib,shutil
from pathlib import Path
import sys
PRODUCTION=Path(__file__).resolve().parents[1]
ROOT=PRODUCTION.parent/('accounting-trial'if (PRODUCTION.parent/'accounting-trial').is_dir()else'trial')
sys.path[:0]=[str(ROOT),str(ROOT/'feature-guides'),str(ROOT/'tests')]
from common import STATE,private_json
from standalone_pdf import load_pdf_credentials
from owned_browser_cleanup import close_owned


def call(session,*args,input=None):
 proc=subprocess.run(['agent-browser','--session',session,*args,'--json'],input=input,text=True,capture_output=True,timeout=100,env={**os.environ,'AGENT_BROWSER_DEFAULT_TIMEOUT':'60000'})
 payload=json.loads(proc.stdout)
 if proc.returncode or not payload.get('success'):
  private_json(STATE/'zeabur-production/browser-failure.private.json',{'session':session,'operation':args[0],'error':payload.get('error')})
  for diagnostic in [('snapshot','-i','-c'),('errors',),('get','url')]:
   d=subprocess.run(['agent-browser','--session',session,*diagnostic,'--json'],capture_output=True,text=True,timeout=30)
   log=STATE/('zeabur-production/'+session+'-'+diagnostic[0]+'.private.json');log.write_text(d.stdout);log.chmod(0o600)
  raise RuntimeError('Hosted browser operation failed;inspect private failure receipt')
 return payload['data']


def run():
 state=STATE/'full-gdb-20261218';cases=[];cleanup={};credentials=load_pdf_credentials()
 for app in ['erpnext','odoo']:
  session='zb-accept-'+app+'-20261221';saved=False;base='https://'+app+'.intra.easyrentbali.com';login=credentials[app]
  assert not call(session,'session','info').get('active')
  try:
   refs=json.loads((state/(app+'-real-refs.json')).read_text());archive=json.loads((state/(app+'-archive-receipt.json')).read_text());named=json.loads((state/(app+'-named-illustration.json')).read_text())
   call(session,'open',base+'/')
   if app=='odoo':assert 'db=accounting_full_gdb_20261218' in call(session,'get','url')['url']
   call(session,'auth','save',session,'--url',base+('/login' if app=='erpnext' else '/web/login?db=accounting_full_gdb_20261218'),'--username',login['username'],'--password-stdin','--username-selector','#login_email' if app=='erpnext' else 'input[name=login]','--password-selector','#login_password' if app=='erpnext' else 'input[name=password]','--submit-selector','.es-button' if app=='erpnext' else 'button[type=submit]',input=login['password']);saved=True
   call(session,'auth','login',session);call(session,'wait','--fn',"window.frappe?.session?.user!=='Guest' && !!window.frappe?.boot?.user && typeof frappe.call==='function'" if app=='erpnext' else "!!document.querySelector('.o_main_navbar')");call(session,'snapshot','-i')
   def evaluate(script):return call(session,'eval','--stdin',input=script)['result']
   if app=='erpnext':
    proof=evaluate("({site:frappe.boot.sitename,lang:frappe.boot.lang})");assert proof['site']=='full-gdb-20261218' and proof['lang']=='id'
    invoice=refs['budi'];r=evaluate("(async()=>{const r=await frappe.call({method:'frappe.client.get',args:{doctype:'Sales Invoice',name:"+json.dumps(invoice['name'])+"}});let d=r.message;return {party:d.customer,reference:d.custom_gdb_reference,total:d.grand_total,residual:d.outstanding_amount,state:d.docstatus,item:d.items[0].description}})()")
    assert r['party']=='BUDI' and r['reference'].replace(' ','')=='PI27900' and r['total']==360000 and r['residual']==0 and r['state']==1 and 'AVANZA' in r['item']
    cases.append({'name':app+' real BUDI/Avanza invoice and allocation','status':'passed'})
    for dt,d in named['drafts'].items():
     r=evaluate("(async()=>{const r=await frappe.call({method:'frappe.client.get',args:{doctype:"+json.dumps(dt)+",name:"+json.dumps(d['name'])+"}});return {state:r.message.docstatus,company:r.message.company}})()")
     assert r['state']==0 and r['company'] in ['PT EBM','PT AIZE']
    # Native protected API must deny Finance; no archive body returned.
    denied=evaluate("(async()=>{const r=await fetch('/api/resource/GDB%20Source%20Archive',{headers:{'Accept':'application/json'}});return {status:r.status}})()")
    assert denied['status'] in [403,404];cases.append({'name':app+' Finance cannot list sensitive source archive','status':'passed'})
    file_denied=evaluate("(async()=>{const r=await fetch('/private/files/ABC.jsonl.gz');return {status:r.status}})()")
    assert file_denied['status'] in [403,404];cases.append({'name':app+' Finance denied private source attachment','status':'passed'})
   else:
    proof=evaluate("(async()=>{let r=await fetch('/web/session/get_session_info',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',method:'call',params:{},id:1})});let d=(await r.json()).result;return {db:d.db,lang:d.user_context.lang}})()")
    assert proof['db']=='accounting_full_gdb_20261218' and proof['lang']=='id_ID'
    def rpc(model,method,args):
     return evaluate("(async()=>{let r=await fetch('/web/dataset/call_kw/"+model+'/'+method+"',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify("+json.dumps({'jsonrpc':'2.0','method':'call','params':{'model':model,'method':method,'args':args,'kwargs':{'context':{'allowed_company_ids':[1,2]}}},'id':1})+")});let d=await r.json();return {error:!!d.error,result:d.result}})()")
    r=rpc('account.move','read',[[refs['budi']['id']],['state','partner_id','amount_total','amount_residual','x_gdb_reference']]);assert not r['error'];r=r['result'][0]
    assert r['partner_id'][1]=='BUDI' and r['state']=='posted' and r['amount_total']==360000 and r['amount_residual']==0 and r['x_gdb_reference'].replace(' ','')=='PI27900';cases.append({'name':app+' real BUDI invoice and allocation','status':'passed'})
    for d in named['drafts'].values():
     r=rpc('account.move','read',[[d['id']],['state','amount_total']]);assert not r['error'] and r['result'][0]['state']=='draft' and r['result'][0]['amount_total']==250000
    denied=rpc('ir.config_parameter','search_read',[[['key','=like','gdb.full.%']]]);assert denied['error'];cases.append({'name':app+' Finance cannot read sensitive source archive metadata','status':'passed'})
    record=next(iter(archive['relations'].values()));denied=evaluate("(async()=>{let r=await fetch('/web/content/"+str(record['attachment_id'])+"?download=true');return {status:r.status}})()")
    assert denied['status'] in [403,404];cases.append({'name':app+' Finance denied raw source attachment','status':'passed'})
   cases += [{'name':app+' correct new database and Indonesian preference','status':'passed'},{'name':app+' internal illustrations remain unposted','status':'passed'}]
   # Verify the rendered real invoice, beyond API readback.
   if app=='erpnext':
    evaluate("(async()=>{await frappe.set_route('Form','Sales Invoice',"+json.dumps(refs['budi']['name'])+");return true})()")
    call(session,'wait','--fn','window.cur_frm?.doc?.name==='+json.dumps(refs['budi']['name']))
   else:
    action=next(m['action_id']for m in refs['menus']if m['label']=='Invoices'and m['model']=='account.move')
    call(session,'open',base+'/odoo/action-'+str(action)+'/'+str(refs['budi']['id']))
    call(session,'wait','--fn',"!!document.querySelector('.o_form_renderer') && !document.querySelector('.o_error_dialog')")
   call(session,'snapshot','-i')
   screen=call(session,'screenshot');target=STATE/('zeabur-production/'+app+'-budi-invoice.private.png');shutil.copyfile(screen['path'],target);target.chmod(0o600)
   cases.append({'name':app+' rendered BUDI invoice','status':'passed'})
   # Native dataset selection must retain original Finance login too.
   if app=='erpnext':call(session,'open',base+'/original-trial')
   else:call(session,'open',base+'/original-trial')
   call(session,'auth','save',session,'--url',base+('/login' if app=='erpnext' else '/web/login?db=accounting_trial'),'--username',login['username'],'--password-stdin','--username-selector','#login_email' if app=='erpnext' else 'input[name=login]','--password-selector','#login_password' if app=='erpnext' else 'input[name=password]','--submit-selector','.es-button' if app=='erpnext' else 'button[type=submit]',input=login['password'])
   call(session,'auth','login',session);call(session,'wait','--fn',"!!window.frappe?.boot?.user && frappe.session.user!=='Guest' && typeof frappe.call==='function'" if app=='erpnext' else "!!document.querySelector('.o_main_navbar')");call(session,'snapshot','-i')
   if app=='erpnext':assert evaluate("frappe.boot.sitename")=='erpnext-trial.easyrentbali.com'
   else:
    old=evaluate("(async()=>{let r=await fetch('/web/session/get_session_info',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',method:'call',params:{},id:1})});return (await r.json()).result.db})()");assert old=='accounting_trial'
   call(session,'reload');call(session,'wait','--fn',"typeof window.frappe?.call==='function'" if app=='erpnext'else"!!document.querySelector('.o_main_navbar')")
   cases.append({'name':app+' original dataset login and reload preserved','status':'passed'})
   private_json(STATE/'zeabur-production/hosted-partial.private.json',{'cases':cases,'completed_app':app})
  finally:
   cleanup[app]=close_owned(session)
   if saved:call(session,'auth','delete',session);cleanup[app]['after_vault_delete']=close_owned(session)
 result={'passed':True,'cases':cases,'financial_writes':False,'cleanup':cleanup,'new_database':'accounting_full_gdb_20261218'};private_json(STATE/'zeabur-production/hosted-acceptance.private.json',result);return result


if __name__=='__main__':print(json.dumps(run()))
