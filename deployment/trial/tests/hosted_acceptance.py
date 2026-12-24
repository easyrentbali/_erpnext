"""Hosted regression for prepared, authenticated, task-owned browser sessions.

No development server, financial posting, inference or email is started here.
Run through acceptance.e2e.ts after the documented native browser sign-ins.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import STATE, private_json

SESSIONS = {
    'erpnext': os.environ.get('ACCOUNTING_ERP_SESSION', 'accounting-erpnext-20261209'),
    'odoo': os.environ.get('ACCOUNTING_ODOO_SESSION', 'accounting-odoo-20261209'),
    'itsaplan': os.environ.get('ACCOUNTING_PLAN_SESSION', 'accounting-trial-20261209'),
    'anonymous': 'accounting-boundary-20261209',
}


def browser(app, *args, script=None):
    command = ['agent-browser', '--session', SESSIONS[app], *args, '--json']
    result = subprocess.run(command, input=script, capture_output=True, text=True, timeout=50)
    try: data = json.loads(result.stdout)
    except ValueError: raise AssertionError('Browser returned no structured response') from None
    if not data.get('success'):
        raise AssertionError('Browser operation failed: ' + str(data.get('error', 'unknown'))[:220])
    return data['data']


def evaluate(app, script):
    return browser(app, 'eval', '--stdin', script=script)['result']


def run():
    receipt = {'checked_at': datetime.now(timezone.utc).isoformat(), 'cases': {}}
    def check(name, fn):
        try:
            receipt['cases'][name] = {'passed': True, 'result': fn()}
        except Exception as error:
            receipt['cases'][name] = {'passed': False, 'error': str(error)[:300]}
        private_json(STATE / 'hosted-acceptance.private.json', receipt)

    def boundaries():
        results = []
        for app in ['erpnext', 'odoo', 'itsaplan']:
            browser('anonymous', 'open', 'https://' + app + '-trial.easyrentbali.com')
            browser('anonymous', 'snapshot', '-i')
            result = evaluate('anonymous', "({accessLogin:location.hostname.endsWith('.cloudflareaccess.com') || /Cloudflare Access|Get a login code|Send me a code/.test(document.body.innerText),emailInput:!!document.querySelector('input[type=email]')})")
            assert not result['accessLogin']
            native = evaluate('anonymous', "({password:!!document.querySelector('input[type=password]'),host:location.hostname})")
            assert native['password'] and native['host'] == app + '-trial.easyrentbali.com'
            results.append({'app': app, 'native_login_without_access': True})
        browser('anonymous', 'close')
        return results

    def names(doctype, name):
        evaluate('erpnext', f"(async()=>{{await frappe.set_route('Form',{json.dumps(doctype)},{json.dumps(name)});return true}})()")
        browser('erpnext', 'wait', '--fn', f"window.cur_frm?.doc?.name==={json.dumps(name)} && !!document.querySelector('.grid-body [data-fieldname=item_name]')")
        result = evaluate('erpnext', """(()=>{const wrapper=cur_frm.fields_dict.items.grid.wrapper;const root=wrapper[0]||wrapper;const cells=[...root.querySelectorAll('.grid-body [data-fieldname=item_name] .static-area')];return {doctype:cur_frm.doctype,visible:cells.length,expected:cur_frm.doc.items.length,exact:cells.every((cell,index)=>cell.textContent.trim()===cur_frm.doc.items[index].item_name),wrap:cells.length?getComputedStyle(cells[0]).whiteSpace:null}})()""")
        assert result['exact'] and result['visible'] == result['expected'] and result['wrap'] == 'normal'
        return result

    def reports():
        evaluate('erpnext', "(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['QA Accounting A','QA Accounting C'],posting_company:'QA Accounting A'}});return true})()")
        browser('erpnext', 'reload')
        browser('erpnext', 'wait', '--fn', '!!window.frappe?.boot?.easyrent_company_scope')
        results = []
        for name in ['General Ledger', 'Trial Balance', 'Balance Sheet', 'Profit and Loss Statement', 'Cash Flow', 'Accounts Receivable', 'Accounts Payable']:
            report = 'ERB Multi Company ' + name
            evaluate('erpnext', f"(async()=>{{await frappe.set_route('query-report',{json.dumps(report)});return true}})()")
            browser('erpnext', 'wait', '--fn', f"frappe.query_report?.report_name==={json.dumps(report)} && Array.isArray(frappe.query_report.data) && frappe.query_report.data.length>0")
            result = evaluate('erpnext', """(()=>{const q=frappe.query_report;return {name:q.report_name,rows:q.data.length,companies:[...new Set(q.data.map(row=>row.view_company))],dates:[q.get_filter_value('from_date'),q.get_filter_value('to_date')],companyColumn:q.columns.some(c=>c.fieldname==='view_company')}})()""")
            assert set(result['companies']) <= {'QA Accounting A', 'QA Accounting C'}
            assert result['companyColumn'] and result['dates'] == ['2026-07-01', '2026-07-31']
            results.append(result)
        return results

    def downloads():
        records = json.loads((STATE / 'bank-downloads.private.json').read_text())
        result = evaluate('erpnext', '(async()=>{const records=' + json.dumps(records) + ";let result=[];for(const record of records){const response=await fetch(record.url);const buffer=await response.arrayBuffer();const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',buffer))].map(v=>v.toString(16).padStart(2,'0')).join('');result.push({format:record.format,status:response.status,hashMatches:hash===record.download_sha256});}return result})()")
        assert all(row['status'] == 200 and row['hashMatches'] for row in result)
        return result

    def realtime():
        result = evaluate('erpnext', "({connected:frappe.realtime.socket.connected,transport:frappe.realtime.socket.io.engine.transport.name})")
        assert result['connected'] and result['transport'] == 'websocket'
        return result

    def odoo():
        result = evaluate('odoo', """(()=>({companies:document.cookie.split('; ').find(s=>s.startsWith('cids=')),rows:document.querySelectorAll('tbody tr').length,period:[...document.querySelectorAll('button')].some(x=>x.innerText.includes('07/01/2026 - 07/31/2026')),qaRows:document.querySelector('tbody')?.innerText.includes('QA'),sourceRows:document.querySelector('tbody')?.innerText.includes('12011 BCA')}))()""")
        assert result['companies'] == 'cids=2-4' and result['period'] and result['qaRows'] and not result['sourceRows'] and result['rows'] > 0
        return result

    def itsaplan():
        result = evaluate('itsaplan', """(async()=>{const issueResponse=await fetch('/api/issues/1');const issue=await issueResponse.json();const feedResponse=await fetch('/api/issues/1/feed');const feed=await feedResponse.json();return {issueStatus:issueResponse.status,feedStatus:feedResponse.status,title:issue.title,applicationLinks:issue.description.includes('erpnext-trial.easyrentbali.com')&&issue.description.includes('odoo-trial.easyrentbali.com'),commentPersisted:JSON.stringify(feed).includes('Synthetic acceptance 2026-12-09')}})()""")
        assert result['issueStatus'] == result['feedStatus'] == 200 and result['applicationLinks'] and result['commentPersisted']
        return result

    try:
        check('NATIVE-ANONYMOUS-THREE-ORIGINS', boundaries)
        check('ERP-SALES-FULL-NAMES', lambda: names('Sales Invoice', 'ACC-SINV-2026-00001'))
        def purchase_names():
            purchase = evaluate('erpnext', "(async()=>{const r=await frappe.call({method:'frappe.client.get_list',args:{doctype:'Purchase Invoice',filters:{company:'Zahir Trial - PT EASY RENT BALI MOBILINDO',docstatus:1},fields:['name'],limit_page_length:1}});return r.message[0].name})()")
            return names('Purchase Invoice', purchase)
        check('ERP-PURCHASE-FULL-NAMES', purchase_names)
        check('ERP-SEVEN-HOSTED-REPORTS', reports)
        check('BANK-PRIVATE-HTTPS-DOWNLOAD-HASHES', downloads)
        check('ERP-REALTIME', realtime)
        check('ODOO-NATIVE-AC-JULY-REPORT', odoo)
        check('ITSAPLAN-ISSUE-COMMENT-READBACK', itsaplan)
    finally:
        # Restore the migrated-company default for the delivered trial.
        try: evaluate('erpnext', "(async()=>{let company='Zahir Trial - PT EASY RENT BALI MOBILINDO';await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:[company],posting_company:company}});return true})()")
        except Exception: pass
        if '--leave-open' not in sys.argv:
            for name in SESSIONS:
                try: browser(name, 'close')
                except Exception: pass
    passed = all(case['passed'] for case in receipt['cases'].values())
    receipt['passed'] = passed
    private_json(STATE / 'hosted-acceptance.private.json', receipt)
    print(json.dumps({'passed': passed, 'cases': len(receipt['cases']), 'failures': {key:value for key,value in receipt['cases'].items() if not value['passed']}}))
    return 0 if passed else 1


if __name__ == '__main__':
    sys.exit(run())
