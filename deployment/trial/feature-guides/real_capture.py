"""Native read-only screenshots of imported real records and labelled drafts."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(Path(__file__).parent)]
from common import STATE,private_json
from pdf_access_check import call
from standalone_pdf import load_pdf_credentials
from owned_browser_cleanup import close_owned
URLS={'erpnext':'https://erpnext-trial.easyrentbali.com','odoo':'https://odoo-trial.easyrentbali.com'}
ACCOUNTS={'coa':'12013','asset-account':'17040','liability-account':'21010','equity-account':'31010','income-account':'41001','expense-account':'51007','cos':'51002','opex':'61001','deposit':'21011','prepayment':'15310','withholding':'23014','depreciation':'71040'}


def run(args):
    state=STATE/'full-gdb-20261218';out=state/'screens';out.mkdir(mode=0o700,exist_ok=True)
    target=state/'real-captures.private.json';result=json.loads(target.read_text()) if target.exists() else {'apps':{},'cleanup':{},'financial_writes':False,'record_source':'native imported GDB + separately labelled unposted illustration'}
    profiles=load_pdf_credentials()
    for app in [args.app] if args.app else URLS:
        session='real-gdb-'+app+'-20261218';assert not call(session,'session','info').get('active'),'Owned session active';saved=False;result['apps'].setdefault(app,{})
        refs=json.loads((state/(app+'-real-refs.json')).read_text());named=json.loads((state/(app+'-named-illustration.json')).read_text())
        try:
            login=profiles[app];base=URLS[app]
            if app=='erpnext':call(session,'open',base+'/full-data')
            call(session,'auth','save',session,'--url',base+('/login' if app=='erpnext' else '/web/login?db=accounting_full_gdb_20261218'),'--username',login['username'],'--password-stdin','--username-selector','#login_email' if app=='erpnext' else 'input[name=login]','--password-selector','#login_password' if app=='erpnext' else 'input[name=password]','--submit-selector','.es-button' if app=='erpnext' else 'button[type=submit]',input=login['password']);saved=True;call(session,'auth','login',session)
            call(session,'wait','--fn',"!!window.frappe?.boot?.user && frappe.session.user!=='Guest'" if app=='erpnext' else "!!document.querySelector('.o_main_navbar')")
            call(session,'snapshot','-i');call(session,'set','viewport','1600','800')
            if app=='erpnext':
                proof=call(session,'eval','--stdin',input="({site:frappe.boot.sitename||frappe.boot.site_name,companies:frappe.boot.easyrent_company_scope?.allowed})")['result']
                assert proof.get('site')=='full-gdb-20261218', 'Wrong ERP database site'
                call(session,'eval','--stdin',input="(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['PT EBM'],posting_company:'PT EBM'}});return true})()")
            else:
                proof=call(session,'eval','--stdin',input="(async()=>{const v=await fetch('/web/session/get_session_info',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',method:'call',params:{},id:1})});return (await v.json()).result})()")['result'];assert proof['db']=='accounting_full_gdb_20261218';call(session,'eval','--stdin',input="document.cookie='cids=1; path=/'");call(session,'reload')
            specs={k:('account',code) for k,code in ACCOUNTS.items()}
            specs.update({'company':('companies',None),'customer':('profile','budi_customer'),'vehicle':('profile','vehicle'),'invoice':('profile','budi'),'invoice-gl':('invoice-gl','budi'),'payment':('profile','budi_payment'),'allocation':('allocation','budi_payment'),'outstanding':('outstanding','partial_invoice'),'charge':('profile','budi'),'audit':('audit','budi'),'bill':('profile','bill'),'refund':('profile','refund'),'accrual':('profile','accrual'),'journal':('profile','accrual'),'internal-sale':('internal','sale'),'internal-bill':('internal','bill'),'draft':('internal','bill'),'overpayment':('profile','budi_payment')})
            for key,model in [('credit','credit'),('void','void'),('po','po'),('period','period'),('vat','vat'),('bank','bank'),('reconciliation','reconciliation')]:specs[key]=('list',model)
            for key,report in [('gl','General Ledger'),('tb','Trial Balance'),('pnl','Profit and Loss Statement'),('bs','Balance Sheet'),('cf','Cash Flow'),('ageing','Accounts Receivable')]:specs[key]=('report',report)
            for key,(kind,detail) in specs.items():
                if args.only and key not in args.only:continue
                if args.resume and result['apps'][app].get(key,{}).get('passed'):continue
                try:
                    if app=='erpnext':
                        if kind=='account':route=['Form','Account',refs['accounts'][detail]]
                        elif kind in ['profile','allocation','outstanding','audit','invoice-gl']:
                            r=refs[detail];route=['Form',r['doctype'],r['name']]
                            if kind=='invoice-gl':route=['query-report','General Ledger',{'company':'PT EBM','from_date':'2026-03-01','to_date':'2026-03-02','voucher_no':r['name'],'group_by':'Group by Voucher (Consolidated)'}]
                        elif kind=='internal':route=['Form','Sales Invoice' if detail=='sale' else 'Purchase Invoice',named['drafts']['Sales Invoice' if detail=='sale' else 'Purchase Invoice']['name']]
                        elif kind=='report':route=['query-report','ERB Multi Company '+detail,{'from_date':'2026-01-01','to_date':'2026-12-31'}]
                        elif kind=='companies':route=['List','Company']
                        else:
                            dt={'credit':'Sales Invoice','void':'Sales Invoice','po':'Purchase Order','period':'Accounting Period','vat':'Sales Taxes and Charges Template','bank':'Bank Transaction','reconciliation':'Bank Transaction'}[detail];route=['List',dt,{'company':'PT EBM',**({'is_return':1} if detail=='credit' else {'docstatus':2} if detail=='void' else {})}]
                        call(session,'eval','--stdin',input='(async()=>{await frappe.set_route(...'+json.dumps(route)+');return true})()')
                        condition='cur_frm?.doc?.name==='+json.dumps(route[2]) if route[0]=='Form' else 'frappe.query_report?.report_name==='+json.dumps(route[1])+' && Array.isArray(frappe.query_report.data) && frappe.query_report.data.length>0 && frappe.query_report.$report?.is(":visible") && !frappe.query_report.$loading?.is(":visible") && !!document.querySelector(".datatable .dt-row") && !document.querySelector(".datatable")?.innerText.includes("Memuat") && !document.querySelector(".report-wrapper")?.innerText.includes("Memuat")' if route[0]=='query-report' else 'cur_list?.doctype==='+json.dumps(route[1])+' && !!cur_list.$result?.get(0)?.isConnected'
                        call(session,'wait','--fn',condition)
                        if route[0]=='query-report':
                            call(session,'eval','--stdin',input="(async()=>{await frappe.query_report.refresh();await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame);return {rows:frappe.query_report.data.length,loading:frappe.query_report.$loading.is(':visible')}})()")
                            call(session,'wait','--fn',"frappe.query_report.$report.is(':visible') && !frappe.query_report.$loading.is(':visible')")
                        if route[0]=='List':
                            filters=[[route[1],k,'=',v] for k,v in (route[2] if len(route)>2 else {}).items()]
                            call(session,'eval','--stdin',input="(async()=>{cur_list.filter_area.clear(false);await cur_list.filter_area.add("+json.dumps(filters)+");await cur_list.refresh();return true})()")
                            call(session,'wait','--fn','!!cur_list.$result?.get(0)?.isConnected')
                        call(session,'eval','--stdin',input="(()=>{document.querySelectorAll('.layout-main-section,.form-page,.page-container,.content,.o_content').forEach(e=>e.scrollTo(0,0));window.scrollTo(0,0);return true})()")
                        if key=='customer':
                            call(session,'eval','--stdin',input="(()=>{const e=[...document.querySelectorAll('.form-tabs a')].find(e=>['Rincian','Details'].includes(e.innerText.trim()));if(e)e.click();return true})()")
                        if kind in ['allocation','outstanding','audit']:
                            selector={'allocation':'[data-fieldname="references"]','outstanding':'[data-fieldname="outstanding_amount"]','audit':'.form-footer'}[kind]
                            call(session,'eval','--stdin',input='(()=>{const e=document.querySelector('+json.dumps(selector)+');if(e)e.scrollIntoView({block:"center",behavior:"instant"});return true})()')
                    else:
                        menus=refs['menus']
                        def action(label=None,model=None,tag=None):
                            found=[m for m in menus if (not label or m['label']==label) and (not model or m['model']==model) and (not tag or m['tag']==tag)]
                            if not found:raise ValueError('Native action missing: '+str((label,model,tag)))
                            return found[0]['action_id']
                        if kind=='account':path='/odoo/action-'+str(action('Chart of Accounts','account.account'))+'/'+str(refs['accounts'][detail])
                        elif kind in ['profile','allocation','outstanding','audit','invoice-gl']:
                            r=refs[detail];label={'res.partner':'Customers','product.template':'Products','account.payment':'Payments','account.move':'Bills' if detail=='bill' else 'Invoices' if detail in ['budi','partial_invoice'] else 'Journal Entries'}[r['model']]
                            path='/odoo/action-'+str(action(label,r['model']))+'/'+str(r['id'])
                        elif kind=='internal':path='/odoo/action-'+str(action('Invoices' if detail=='sale' else 'Bills','account.move'))+'/'+str(named['drafts']['out_invoice' if detail=='sale' else 'in_invoice']['id'])
                        elif kind=='report':
                            label={'Profit and Loss Statement':'Profit and Loss','Accounts Receivable':'Aged Receivable','Cash Flow':'Cash Flow Statement'}.get(detail,detail);path='/odoo/action-'+str(action(label,tag='om_report'))
                        elif kind=='companies':path='/odoo/action-'+str(action(model='res.company'))
                        else:
                            label,model={'credit':('Credit Notes','account.move'),'void':('Journal Entries','account.move'),'po':(None,'ir.module.module'),'period':('Period Closing',None),'vat':('Taxes','account.tax'),'bank':('Bank Statements','account.bank.statement'),'reconciliation':('Bank Reconciliation',None)}[detail]
                            path='/odoo/apps' if detail=='po' else '/odoo/action-'+str(action(label,model,tag='om_report' if detail=='reconciliation' else None))
                        call(session,'eval','--stdin',input="document.cookie='cids="+('1,2' if kind=='companies' else '2' if kind=='internal' and detail=='bill' else '1')+"; path=/'")
                        call(session,'open',base+path)
                        call(session,'wait','--fn',"!!document.querySelector('.o_form_renderer,.o_list_renderer,.o_kanban_renderer,.o_omr_report table') && !document.querySelector('.o_error_dialog')")
                        if kind=='invoice-gl':
                            snapshot=call(session,'snapshot','-i');ref=next(k for k,v in snapshot.get('refs',{}).items() if v.get('role')=='tab' and v.get('name')=='Item Jurnal');call(session,'click','@'+ref);call(session,'wait','--fn',"!!document.querySelector('[name=line_ids] .o_list_renderer')")
                        if kind in ['allocation','outstanding']:
                            selector='[name="amount_residual"]';call(session,'eval','--stdin',input='(()=>{const e=document.querySelector('+json.dumps(selector)+');if(e)e.scrollIntoView({block:"center",behavior:"instant"});return true})()')
                    call(session,'snapshot','-i')
                    info=call(session,'eval','--stdin',input="({url:location.href,text:document.body.innerText,error:!!document.querySelector('.o_error_dialog,.msgprint-dialog.show'),company:window.cur_frm?.doc?.company,lang:window.frappe?.boot?.lang||document.documentElement.lang})")['result']
                    if info['error'] or 'QA Accounting' in info['text'] or 'Synthetic QA' in info['text']:raise ValueError('Incorrect or old QA screen')
                    if kind not in ['list','companies'] and info.get('company') not in [None,'PT EBM','PT AIZE']:raise ValueError('Wrong native company')
                    shot=call(session,'screenshot');file=out/(app+'-'+key+'.png');shutil.copyfile(shot['path'],file);file.chmod(0o600)
                    result['apps'][app][key]={'passed':True,'image':file.name,'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'url':info['url'],'captured_at':datetime.now(timezone.utc).isoformat(),'database':'accounting_full_gdb_20261218','company':info.get('company'),'kind':kind,'lang':info['lang'],'viewport':[1600,800],'visible_text':info['text'],'read_only':True};print(app+'/'+key+' captured',flush=True)
                except Exception as error:
                    result['apps'][app][key]={'passed':False,'error':str(error)[:180]};print(app+'/'+key+' failed: '+str(error)[:180],flush=True)
                private_json(target,result)
        finally:
            cleanup=close_owned(session)
            if saved:call(session,'auth','delete',session);cleanup['after_vault_delete']=close_owned(session)
            result['cleanup'][app]=cleanup;private_json(target,result)
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--app',choices=['erpnext','odoo']);p.add_argument('--only',nargs='+');p.add_argument('--resume',action='store_true');run(p.parse_args())
