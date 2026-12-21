"""Capture read-only native contexts for the paired glossary edition."""
import argparse
import fcntl
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys
from urllib.parse import quote

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(Path(__file__).parent)]
from common import STATE,private_json
from pdf_access_check import call
from standalone_pdf import APP_URLS,load_pdf_credentials
from owned_browser_cleanup import close_owned


def definitions(app):
    erp={
        'coa':('Account','QA Bank - QAA'),
        'asset-account':('Account','QA Fixed Assets - QAA'),
        'liability-account':('Account','Creditors - QAA'),
        'equity-account':('Account','Capital Stock - QAA'),
        'income-account':('Account','Interest on Fixed Deposits - QAA'),
        'expense-account':('Account','QA Intercompany Vehicle Rental Expense - QAA'),
        'cos':('Account','Cost of Goods Sold - QAA'),
        'opex':('Account','Administrative Expenses - QAA'),
        'deposit':('Account','Customer Advances - QAA'),
        'prepayment':('Account','Prepaid Expenses - QAA'),
        'withholding':('Account','Duties and Taxes - QAA'),
        'invoice':('Sales Invoice','ACC-SINV-2026-00788'),
        'credit':('Sales Invoice','ACC-SINV-2026-00787'),
        'bill':('Purchase Invoice','ACC-PINV-2026-00142'),
        'draft':('Purchase Invoice','ACC-PINV-2026-00141'),
        'payment':('Payment Entry','ACC-PAY-2026-00358'),
        'depreciation':('Asset','ACC-ASS-2026-00001'),
        'journal':('Journal Entry','ACC-JV-2026-01249'),
        'period':('Accounting Period','QA Closed June - QAA'),
        'vat':('Sales Taxes and Charges Template','Sales Tax - QAA'),
    }
    if app=='erpnext':
        rows={k:{'form':list(v)} for k,v in erp.items()}
        rows['allocation']={'form':list(erp['payment']),'scroll':'[data-fieldname="references"]'}
        rows['outstanding']={'form':list(erp['invoice']),'scroll':'[data-fieldname="outstanding_amount"]'}
        rows['charge']={'form':list(erp['invoice']),'scroll':'[data-fieldname="items"]'}
        rows['audit']={'form':list(erp['invoice']),'scroll':'.form-footer'}
        rows['overpayment']={'form':list(erp['payment']),'scroll':'[data-fieldname="unallocated_amount"]'}
        rows['refund']={'list':'Payment Entry','filter':{'payment_type':'Pay'}}
        rows['void']={'list':'Sales Invoice','filter':{'docstatus':2}}
        rows['po']={'list':'Purchase Order'}
        rows['bank']={'list':'Bank Transaction'}
        rows['reconciliation']={'route':['Form','Bank Transaction','ACC-BTN-2026-00001']}
        rows['withholding-category']={'list':'Tax Withholding Category'}
        for key,name in [('gl','General Ledger'),('tb','Trial Balance'),('pnl','Profit and Loss Statement'),('bs','Balance Sheet'),('cf','Cash Flow'),('ageing','Accounts Receivable')]:
            rows[key]={'report':'ERB Multi Company '+name}
        return rows
    ids={'coa':559,'asset-account':564,'liability-account':561,'equity-account':109,
         'income-account':562,'expense-account':568,'cos':121,'opex':125,'deposit':106,
         'prepayment':61,'withholding':87}
    rows={k:{'path':'/odoo/action-264/'+str(v)} for k,v in ids.items()}
    rows.update({
        'invoice':{'path':'/odoo/action-251/2534'},
        'outstanding':{'path':'/odoo/action-251/2534','scroll':'[name="amount_residual"]'},
        'charge':{'path':'/odoo/action-251/2534'},
        'credit':{'path':'/odoo/action-252/2525'},
        'bill':{'path':'/odoo/action-254/2556'},
        'draft':{'path':'/odoo/action-254/2549'},
        'payment':{'path':'/odoo/action-226/358'},
        'allocation':{'path':'/odoo/action-251/2534','scroll':'[name="invoice_payments_widget"]'},
        'audit':{'path':'/odoo/action-251/2534'},
        'journal':{'path':'/odoo/action-248/2531'},
        'depreciation':{'path':'/odoo/action-335/3'},
        'period':{'path':'/odoo/action-370'},
        'vat':{'path':'/odoo/action-272/60'},
        'bank':{'path':'/odoo/action-268'},
        'reconciliation':{'path':'/odoo/action-396','report':True},
        'po':{'path':'/odoo/apps'},
        'withholding-category':{'path':'/odoo/taxes'},
        'overpayment':{'path':'/odoo/action-226/358'},
        'refund':{'path':'/odoo/action-227'},
        'void':{'path':'/odoo/action-248'},
    })
    for key,action in [('gl',392),('tb',391),('pnl',386),('bs',385),('cf',387),('ageing',399)]:
        rows[key]={'path':'/odoo/action-'+str(action),'report':True}
    return rows


def capture(args):
    out=STATE/'proposal-guides';manifest=out/'context-captures.private.json'
    result=json.loads(manifest.read_text()) if manifest.exists() else {'financial_writes':False,'apps':{},'cleanup':{}}
    credentials=load_pdf_credentials()
    for app in [args.app] if args.app else APP_URLS:
        session='contextual-glossary-'+app+'-20261217';saved=False
        assert not call(session,'session','info').get('active'),'Owned session is active'
        result['apps'].setdefault(app,{})
        try:
            login=credentials[app];url=APP_URLS[app]
            call(session,'auth','save',session,'--url',url+('/login' if app=='erpnext' else '/web/login'),
                 '--username',login['username'],'--password-stdin',
                 '--username-selector','#login_email' if app=='erpnext' else 'input[name=login]',
                 '--password-selector','#login_password' if app=='erpnext' else 'input[name=password]',
                 '--submit-selector','.es-button' if app=='erpnext' else 'button[type=submit]',input=login['password'])
            saved=True;call(session,'auth','login',session)
            call(session,'wait','--fn',"!!window.frappe?.boot?.user && frappe.session.user!=='Guest'" if app=='erpnext' else "!!document.querySelector('.o_main_navbar')")
            call(session,'snapshot','-i');call(session,'set','viewport','1600','800')
            if app=='erpnext':
                call(session,'eval','--stdin',input="(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['QA Accounting A'],posting_company:'QA Accounting A'}});return true})()")
            else:
                call(session,'eval','--stdin',input="document.cookie='cids=2; path=/'");call(session,'reload')
            for key,spec in definitions(app).items():
                if args.only and key not in args.only:continue
                if args.resume and result['apps'][app].get(key,{}).get('passed'):continue
                try:
                    if app=='erpnext':
                        route=spec.get('route') or (['Form',*spec['form']] if 'form' in spec else ['List',spec['list'],spec.get('filter',{})] if 'list' in spec else ['query-report',spec['report'],{'from_date':'2026-07-01','to_date':'2026-07-31'}])
                        call(session,'eval','--stdin',input='(async()=>{await frappe.set_route(...'+json.dumps(route)+');return true})()')
                        condition=('cur_frm?.doctype==='+json.dumps(spec['form'][0])+' && cur_frm.doc.name==='+json.dumps(spec['form'][1])+' && !cur_frm.is_dirty()' if 'form' in spec else 'frappe.query_report?.report_name==='+json.dumps(spec['report'])+' && Array.isArray(frappe.query_report.data)' if 'report' in spec else 'cur_list?.doctype==='+json.dumps(spec['list'])+' && !!cur_list.$result?.get(0)?.isConnected' if 'list' in spec else 'cur_frm?.doc?.name==="ACC-BTN-2026-00001"')
                    else:
                        call(session,'open',url+spec['path'])
                        condition="!!document.querySelector('.o_omr_report table')" if spec.get('report') else "!!document.querySelector('.o_list_renderer,.o_form_renderer,.o_kanban_renderer,.o_reconciliation')"
                    call(session,'wait','--fn',condition)
                    call(session,'snapshot','-i')
                    if spec.get('scroll'):
                        call(session,'eval','--stdin',input='(()=>{const e=document.querySelector('+json.dumps(spec['scroll'])+');if(!e)throw new Error("Context field missing");e.scrollIntoView({block:"center",behavior:"instant"});return true})()')
                        call(session,'wait','--fn','(()=>{const r=document.querySelector('+json.dumps(spec['scroll'])+').getBoundingClientRect();return r.top>=0 && r.top<innerHeight})()')
                    info=call(session,'eval','--stdin',input="({url:location.href,text:document.body.innerText,lang:window.frappe?.boot?.lang||document.documentElement.lang,error:!!document.querySelector('.o_error_dialog,.msgprint-dialog.show'),name:window.cur_frm?.doc?.name,version:window.frappe?.boot?.versions?.easyrent_multicompany})")['result']
                    assert not info['error'],'Native screen error'
                    assert 'Zahir Trial - PT EASY RENT BALI MOBILINDO' not in info['text'],'Non-QA context visible'
                    if app=='odoo':assert call(session,'eval','--stdin',input="document.cookie.split('; ').find(x=>x.startsWith('cids='))")['result']=='cids=2'
                    shot=call(session,'screenshot');target=out/'screens'/(app+'-context-'+key+'.png')
                    shutil.copyfile(shot['path'],target);target.chmod(0o600)
                    result['apps'][app][key]={'passed':True,'image':target.name,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'url':info['url'],'captured_at':datetime.now(timezone.utc).isoformat(),'lang':info['lang'],'qa_company':'QA Accounting A','read_only':True,'viewport':[1600,800],'visible_text':info['text'],'native_document':info.get('name'),'version':info.get('version')}
                    print(app+'/'+key+' captured',flush=True)
                except Exception as error:
                    result['apps'][app][key]={'passed':False,'error':str(error)[:150]};print(app+'/'+key+' failed: '+str(error)[:150],flush=True)
                private_json(manifest,result)
        finally:
            cleanup=close_owned(session)
            if saved:call(session,'auth','delete',session);cleanup['after_vault_delete']=close_owned(session)
            result['cleanup'][app]=cleanup;private_json(manifest,result)
    return result


def run(args):
    # One writer for this task's shared manifest; separate browser sessions
    # alone do not isolate file outputs.
    lock=STATE/'proposal-guides/context-capture.lock'
    with lock.open('a') as handle:
        try:
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('A context capture owns this manifest; serialize capture runs') from None
        return capture(args)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--app',choices=['erpnext','odoo']);parser.add_argument('--only',nargs='+');parser.add_argument('--resume',action='store_true');run(parser.parse_args())
