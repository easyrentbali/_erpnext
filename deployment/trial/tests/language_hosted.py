"""Native Indonesian defaults and self-service language controls; no financial writes."""
import json
from hosted_acceptance import browser,evaluate
from common import STATE,private_json


def role(app,role,name):
    snapshot=browser(app,'snapshot','-i')
    ref=next(k for k,v in snapshot['refs'].items() if v.get('role')==role and v.get('name')==name)
    browser(app,'click','@'+ref)


def run():
    result={'passed':False,'cases':[],'financial_writes':False}
    browser('erpnext','open','https://erpnext-trial.easyrentbali.com/desk/accounts/sales-invoice/ACC-SINV-2026-00792')
    browser('erpnext','wait','--fn','window.cur_frm?.doc?.name === "ACC-SINV-2026-00792"')
    assert evaluate('erpnext',"frappe.boot.lang==='id' && __('Save')==='Simpan'")
    result['cases'].append('ERP-ID-RENDERED')
    role('erpnext','button',evaluate('erpnext',"__('User Menu')"))
    role('erpnext','menuitem','My Settings')
    browser('erpnext','wait','--fn','!!document.querySelector(".settings-dialog-wrapper.show")')
    role('erpnext','button','Preferences');role('erpnext','button','Change Language')
    browser('erpnext','wait','--fn','!!window.cur_dialog?.fields_dict?.language?.input')
    browser('erpnext','snapshot','-i')
    for term in ['English','Indonesia']:
        browser('erpnext','fill','.modal.show input[data-fieldname=language]',term)
        browser('erpnext','wait','--fn',"document.querySelector('.modal.show [role=listbox]')?.innerText.includes("+json.dumps(term)+")")
        result['cases'].append('ERP-NATIVE-OPTION-'+term)
    # Do not save the inspected chooser; user remains Indonesian.
    evaluate('erpnext',"cur_dialog.hide();frappe.settings_dialog?.hide?.();true")
    browser('erpnext','reload');browser('erpnext','wait','--fn',"window.frappe?.boot?.lang==='id'")
    result['cases'].append('ERP-ID-PERSISTS')
    browser('odoo','open','https://odoo-trial.easyrentbali.com/odoo/action-254/2549')
    browser('odoo','wait','--fn','!!document.querySelector(".o_user_menu button")')
    session=evaluate('odoo',"""(async()=>{const r=await fetch('/web/session/get_session_info',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',method:'call',id:1,params:{}})});return (await r.json()).result})()""")
    assert session['user_context']['lang']=='id_ID' and evaluate('odoo',"document.documentElement.lang==='id-ID'")
    result['cases'].append('ODOO-ID-SESSION-RENDERED')
    browser('odoo','click','.o_user_menu button');role('odoo','menuitem','Preferensi Saya')
    browser('odoo','wait','--fn','!!document.querySelector(".o_dialog .o_field_widget[name=lang] input")')
    assert evaluate('odoo',"document.querySelector('.o_field_widget[name=lang] input').value.includes('Indonesia')")
    browser('odoo','click','.o_field_widget[name=lang] input')
    browser('odoo','wait','--fn',"[...document.querySelectorAll('[role=menuitem]')].some(e=>e.innerText==='English (US)')")
    labels=evaluate('odoo',"[...document.querySelectorAll('[role=menuitem]')].map(e=>e.innerText)")
    assert 'English (US)' in labels and 'Indonesian / Bahasa Indonesia' in labels
    result['cases']+=['ODOO-NATIVE-PREFERENCES','ODOO-BOTH-LANGUAGES-SELECTABLE']
    role('odoo','button','Buang')
    browser('odoo','reload');browser('odoo','wait','--fn',"document.documentElement.lang==='id-ID' && !!document.querySelector('.o_main_navbar')")
    result['cases'].append('ODOO-ID-PERSISTS')
    result['passed']=True
    private_json(STATE/'language-hosted.private.json',result)
    print(json.dumps(result))


if __name__=='__main__':run()
