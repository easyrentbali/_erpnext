"""Real native focus/keyboard/sidebar regression; uses unsaved QA forms only."""
import json
from hosted_acceptance import browser, evaluate
from common import STATE, private_json


def run():
    receipt = {'passed': False, 'cases': [], 'financial_documents_saved': 0}
    browser('erpnext', 'open', 'https://erpnext-trial.easyrentbali.com/desk/accounts/Workspaces/Accounting')
    browser('erpnext', 'wait', '--fn', '!!window.easyrentDeskUsability')
    evaluate('erpnext', "(async()=>{await frappe.new_doc('Sales Invoice',{company:'QA Accounting A'});return true})()")
    browser('erpnext', 'wait', '--fn', "window.cur_frm?.doctype==='Sales Invoice' && !!cur_frm.fields_dict.company.input.dataset.erbFocusReady")
    for width in [1091, 1440]:
        browser('erpnext', 'set', 'viewport', str(width), '900')
        result = evaluate('erpnext', """(()=>{let b=document.querySelector('#erb-company-scope');let r=cur_frm.fields_dict.company.input.getBoundingClientRect();return {scroll:b.scrollWidth,width:b.clientWidth,right:r.right,viewport:innerWidth}})()""")
        assert result['scroll'] <= result['width'] and result['right'] <= result['viewport']
        receipt['cases'].append('ERP-DESKTOP-' + str(width) + '-RAIL-FITS')
    before = evaluate('erpnext', 'cur_frm.doc.company')
    browser('erpnext', 'click', 'input[data-fieldname="company"]')
    browser('erpnext', 'wait', '--fn', 'cur_frm.fields_dict.company.awesomplete.opened')
    result = evaluate('erpnext', "({company:cur_frm.doc.company,choices:cur_frm.fields_dict.company.awesomplete._list.filter(x=>!x.value.endsWith('__link_option')).map(x=>x.value)})")
    assert result['company'] == before and {'QA Accounting A', 'QA Accounting B', 'QA Accounting C'} <= set(result['choices'])
    receipt['cases'].append('ERP-POPULATED-FOCUS-NATIVE-CHOICES-NO-MUTATION')
    browser('erpnext', 'press', 'ArrowDown')
    browser('erpnext', 'press', 'Enter')
    browser('erpnext', 'wait', '--fn', "cur_frm.doc.company==='QA Accounting B'")
    receipt['cases'].append('ERP-KEYBOARD-CHOICE-VALIDATES')
    evaluate('erpnext', "(async()=>{await cur_frm.set_value('company','QA Accounting A');return true})()")
    browser('erpnext', 'click', 'input[data-fieldname="customer"]')
    browser('erpnext', 'wait', '--fn', 'cur_frm.fields_dict.customer.awesomplete.opened')
    result = evaluate('erpnext', """(()=>{const c=cur_frm.fields_dict.customer;return {args:c.get_search_args(''),rows:c.awesomplete._list.filter(x=>!x.value.endsWith('__link_option')).length}})()""")
    assert result['args']['filters']['company'] == 'QA Accounting A'
    assert result['args']['ignore_user_permissions'] == 0 and 0 < result['rows'] <= result['args']['page_length']
    receipt['cases'].append('ERP-EMPTY-CUSTOMER-FOCUS-NATIVE-QUERY')
    browser('erpnext', 'fill', 'input[data-fieldname="customer"]', 'Synthetic')
    browser('erpnext', 'wait', '--fn', "cur_frm.fields_dict.customer.awesomplete_term==='Synthetic' && cur_frm.fields_dict.customer.awesomplete._list.some(x=>x.value==='Synthetic QA Customer')")
    receipt['cases'].append('ERP-TYPED-QUERY-REFINES-PERMITTED-RESULTS')
    browser('erpnext', 'press', 'Escape')
    browser('erpnext', 'click', 'select[data-fieldname="naming_series"]')
    browser('erpnext', 'wait', '--fn', "document.activeElement.matches('select[data-fieldname=naming_series]') && document.activeElement.matches(':open')")
    receipt['cases'].append('ERP-NATIVE-SELECT-OPENS-ON-FOCUS')
    browser('erpnext', 'press', 'Escape')
    # Sidebar buttons now expose their native title and expanded state.
    result = evaluate('erpnext', """(()=>{const b=[...document.querySelectorAll('.section-item .drop-icon')].find(x=>x.getAttribute('aria-label')==='Reports');return {expanded:b.getAttribute('aria-expanded'),id:b.getAttribute('aria-controls')}})()""")
    if result['expanded'] == 'true':
        browser('erpnext', 'click', 'button[aria-label="Reports"]')
    browser('erpnext', 'click', 'button[aria-label="Reports"]')
    browser('erpnext', 'wait', '--fn', "document.querySelector('button[aria-label=Reports]').getAttribute('aria-expanded')==='true'")
    assert evaluate('erpnext', "!!document.querySelector('button[aria-label=Reports]').getAttribute('aria-controls')")
    receipt['cases'].append('ERP-SIDEBAR-GROUP-OPENS-NAMED-REGION')
    browser('erpnext', 'click', 'button[aria-label="Reports"]')
    browser('erpnext', 'wait', '--fn', "document.querySelector('button[aria-label=Reports]').getAttribute('aria-expanded')==='false'")
    receipt['cases'].append('ERP-SIDEBAR-GROUP-CLOSES')
    evaluate('erpnext', "document.querySelector('button[aria-label=Reports]').focus()")
    browser('erpnext', 'press', 'Enter')
    browser('erpnext', 'wait', '--fn', "document.querySelector('button[aria-label=Reports]').getAttribute('aria-expanded')==='true'")
    receipt['cases'].append('ERP-SIDEBAR-KEYBOARD-EXPANSION')
    # New Supplier Link and dynamic party Link controls must inherit the helper.
    for doctype, field in [('Purchase Invoice', 'supplier'), ('Payment Entry', 'party')]:
        evaluate('erpnext', f"(async()=>{{await frappe.new_doc({json.dumps(doctype)},{{company:'QA Accounting A'}});return true}})()")
        browser('erpnext', 'wait', '--fn', 'window.cur_frm?.doctype===' + json.dumps(doctype))
        if field == 'party':
            evaluate('erpnext', "(async()=>{await cur_frm.set_value('party_type','Customer');return true})()")
        assert evaluate('erpnext', f"cur_frm.fields_dict[{json.dumps(field)}].input.dataset.erbFocusReady==='1'")
        browser('erpnext', 'click', 'input[data-fieldname="' + field + '"]')
        browser('erpnext', 'wait', '--fn', 'cur_frm.fields_dict[' + json.dumps(field) + '].awesomplete.opened')
        receipt['cases'].append('ERP-' + doctype + '-LINK-FOCUS')
        browser('erpnext', 'press', 'Escape')
    # Release only this test's unsaved client form before the CDP runner
    # disconnects. No persisted document is deleted or saved.
    evaluate('erpnext', """(async()=>{const types=['Sales Invoice','Purchase Invoice','Payment Entry'];for(const dt of types){const frm=frappe.views.formview[dt]?.frm;if(frm?.is_new()&&frm.doc.company?.startsWith('QA Accounting'))removeEventListener('beforeunload',frm.beforeUnloadListener,{capture:true});for(const doc of Object.values(locals[dt]||{})){if(doc.__islocal&&doc.name.startsWith('new-')&&doc.company?.startsWith('QA Accounting')){doc.__unsaved=0;frappe.model.clear_doc(dt,doc.name);}}}await frappe.set_route('Workspaces','Accounting');return true})()""")
    receipt['passed'] = True
    private_json(STATE / 'proposal-guides/focus-hosted.private.json', receipt)
    print(json.dumps(receipt))


if __name__ == '__main__':
    run()
