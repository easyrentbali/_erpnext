"""Verify the existing trial Finance accounts without logging their values."""
import json
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'feature-guides')]
from common import STATE,private_json
from standalone_pdf import load_pdf_credentials,APP_URLS
from owned_browser_cleanup import close_owned


def call(session,*args,input=None):
    proc=subprocess.run(['agent-browser','--session',session,*args,'--json'],input=input,text=True,capture_output=True,timeout=60)
    try:payload=json.loads(proc.stdout)
    except ValueError:raise RuntimeError('Browser response unavailable for task-owned access check') from None
    if proc.returncode or not payload.get('success'):
        raise RuntimeError('Task-owned browser access operation failed')
    return payload['data']


def run():
    credentials=load_pdf_credentials();receipt={}
    for app in APP_URLS:
        session='pdf-access-'+app+'-20261216';profile=session;saved=False
        info=call(session,'session','info');assert not info.get('active'),'Owned session name is already active'
        try:
            login=credentials[app];url=APP_URLS[app]+('/login' if app=='erpnext' else '/web/login')
            call(session,'auth','save',profile,'--url',url,'--username',login['username'],'--password-stdin',
                '--username-selector','#login_email' if app=='erpnext' else 'input[name=login]',
                '--password-selector','#login_password' if app=='erpnext' else 'input[name=password]',
                '--submit-selector','.es-button' if app=='erpnext' else 'button[type=submit]',input=login['password'])
            saved=True;call(session,'auth','login',profile)
            call(session,'wait','--fn',"!!window.frappe?.boot?.user && frappe.session.user!=='Guest'" if app=='erpnext' else "!!document.querySelector('.o_main_navbar')")
            call(session,'snapshot','-i')
            if app=='erpnext':
                result=call(session,'eval','--stdin',input="({user:frappe.session.user,lang:frappe.boot.lang,host:location.hostname})")['result']
                assert result['user']==login['username']
            else:
                result=call(session,'eval','--stdin',input="""(async()=>{const r=await fetch('/web/session/get_session_info',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',method:'call',id:1,params:{}})});const v=(await r.json()).result;return {uid:v.uid,lang:v.user_context.lang,host:location.hostname}})()""")['result']
                assert result['uid']>0
            assert result['host']==app+'-trial.easyrentbali.com'
            receipt[app]={'passed':True,'url':APP_URLS[app],'native_finance_login':True,'lang':result['lang'],'financial_writes':False}
        finally:
            cleanup=close_owned(session)
            if saved:
                call(session,'auth','delete',profile)
                # Vault operations can start a browser-less task daemon.
                cleanup['after_vault_delete']=close_owned(session)
            if app in receipt:receipt[app]['cleanup']=cleanup
    private_json(STATE/'proposal-guides/pdf-access-check.private.json',receipt)
    return receipt


if __name__=='__main__':print(json.dumps({'passed':True,'apps':run()}))
