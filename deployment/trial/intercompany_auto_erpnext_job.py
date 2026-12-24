"""Real native automatic-draft acceptance in QA companies; no source-book writes."""
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch
import frappe

frappe.init(site='erpnext-trial.easyrentbali.com',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
from easyrent_multicompany import intercompany as ic
KEY='QA:AUTO-IC-20261216-B-A-001'
PATH=Path('/home/frappe/frappe-bench/sites/.accounting-inputs/intercompany-auto.json')
r=json.loads(PATH.read_text()) if PATH.exists() else {'operation':KEY,'checks':{}}


def digest():
    company=frappe.db.get_value('Company',{'name':['like','Zahir Trial%']})
    rows=frappe.get_all('GL Entry',filters={'company':company},fields=['name','modified','account','debit','credit','voucher_type','voucher_no','is_cancelled'],order_by='name',limit_page_length=10000)
    assert len(rows)<10000
    return {'rows':len(rows),'sha256':hashlib.sha256(json.dumps(rows,default=str,sort_keys=True).encode()).hexdigest()}


def invoice(key):
    name=frappe.db.get_value('Sales Invoice',{'custom_zahir_source_id':key})
    if name:return frappe.get_doc('Sales Invoice',name)
    source=frappe.get_doc('Sales Invoice','ACC-SINV-2026-00789')
    doc=frappe.copy_doc(source)
    doc.custom_zahir_source_id=key;doc.inter_company_invoice_reference=None;doc.set(ic.COUNTERPART,None)
    doc.remarks=key+' | Automatic QA B owner to A user; one source entry only.'
    for row in doc.items:row.description='QA automatic vehicle hire: B owner / A user'
    return doc.insert()


def gl(doc):
    return frappe.get_all('GL Entry',filters={'voucher_type':doc.doctype,'voucher_no':doc.name,'is_cancelled':0},fields=['company','account','debit','credit'])


def reject(name,fn):
    frappe.db.savepoint('ic_negative')
    try:
        fn()
    except (frappe.ValidationError,frappe.PermissionError) as e:
        r['checks'][name]={'passed':True,'error_type':type(e).__name__,'message':str(e)[:350]}
    else:raise AssertionError(name+' was not rejected')
    finally:frappe.db.rollback(save_point='ic_negative')


try:
    before=digest()
    assert not r.get('source_before') or before==r['source_before']
    r['source_before']=before
    phase=os.environ.get('IC_PHASE','draft')
    if phase=='draft':
        name=frappe.db.get_value(ic.RULE,{'source_company':'QA Accounting B','customer':'QA IC Vehicle User A'})
        rule=frappe.get_doc(ic.RULE,name) if name else frappe.get_doc({'doctype':ic.RULE,'source_company':'QA Accounting B','target_company':'QA Accounting A','customer':'QA IC Vehicle User A','supplier':'QA IC Vehicle Owner B'})
        rule.enabled=1;rule.save()
        frappe.db.commit()
        frappe.set_user('internal@team.easyrentbali.com')
        doc=invoice(KEY)
        if doc.docstatus==0:doc.submit()
        doc.reload()
        assert doc.docstatus==1 and doc.get(ic.COUNTERPART)
        bill=frappe.get_doc('Purchase Invoice',doc.get(ic.COUNTERPART))
        assert bill.docstatus==0 and bill.company=='QA Accounting A' and bill.get(ic.SOURCE)==doc.name and bill.inter_company_invoice_reference==doc.name
        assert bill.grand_total==doc.grand_total==1000000 and not gl(bill)
        assert len(gl(doc))==2
        assert ic.create_counterpart(doc)==bill.name
        assert frappe.db.count('Purchase Invoice',{ic.SOURCE:doc.name})==1
        r.update(invoice=doc.name,bill=bill.name,rule=rule.name,amount=doc.grand_total)
        r['checks']['automatic_draft']={'passed':True,'state':'Draft','gl_rows':0,'invoice_gl':gl(doc),'native_finance_user':frappe.session.user}
        r['checks']['replay_one_counterpart']={'passed':True,'count':1}
        frappe.db.commit()
        reject('source_cancel_guard',lambda:frappe.get_doc('Sales Invoice',doc.name).cancel())
        def mismatch():
            target=frappe.get_doc('Purchase Invoice',bill.name);target.items[0].rate=999;target.save();target.submit()
        reject('mismatched_target_blocked',mismatch)
        def forged():
            target=frappe.get_doc('Purchase Invoice',bill.name);target.set(ic.SOURCE,'forged');target.save()
        reject('link_forgery_blocked',forged)
        bad=invoice(KEY+':ROLLBACK');frappe.db.commit()
        from frappe.model.document import Document
        original=Document.insert
        def fail_target(self,*args,**kwargs):
            if self.doctype=='Purchase Invoice':frappe.throw('Synthetic target creation failure')
            return original(self,*args,**kwargs)
        with patch.object(Document,'insert',fail_target):reject('target_failure_atomic_rollback',lambda:bad.submit())
        bad.reload()
        assert bad.docstatus==0 and not gl(bad) and not frappe.db.exists('Purchase Invoice',{ic.SOURCE:bad.name})
        r['checks']['rollback_readback']={'passed':True,'source_state':'Draft','source_gl_rows':0,'counterparts':0}
        # A fresh QA user proves target-company denial using native permissions.
        frappe.set_user('Administrator')
        user='qa-ic-b-only@team.easyrentbali.com'
        if not frappe.db.exists('User',user):
            frappe.get_doc({'doctype':'User','email':user,'first_name':'QA Intercompany B Only','send_welcome_email':0,'user_type':'System User','roles':[{'role':'Accounts User'}]}).insert()
            frappe.get_doc({'doctype':'User Permission','user':user,'allow':'Company','for_value':'QA Accounting B','apply_to_all_doctypes':1}).insert()
        denied=invoice(KEY+':DENIED');frappe.db.commit()
        frappe.set_user(user)
        reject('unauthorized_target_blocked',lambda:denied.submit())
        denied.reload();assert denied.docstatus==0 and not gl(denied) and not frappe.db.exists('Purchase Invoice',{ic.SOURCE:denied.name})
        frappe.set_user('Administrator')
        for owned in [bad,denied]:
            owned.reload();assert owned.docstatus==0 and owned.custom_zahir_source_id.startswith(KEY+':')
            frappe.delete_doc('Sales Invoice',owned.name)
        r['checks']['negative_fixture_cleanup']={'passed':True,'owned_drafts_removed':2}
    elif phase=='post':
        frappe.set_user(os.environ.get('IC_APPROVER','internal@team.easyrentbali.com'));assert 'System Manager' not in frappe.get_roles()
        doc=frappe.get_doc('Sales Invoice',r['invoice']);bill=frappe.get_doc('Purchase Invoice',r['bill'])
        if bill.docstatus==0:bill.submit()
        bill.reload();doc.reload()
        assert bill.docstatus==1 and bill.outstanding_amount==doc.outstanding_amount==1000000
        entries=gl(bill);assert len(entries)==2 and all(x.company=='QA Accounting A' for x in entries)
        assert sum(x.debit for x in entries)==sum(x.credit for x in entries)==1000000
        r['checks']['finance_approval']={'passed':True,'user':frappe.session.user,'bill_gl':entries,'receivable':doc.outstanding_amount,'payable':bill.outstanding_amount}
        if frappe.session.user=='qa-finance-limited@team.easyrentbali.com':
            assert not frappe.has_permission('Sales Invoice','read',doc=doc)
            r['checks']['source_native_read_still_denied']={'passed':True}
        reject('posted_counterpart_source_cancel_blocked',lambda:ic.before_source_cancel(doc))
    else:raise ValueError('Unknown phase')
    assert digest()==before
    r['source_unchanged']=True
    frappe.db.commit();PATH.write_text(json.dumps(r,indent=2,default=str)+'\n');PATH.chmod(0o600)
    print('AUTO_INTERCOMPANY='+json.dumps(r,default=str))
except Exception:
    frappe.db.rollback();raise
finally:frappe.destroy()
