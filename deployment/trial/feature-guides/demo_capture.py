"""Native Finance walkthrough: capture, post one source, approve target, inspect GL."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests'),str(Path(__file__).parent)]
from common import STATE,private_json
from hosted_acceptance import browser,evaluate,SESSIONS
from demo_readback import read

OUT=STATE/'proposal-guides';PATH=OUT/'intercompany-demo.private.json'


def click_role(app,role,label):
    s=browser(app,'snapshot','-i')
    ref=next(k for k,v in s['refs'].items() if v.get('role')==role and v.get('name')==label)
    browser(app,'click','@'+ref)


def form(app,kind,identity):
    if app=='erpnext':
        dt='Sales Invoice' if kind=='invoice' else 'Purchase Invoice'
        evaluate(app,'(async()=>{await frappe.set_route("Form",'+json.dumps(dt)+','+json.dumps(identity)+');return true})()')
        browser(app,'wait','--fn','window.cur_frm?.doc?.name==='+json.dumps(identity)+' && !document.querySelector(".freeze.show")')
    else:
        browser(app,'open','https://odoo-trial.easyrentbali.com/odoo/action-'+('251' if kind=='invoice' else '254')+'/'+str(identity))
        browser(app,'wait','--fn','!!document.querySelector(".o_form_view .o_field_widget[name=partner_id]") && /1.250.000|1,250,000/.test(document.querySelector(".o_form_view").innerText)')


def capture(app,key,title,breadcrumb,receipt):
    browser(app,'snapshot','-i');browser(app,'wait','--fn','!document.querySelector(".o_error_dialog,.msgprint-dialog.show")')
    text=evaluate(app,'document.body.innerText')
    assert not ('Zahir Trial - PT EASY RENT BALI MOBILINDO' in text and key!='company'),'Private source context appeared'
    assert '2. Payment' not in text
    path=OUT/'screens'/(app+'-demo-'+key+'.png');browser(app,'screenshot',str(path));path.chmod(0o600)
    receipt[app]['screens'][key]={'passed':True,'title':title,'breadcrumb':breadcrumb,'url':evaluate(app,'location.href'),
        'captured_at':datetime.now(timezone.utc).isoformat(),'image':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'data':'Data QA sintetis, satu sumber faktur dan satu tagihan lawan Rp1.250.000 tanpa pajak. Status direkam pada tahap ini.'}
    private_json(PATH,receipt)


def post(app):
    if app=='erpnext':
        click_role(app,'button',evaluate(app,"__('Submit')"))
        browser(app,'wait','--fn',"cur_frm.doc.docstatus===1 || !!document.querySelector('.modal.show')")
        if evaluate(app,"!!document.querySelector('.modal.show')"):
            click_role(app,'button',evaluate(app,"__('Yes')"))
        browser(app,'wait','--fn','cur_frm.doc.docstatus===1')
    else:
        click_role(app,'button','Konfirmasi')
        browser(app,'wait','--fn',"['Terekam','Posted'].includes(document.querySelector('.o_statusbar_status .o_arrow_button_current')?.textContent.trim())")


def run(stage,erp_session,odoo_session):
    SESSIONS.update(erpnext=erp_session,odoo=odoo_session)
    inputs=json.loads((OUT/'intercompany-demo-inputs.private.json').read_text())
    receipt=json.loads(PATH.read_text()) if PATH.exists() else {a:{'screens':{},'facts':{},'amount':1250000} for a in ['erpnext','odoo']}
    for app in ['erpnext','odoo']:
        browser(app,'set','viewport','1600','1000')
        start=read(app,inputs[app]);identity=inputs[app]['name'] if app=='erpnext' else inputs[app]['id']
        if app=='erpnext':
            browser(app,'open','https://erpnext-trial.easyrentbali.com/desk/accounts/sales-invoice/'+identity)
            browser(app,'wait','--fn','window.cur_frm?.doc?.name==='+json.dumps(identity))
            evaluate(app,"(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['QA Accounting B'],posting_company:'QA Accounting B'}});await easyrentCompanyScope.load();return true})()")
        else:
            browser(app,'open','https://odoo-trial.easyrentbali.com/odoo/accounting');browser(app,'wait','--fn','!!document.querySelector(".o_main_navbar")')
            evaluate(app,"document.cookie='cids=3-2; path=/'")
        form(app,'invoice',identity)
        if stage=='draft':
            assert start['invoice_state'] in [0,'draft'],'Cannot recapture source draft after posting'
            if app=='erpnext':
                click_role(app,'button',evaluate(app,"__('Choose viewing and posting companies')"))
            else:browser(app,'click','.o_switch_company_menu button')
            capture(app,'company','B dipilih sebagai perusahaan penerbit','Pemilih perusahaan → QA Accounting B',receipt)
            browser(app,'press','Escape')
            if app=='erpnext':evaluate(app,'cur_dialog?.hide();true')
            capture(app,'invoice-draft','Satu faktur B sebelum dicatat',('Akuntansi → Faktur Penjualan → QA Accounting B' if app=='erpnext' else 'Akuntansi → Pelanggan → Faktur → QA Accounting B'),receipt)
        elif stage=='approve':
            if start['invoice_state'] in [0,'draft']:post(app)
            posted=read(app,inputs[app]);assert posted['invoice_state'] in [1,'posted'] and posted['bill_state'] in [0,'draft']
            assert len(posted['ledger_b'])==2 and not posted['ledger_a']
            receipt[app]['facts']['draft_no_posted_gl']=True
            receipt[app]['invoice_name']=posted['invoice_name']
            capture(app,'invoice-posted','Faktur B tercatat dan tagihan A sudah dibuat otomatis','Faktur B → tautan tagihan lawan otomatis',receipt)
            if app=='erpnext':
                evaluate(app,"(async()=>{await frappe.call({method:'easyrent_multicompany.api.select',type:'POST',args:{companies:['QA Accounting A'],posting_company:'QA Accounting A'}});await easyrentCompanyScope.load();return true})()")
                bill_identity=posted['bill_name']
            else:
                evaluate(app,"document.cookie='cids=2-3; path=/'");bill_identity=posted['bill_id']
            form(app,'bill',bill_identity)
            capture(app,'bill-draft','Tagihan A terbentuk otomatis; belum ada jurnal yang diposting',('Akuntansi → Faktur Pembelian → QA Accounting A' if app=='erpnext' else 'Akuntansi → Vendor → Tagihan → QA Accounting A'),receipt)
            post(app)
            approved=read(app,inputs[app]);assert approved['bill_state'] in [1,'posted'] and approved['receivable']==approved['payable']==1250000
            receipt[app]['bill_name']=approved['bill_name']
            capture(app,'bill-posted','Finance A sudah mencatat beban dan utang',('Finance A → Faktur Pembelian → Kirim' if app=='erpnext' else 'Finance A → Tagihan → Konfirmasi'),receipt)
            receipt[app]['facts'].update(ledger_a=approved['ledger_a'],ledger_b=approved['ledger_b'],balances_match=True)
            private_json(PATH,receipt)
        elif stage=='ledgers':
            assert start['bill_state'] in [1,'posted']
            for company,kind,record_id,key in [('B','invoice',identity,'ledger-b'),('A','bill',start['bill_name'] if app=='erpnext' else start['bill_id'],'ledger-a')]:
                if app=='erpnext':
                    doctype='Sales Invoice' if kind=='invoice' else 'Purchase Invoice'
                    evaluate(app,'(async()=>{await frappe.set_route("query-report","General Ledger",'+json.dumps({'company':'QA Accounting '+company,'from_date':'2026-12-16','to_date':'2026-12-16','voucher_no':record_id,'group_by':'Group by Voucher (Consolidated)'})+');return true})()')
                    browser(app,'wait','--fn',"frappe.query_report?.report_name==='General Ledger' && frappe.query_report.data?.some(r=>r.voucher_no==="+json.dumps(record_id)+")")
                else:
                    evaluate(app,"document.cookie='cids="+('3-2' if company=='B' else '2-3')+"; path=/'")
                    form(app,kind,record_id)
                    click_role(app,'tab','Item Jurnal')
                    browser(app,'wait','--fn','!!document.querySelector(".o_field_widget[name=line_ids] .o_list_renderer")')
                capture(app,key,'Jurnal perusahaan '+company+' untuk dokumen yang sama','Buku besar / Item Jurnal → perusahaan '+company+' → dokumen sumber',receipt)
        else:raise ValueError('Unknown capture stage')
    return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--stage',choices=['draft','approve','ledgers'],required=True);p.add_argument('--erp-session',required=True);p.add_argument('--odoo-session',required=True);a=p.parse_args()
    r=run(a.stage,a.erp_session,a.odoo_session);print(json.dumps({app:list(d['screens']) for app,d in r.items()}))
