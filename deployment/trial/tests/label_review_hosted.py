"""Check deployed Indonesian labels on native Finance forms, without posting."""
import json
from hosted_acceptance import browser,evaluate
from common import STATE,private_json


def run():
    result={'passed':False,'cases':[],'financial_writes':False}
    receipt=json.loads((STATE/'proposal-guides/intercompany-demo-inputs.private.json').read_text())
    name=receipt['erpnext']['name']
    browser('erpnext','open','https://erpnext-trial.easyrentbali.com/desk/accounts/sales-invoice/'+name)
    browser('erpnext','wait','--fn','window.cur_frm?.doc?.name==='+json.dumps(name))
    assert evaluate('erpnext',"frappe.boot.lang==='id' && __('Payments')==='Pembayaran'")
    labels=evaluate('erpnext',"[...document.querySelectorAll('.form-tabs .nav-link')].map(e=>e.innerText.trim())")
    assert 'Pembayaran' in labels and all(not __import__('re').match(r'^\d+[.)]\s',label) for label in labels),labels
    browser('erpnext','click','.form-tabs [data-fieldname=payments_tab]')
    screen=STATE/'proposal-guides/screens/erpnext-payment-label-fixed.png';browser('erpnext','screenshot',str(screen));screen.chmod(0o600)
    result['cases'].append({'app':'erpnext','tabs':labels,'correct_payment_tab':True})
    browser('odoo','open','https://odoo-trial.easyrentbali.com/odoo/action-251/'+str(receipt['odoo']['id']))
    browser('odoo','wait','--fn',"!!document.querySelector('.o_field_widget[name=erb_intercompany_counterpart_id]')")
    assert evaluate('odoo',"document.documentElement.lang==='id-ID' && document.querySelector('.o_menu_brand').textContent.trim()==='Akuntansi'")
    assert evaluate('odoo',"document.querySelector('.o_form_view').innerText.includes('Tagihan lawan otomatis')")
    result['cases'].append({'app':'odoo','accounting_root':'Akuntansi','translated_custom_fields':True})
    result['passed']=True
    private_json(STATE/'label-review-hosted.private.json',result)
    return result

if __name__=='__main__':print(json.dumps(run()))
