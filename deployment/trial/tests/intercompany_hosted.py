"""Finance UI posting of QA-only invoices; exact-operation readback before retry."""
import json
from pathlib import Path
import subprocess
from hosted_acceptance import browser,evaluate
from common import STATE,private_json

ROOT=Path(__file__).resolve().parents[1]
KEY='QA-AUTO-UI-20261216-B-A-001'


def prepare():
    scripts={
    'erpnext': '''import frappe,json
frappe.init(site='erpnext-trial.easyrentbali.com',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
k='QA:AUTO-UI-20261216-B-A-001'
n=frappe.db.get_value('Sales Invoice',{'custom_zahir_source_id':k})
if n:d=frappe.get_doc('Sales Invoice',n)
else:
 d=frappe.copy_doc(frappe.get_doc('Sales Invoice','ACC-SINV-2026-00790'));assert d.company=='QA Accounting B'
 d.custom_zahir_source_id=k;d.inter_company_invoice_reference=None;d.custom_erb_ic_counterpart=None;d.remarks=k+' | Hosted Finance single-input acceptance';d.insert();frappe.db.commit()
print('UI_INPUT='+json.dumps({'name':d.name,'state':d.docstatus}))
frappe.destroy()
''',
    'odoo': '''import json
assert env.cr.dbname=='accounting_trial'
env=env(context={**env.context,'allowed_company_ids':[2,3],'tracking_disable':True,'mail_notrack':True,'mail_create_nolog':True})
k='QA-AUTO-UI-20261216-B-A-001'
d=env['account.move'].search([('company_id','=',3),('ref','=',k),('move_type','=','out_invoice')]);assert len(d)<=1
if not d:
 t=env['account.move'].browse(2544);assert t.company_id.name=='QA Accounting B'
 d=t.copy({'ref':k,'invoice_origin':False});env.cr.commit()
print('UI_INPUT='+json.dumps({'id':d.id,'state':d.state}))
'''}
    output={}
    for app,script in scripts.items():
        command=[str(ROOT/'bin/docker'),'exec','-i','accounting-'+app+('-backend-1' if app=='erpnext' else '-app-1')]
        command+=['/home/frappe/frappe-bench/env/bin/python','-'] if app=='erpnext' else ['odoo','shell','--no-http','-d','accounting_trial']
        r=subprocess.run(command,input=script,text=True,capture_output=True,check=True,timeout=45)
        output[app]=json.loads(r.stdout.split('UI_INPUT=',1)[1].splitlines()[0])
    private_json(STATE/'intercompany-auto-ui-inputs.private.json',output)
    return output


def odoo_read(identity,fields):
    return evaluate('odoo',"""(async()=>{const r=await fetch('/web/dataset/call_kw/account.move/read',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',method:'call',id:1,params:{model:'account.move',method:'read',args:[[%s],%s],kwargs:{context:{allowed_company_ids:[3,2]}}}})});const d=await r.json();if(d.error)throw Error(d.error.data?.message||'Read failed');return d.result[0]})()"""%(identity,json.dumps(fields)))


def run():
    previous_path=STATE/'intercompany-auto-ui.private.json'
    previous=json.loads(previous_path.read_text()) if previous_path.exists() else {}
    inputs=prepare();receipt={'passed':False,'apps':{},'data':'QA only; native Finance logins; one source form posted per app'}
    name=inputs['erpnext']['name']
    browser('erpnext','open','https://erpnext-trial.easyrentbali.com/desk/accounts/sales-invoice/'+name)
    browser('erpnext','wait','--fn','window.cur_frm?.doc?.name==='+json.dumps(name))
    assert evaluate('erpnext',"frappe.session.user==='internal@team.easyrentbali.com' && cur_frm.doc.company==='QA Accounting B' && cur_frm.doc.grand_total===1000000")
    before=evaluate('erpnext','cur_frm.doc.docstatus')
    if before==0:
        assert not evaluate('erpnext','cur_frm.doc.custom_erb_ic_counterpart')
        snapshot=browser('erpnext','snapshot','-i')
        submit_label=evaluate('erpnext',"__('Submit')")
        ref=next(k for k,v in snapshot['refs'].items() if v.get('role')=='button' and v.get('name')==submit_label)
        browser('erpnext','click','@'+ref)
        browser('erpnext','wait','--fn',"cur_frm.doc.docstatus===1 || !!document.querySelector('.modal.show')")
        if evaluate('erpnext',"!!document.querySelector('.modal.show')"):
            snapshot=browser('erpnext','snapshot','-i')
            yes_label=evaluate('erpnext',"__('Yes')")
            confirm=next(k for k,v in snapshot['refs'].items() if v.get('role')=='button' and v.get('name')==yes_label)
            browser('erpnext','click','@'+confirm)
        browser('erpnext','wait','--fn','cur_frm.doc.docstatus===1 && !!cur_frm.doc.custom_erb_ic_counterpart')
    source=evaluate('erpnext','({company:cur_frm.doc.company,name:cur_frm.doc.name,bill:cur_frm.doc.custom_erb_ic_counterpart,state:cur_frm.doc.docstatus})')
    bill=evaluate('erpnext',"(async()=>{let r=await frappe.db.get_value('Purchase Invoice',"+json.dumps(source['bill'])+",['company','grand_total','docstatus','custom_erb_ic_source']);return r.message})()")
    assert source['state']==1 and bill['company']=='QA Accounting A' and bill['grand_total']==1000000 and bill['custom_erb_ic_source']==name and bill['docstatus']==0
    assert evaluate('erpnext',"!!document.querySelector('[data-fieldname=custom_erb_ic_counterpart]')")
    receipt['apps']['erpnext']={'passed':True,'source':source,'draft':bill,'source_submit_clicked':before==0 or previous.get('apps',{}).get('erpnext',{}).get('source_submit_clicked',False),'reused_existing_operation':before==1}
    private_json(STATE/'intercompany-auto-ui.private.json',receipt)
    identity=inputs['odoo']['id']
    browser('odoo','open','https://odoo-trial.easyrentbali.com/odoo/accounting')
    browser('odoo','wait','--fn','!!document.querySelector(".o_main_navbar")')
    evaluate('odoo',"document.cookie='cids=3-2; path=/'")
    browser('odoo','open','https://odoo-trial.easyrentbali.com/odoo/account.move/'+str(identity))
    browser('odoo','wait','--fn','!!document.querySelector(".o_form_view") && /1,000,000/.test(document.querySelector(".o_form_view").innerText)')
    session=evaluate('odoo',"(async()=>{const r=await fetch('/web/session/get_session_info',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',method:'call',id:1,params:{}})});return (await r.json()).result})()")
    assert session['username']=='finance.operator@team.easyrentbali.com'
    source=odoo_read(identity,['state','company_id','amount_total','erb_intercompany_counterpart_id'])
    assert source['company_id'][0]==3 and source['amount_total']==1000000
    before=source['state']
    if before=='draft':
        assert not source['erb_intercompany_counterpart_id']
        snapshot=browser('odoo','snapshot','-i')
        ref=next(k for k,v in snapshot['refs'].items() if v.get('role')=='button' and v.get('name') in ['Confirm','Post','Konfirmasi','Catat'])
        browser('odoo','click','@'+ref)
        browser('odoo','wait','--fn',"['Posted','Terekam'].includes(document.querySelector('.o_statusbar_status .o_arrow_button_current')?.textContent.trim())")
    source=odoo_read(identity,['state','company_id','amount_total','erb_intercompany_counterpart_id'])
    assert source['state']=='posted' and source['erb_intercompany_counterpart_id']
    bill=odoo_read(source['erb_intercompany_counterpart_id'][0],['state','company_id','amount_total','erb_intercompany_source_id'])
    assert bill['state']=='draft' and bill['company_id'][0]==2 and bill['amount_total']==1000000 and bill['erb_intercompany_source_id'][0]==identity
    assert evaluate('odoo',"!!document.querySelector('.o_field_widget[name=erb_intercompany_counterpart_id]')")
    receipt['apps']['odoo']={'passed':True,'source_id':identity,'source':source,'draft':bill,'source_confirm_clicked':before=='draft' or previous.get('apps',{}).get('odoo',{}).get('source_confirm_clicked',False),'reused_existing_operation':before=='posted','native_finance_user':session['username']}
    receipt['passed']=True;private_json(STATE/'intercompany-auto-ui.private.json',receipt)
    print(json.dumps(receipt))


if __name__=='__main__':run()
