"""Read-only QA screen reference for the private accounting glossary PDF."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'tests'), str(Path(__file__).parent)]
from common import STATE, private_json
from pdf_access_check import call
from standalone_pdf import APP_URLS, load_pdf_credentials
from owned_browser_cleanup import close_owned

KEYS = ['accounts', 'journals', 'invoices', 'payments', 'ledger', 'trial', 'profit', 'balance', 'cash', 'banking']


def run():
    out = STATE / 'proposal-guides'
    screens = out / 'screens'
    old = json.loads((out / 'captures.private.json').read_text())
    credentials = load_pdf_credentials()
    result = {'captured_at': datetime.now(timezone.utc).isoformat(), 'financial_writes': False, 'apps': {}}
    for app, url in APP_URLS.items():
        session = 'glossary-' + app + '-20261217'
        assert not call(session, 'session', 'info').get('active'), 'Owned session already active'
        saved = False
        try:
            login = credentials[app]
            call(session, 'auth', 'save', session, '--url', url + ('/login' if app == 'erpnext' else '/web/login'),
                 '--username', login['username'], '--password-stdin',
                 '--username-selector', '#login_email' if app == 'erpnext' else 'input[name=login]',
                 '--password-selector', '#login_password' if app == 'erpnext' else 'input[name=password]',
                 '--submit-selector', '.es-button' if app == 'erpnext' else 'button[type=submit]', input=login['password'])
            saved = True
            call(session, 'auth', 'login', session)
            call(session, 'wait', '--fn', "!!window.frappe?.boot?.user && frappe.session.user!=='Guest'" if app == 'erpnext' else "!!document.querySelector('.o_main_navbar')")
            call(session, 'snapshot', '-i')
            call(session, 'set', 'viewport', '1600', '1000')
            if app == 'erpnext':
                call(session, 'eval', '--stdin', input="(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['QA Accounting A'],posting_company:'QA Accounting A'}});return true})()")
            else:
                call(session, 'eval', '--stdin', input="document.cookie='cids=2; path=/'")
                call(session, 'reload')
            result['apps'][app] = {}
            for key in KEYS:
                if app == 'erpnext' and key in ['ledger', 'trial', 'profit', 'balance', 'cash']:
                    report = {'ledger':'General Ledger', 'trial':'Trial Balance', 'profit':'Profit and Loss Statement', 'balance':'Balance Sheet', 'cash':'Cash Flow'}[key]
                    target = url + '/desk/easy-rent-finance/query-report/ERB%20Multi%20Company%20' + report.replace(' ', '%20') + '?from_date=2026-07-01&to_date=2026-07-31'
                    condition = 'frappe.query_report?.report_name===' + json.dumps('ERB Multi Company ' + report) + ' && Array.isArray(frappe.query_report.data) && frappe.query_report.data.length>0'
                elif app == 'odoo' and key in ['ledger', 'trial', 'profit', 'balance', 'cash']:
                    action = {'ledger':392, 'trial':391, 'profit':386, 'balance':385, 'cash':387}[key]
                    target = url + '/odoo/action-' + str(action)
                    condition = "!!document.querySelector('.o_omr_report table') && !document.querySelector('.o_error_dialog')"
                else:
                    target = old[app][key]['url']
                    condition = "!!document.querySelector('.o_list_renderer,.o_form_renderer') && !document.querySelector('.o_error_dialog')" if app == 'odoo' else "!!window.frappe?.boot && !!document.querySelector('.layout-main-section') && !document.querySelector('.freeze.show')"
                call(session, 'open', target)
                call(session, 'wait', '--fn', condition)
                call(session, 'snapshot', '-i')
                info = call(session, 'eval', '--stdin', input="({url:location.href,text:document.body.innerText,lang:window.frappe?.boot?.lang||document.documentElement.lang,errors:!!document.querySelector('.o_error_dialog,.msgprint-dialog.show'),company:document.querySelector('.o_menu_systray')?.innerText,version:window.frappe?.boot?.versions?.easyrent_multicompany})")['result']
                assert not info['errors']
                assert 'Zahir Trial - PT EASY RENT BALI MOBILINDO' not in info['text'], 'Non-QA source context visible'
                if app == 'odoo':
                    assert call(session, 'eval', '--stdin', input="document.cookie.split('; ').find(x=>x.startsWith('cids='))")['result'] == 'cids=2'
                shot = call(session, 'screenshot')
                image = screens / (app + '-glossary-' + key + '.png')
                shutil.copyfile(shot['path'], image); image.chmod(0o600)
                result['apps'][app][key] = {'passed': True, 'image': image.name, 'sha256': hashlib.sha256(image.read_bytes()).hexdigest(), 'url': info['url'], 'captured_at': datetime.now(timezone.utc).isoformat(), 'lang': info['lang'], 'qa_company': 'QA Accounting A', 'version': info.get('version'), 'read_only': True}
                private_json(out / 'glossary-captures.private.json', result)
                print(app + '/' + key + ' captured', flush=True)
        finally:
            cleanup = close_owned(session)
            if saved:
                call(session, 'auth', 'delete', session)
                cleanup['after_vault_delete'] = close_owned(session)
            result.setdefault('cleanup', {})[app] = cleanup
            private_json(out / 'glossary-captures.private.json', result)
    return result


if __name__ == '__main__':
    run()
