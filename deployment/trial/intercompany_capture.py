"""Capture existing synthetic intercompany documents; never creates a form."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
from common import STATE, private_json
from hosted_acceptance import browser, evaluate, SESSIONS


def run(stage, erp_session, odoo_session, automatic=False):
    SESSIONS.update(erpnext=erp_session, odoo=odoo_session)
    out = STATE / 'proposal-guides'
    path = out / 'captures.private.json'
    manifest = json.loads(path.read_text())
    for app in ['erpnext', 'odoo']:
        container = 'accounting-erpnext-backend-1' if app == 'erpnext' else 'accounting-odoo-app-1'
        private_path = '/home/frappe/frappe-bench/sites/.accounting-inputs/intercompany-vehicle.json' if app == 'erpnext' else '/var/lib/odoo/.accounting-inputs/intercompany-vehicle.json'
        if automatic: private_path=private_path.replace('intercompany-vehicle.json','intercompany-auto.json')
        result = subprocess.run([str(ROOT / 'bin/docker'), 'exec', container, 'cat', private_path], capture_output=True, text=True, check=True)
        receipt = json.loads(result.stdout)
        phase = receipt if automatic else receipt['phases']['draft' if stage == 'draft' else 'posted']
        if automatic and stage=='draft':
            ui=json.loads((STATE/'intercompany-auto-ui.private.json').read_text())['apps'][app]
            phase={'invoice':ui['source']['name'],'bill':ui['source']['bill']} if app=='erpnext' else {'invoice_id':ui['source_id'],'bill_id':ui['source']['erb_intercompany_counterpart_id'][0]}

        docs = [('intercompany-invoice', 'invoice', 'B posted vehicle-hire invoice to A'), ('intercompany-draft', 'bill', 'A draft vehicle-hire bill — no posted ledger entries')] if stage == 'draft' else [('intercompany-posted', 'bill', 'A approved vehicle-hire bill — expense and payable posted')]
        if automatic:
            docs=[(key.replace('intercompany-','intercompany-auto-'),kind,('Pending draft demo: B source invoice' if kind=='invoice' else 'Pending A draft, created automatically from B invoice') if stage=='draft' else 'Approved QA example: A expense and payable posted') for key,kind,title in docs]
        browser(app, 'set', 'viewport', '1600', '1000')
        if app == 'erpnext':
            evaluate(app, "(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['QA Accounting A','QA Accounting B'],posting_company:'QA Accounting B'}});await easyrentCompanyScope.load();return true})()")
        else:
            evaluate(app, "document.cookie='cids=3-2; path=/'")
            browser(app, 'reload')
            browser(app, 'wait', '--fn', '!!odoo.__WOWL_DEBUG__?.root?.env?.services?.action')
        for key, kind, title in docs:
            if app == 'erpnext':
                dt = 'Sales Invoice' if kind == 'invoice' else 'Purchase Invoice'
                name = phase[kind]
                evaluate(app, '(async()=>{await frappe.set_route("Form",'+json.dumps(dt)+','+json.dumps(name)+');return true})()')
                browser(app, 'wait', '--fn', 'window.cur_frm?.doc?.name==='+json.dumps(name)+' && !document.querySelector(".freeze.show")')
                check = evaluate(app, '({name:cur_frm.doc.name,company:cur_frm.doc.company,amount:cur_frm.doc.grand_total,state:cur_frm.doc.docstatus,reference:cur_frm.doc.inter_company_invoice_reference})')
                assert check['company'] == ('QA Accounting B' if kind == 'invoice' else 'QA Accounting A') and check['amount'] == 1000000
                assert check['state'] == (0 if key.endswith('-draft') else 1)
                if kind == 'bill': assert check['reference'] == phase['invoice']
                breadcrumb = 'Accounts → '+dt+' → '+name
            else:
                identity = phase[kind + '_id']
                evaluate(app, "document.cookie='cids="+('3-2' if kind=='invoice' else '2-3')+"; path=/'")
                browser(app, 'open', 'https://odoo-trial.easyrentbali.com/odoo/action-'+('251' if kind=='invoice' else '254')+'/'+str(identity))
                partner = 'QA Accounting A' if kind=='invoice' else 'QA Accounting B'
                browser(app, 'wait', '--fn', "!!document.querySelector('.o_form_view') && /1,000,000/.test(document.querySelector('.o_form_view').innerText) && !document.querySelector('.o_error_dialog')")
                check = evaluate(app, "({text:document.querySelector('.o_form_view').innerText,partner:document.querySelector('.o_field_widget[name=partner_id] input')?.value || document.querySelector('.o_field_widget[name=partner_id]')?.innerText,url:location.href})")
                assert '1,000,000' in check['text'] and partner in check['partner']
                assert ('Draft' if key.endswith('-draft') else 'Posted') in check['text']
                breadcrumb = 'Accounting → '+('Customers → Invoices' if kind == 'invoice' else 'Vendors → Bills')+' → record '+str(identity)
            browser(app, 'snapshot', '-i')
            evaluate(app, 'window.scrollTo(0,0)')
            text = evaluate(app, 'document.body.innerText')
            assert 'Zahir Trial - PT EASY RENT BALI MOBILINDO' not in text, 'Source context appeared'
            target = out / 'screens' / (app+'-'+key+'.png')
            browser(app, 'screenshot', str(target));target.chmod(0o600)
            manifest[app][key] = {'passed': True, 'title': title, 'breadcrumb': breadcrumb, 'url':evaluate(app,'location.href'),
                'captured_at':datetime.now(timezone.utc).isoformat(),'image':target.name,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                'data': ('Synthetic QA only. Posting B invoice automatically persisted this linked A draft; no second bill entry. Finance approval is separate.' if automatic else 'Synthetic QA only. ERP counterpart uses an explicit native action; Odoo counterpart was entered separately. Neither auto-creates it on invoice posting.')}
            private_json(path,manifest)
            print(app,key,'captured',flush=True)


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('--automatic',action='store_true');p.add_argument('--stage',choices=['draft','posted'],required=True)
    p.add_argument('--erp-session',required=True);p.add_argument('--odoo-session',required=True);args=p.parse_args()
    run(args.stage,args.erp_session,args.odoo_session,args.automatic)
