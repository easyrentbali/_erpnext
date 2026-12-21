"""Native Odoo automatic-draft integration tests in the isolated QA pair."""
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch
from odoo.exceptions import AccessError, UserError, ValidationError

assert env.cr.dbname=='accounting_trial'
env=env(context={**env.context,'allowed_company_ids':[2,3],'tracking_disable':True,'mail_notrack':True,'mail_create_nolog':True})
A,B=env['res.company'].browse(2),env['res.company'].browse(3)
assert A.name=='QA Accounting A' and B.name=='QA Accounting B'
KEY='QA-AUTO-IC-20261216-B-A-003'
PATH=Path('/var/lib/odoo/.accounting-inputs/intercompany-auto.json')
r=json.loads(PATH.read_text()) if PATH.exists() else {'operation':KEY,'checks':{}}
admin=env


def digest():
    env.cr.execute('SELECT id,write_date,account_id,debit,credit,move_id,company_id FROM account_move_line WHERE company_id=%s ORDER BY id',(1,))
    rows=env.cr.fetchall();assert len(rows)<10000
    return {'rows':len(rows),'sha256':hashlib.sha256(json.dumps(rows,default=str).encode()).hexdigest()}


def invoice(key):
    moves=env['account.move'].with_company(B)
    doc=moves.search([('company_id','=',3),('ref','=',key),('move_type','=','out_invoice')]);assert len(doc)<=1
    if not doc:
        doc=moves.browse(2538).copy({'ref':key,'date':'2026-12-16','invoice_date':'2026-12-16','invoice_date_due':'2026-12-16','invoice_origin':False})
    return doc


def gl(doc):
    return [{'company':l.company_id.name,'account':l.account_id.display_name,'debit':l.debit,'credit':l.credit} for l in doc.line_ids if l.parent_state=='posted']


def reject(name,fn):
    try:
        with env.cr.savepoint():fn()
    except (AccessError,UserError,ValidationError) as e:r['checks'][name]={'passed':True,'error_type':type(e).__name__,'message':str(e)[:350]}
    else:raise AssertionError(name+' was not rejected')
    env.invalidate_all()


try:
    before=digest();assert not r.get('source_before') or r['source_before']==before;r['source_before']=before
    phase=os.environ.get('IC_PHASE','draft')
    if phase=='draft':
        rules=env['erb.intercompany.rule'].search([('source_company_id','=',3),('target_company_id','=',2)])
        if not rules:
            rules=env['erb.intercompany.rule'].create({'name':'QA B owner → A user','source_company_id':3,'target_company_id':2,
                'purchase_journal_id':env['account.journal'].search([('company_id','=',2),('type','=','purchase')],limit=1).id,
                'expense_account_id':env['account.account'].with_company(A).search([('company_ids','in',[2]),('code','=','QAIC600')]).id})
        assert len(rules)==1;rules.enabled=True
        finance=env['res.users'].search([('login','=','finance.operator@team.easyrentbali.com')]);assert len(finance)==1 and not finance.has_group('base.group_system')
        env=env(user=finance.id,su=False);A,B=env['res.company'].browse(2),env['res.company'].browse(3)
        doc=invoice(KEY)
        if doc.state=='draft':doc.action_post()
        target=doc.erb_intercompany_counterpart_id.with_context(allowed_company_ids=[2,3])
        assert doc.state=='posted' and len(target)==1 and target.state=='draft' and target.company_id==A
        assert target.erb_intercompany_source_id==doc and target.amount_total==doc.amount_total==1000000 and not gl(target)
        assert doc._erb_create_counterpart(rules.with_env(env))==target
        assert env['account.move'].search_count([('erb_intercompany_source_id','=',doc.id)])==1
        r.update(invoice_id=doc.id,invoice=doc.name,bill_id=target.id,rule_id=rules.id,amount=doc.amount_total)
        r['checks']['automatic_draft']={'passed':True,'state':'Draft','posted_gl_rows':0,'invoice_gl':gl(doc),'native_finance_user':finance.login}
        r['checks']['replay_one_counterpart']={'passed':True,'count':1}
        env.cr.commit()
        reject('source_reset_guard',lambda:doc.button_draft())
        reject('source_cancel_guard',lambda:doc.button_cancel())
        def mismatch():
            target.invoice_line_ids[0].price_unit=999;target.action_post()
        reject('mismatched_target_blocked',mismatch)
        reject('link_forgery_blocked',lambda:target.write({'erb_intercompany_source_id':False}))
        bad=invoice(KEY+':ROLLBACK');env.cr.commit()
        cls=type(env['account.move']);original=cls.create
        def fail_target(self,values):
            rows=values if isinstance(values,list) else [values]
            if any(v.get('erb_intercompany_source_id') for v in rows):raise UserError('Synthetic target creation failure')
            return original(self,values)
        with patch.object(cls,'create',fail_target):reject('target_failure_atomic_rollback',lambda:bad.action_post())
        assert bad.state=='draft' and not gl(bad) and not env['account.move'].search_count([('erb_intercompany_source_id','=',bad.id)])
        from odoo.addons.erb_intercompany.models.intercompany import _internal,_posting
        assert not _internal.get() and not _posting.get()
        r['checks']['context_flags_reset_after_failure']={'passed':True}
        r['checks']['rollback_readback']={'passed':True,'source_state':'Draft','source_gl_rows':0,'counterparts':0}
        env=admin
        restricted=env['res.users'].search([('login','=','qa-ic-b-only@team.easyrentbali.com')])
        if not restricted:
            groupfield='group_ids' if 'group_ids' in env['res.users']._fields else 'groups_id'
            restricted=env['res.users'].with_context(no_reset_password=True).create({'name':'QA Intercompany B Only','login':'qa-ic-b-only@team.easyrentbali.com','email':False,
                'company_id':3,'company_ids':[(6,0,[3])],groupfield:[(6,0,[env.ref('base.group_user').id,env.ref('account.group_account_invoice').id])]})
        denied=invoice(KEY+':DENIED');env.cr.commit()
        limited=env(user=restricted.id,context={**env.context,'allowed_company_ids':[3]},su=False)
        reject('unauthorized_target_blocked',lambda:denied.with_env(limited).action_post())
        assert denied.state=='draft' and not gl(denied) and not env['account.move'].search_count([('erb_intercompany_source_id','=',denied.id)])
        for owned in [bad.with_env(env),denied]:
            assert owned.state=='draft' and owned.ref.startswith(KEY+':')
            owned.unlink()
        r['checks']['negative_fixture_cleanup']={'passed':True,'owned_drafts_removed':2}
    elif phase=='post':
        finance=env['res.users'].search([('login','=',os.environ.get('IC_APPROVER','finance.operator@team.easyrentbali.com'))]);assert len(finance)==1 and not finance.has_group('base.group_system')
        env=env(user=finance.id,context={**env.context,'allowed_company_ids':[2]},su=False);A,B=env['res.company'].browse(2),env['res.company'].browse(3)
        source_id=r['invoice_id'];target=env['account.move'].browse(r['bill_id'])
        doc=admin['account.move'].browse(source_id)
        if target.state=='draft':target.action_post()
        assert target.state=='posted' and target.amount_residual==doc.amount_residual==1000000
        entries=gl(target);assert len(entries)==2 and all(l['company']=='QA Accounting A' for l in entries)
        assert sum(l['debit'] for l in entries)==sum(l['credit'] for l in entries)==1000000
        r['checks']['finance_approval']={'passed':True,'user':finance.login,'bill_gl':entries,'receivable':doc.amount_residual,'payable':target.amount_residual}
        if finance.company_ids.ids==[2,4] or 3 not in finance.company_ids.ids:
            reject('source_native_read_still_denied',lambda:env['account.move'].browse(source_id).check_access('read'))
        billing_user=admin['res.users'].search([('login','=','finance.operator@team.easyrentbali.com')])
        billing_env=admin(user=billing_user.id,context={**admin.context,'allowed_company_ids':[3]},su=False)
        source_for_b=doc.with_env(billing_env)
        reject('source_only_view_cancel_guard',lambda:source_for_b.button_cancel())
        reject('source_direct_api_reset_blocked',lambda:source_for_b.write({'state':'draft'}))
        reject('source_direct_api_post_blocked',lambda:source_for_b.write({'state':'posted'}))
        reject('source_direct_api_delete_blocked',lambda:source_for_b.unlink())
        ui_target=env['account.move'].search([('company_id','=',2),('invoice_origin','=','INV/2026/00004'),('erb_intercompany_source_id','!=',False)])
        if ui_target:reject('target_direct_api_post_blocked',lambda:ui_target.write({'state':'posted'}))
        reject('posted_counterpart_source_cancel_blocked',lambda:doc.button_cancel())
    else:raise ValueError('Unknown phase')
    assert before==digest();r['source_unchanged']=True
    env.cr.commit();PATH.write_text(json.dumps(r,indent=2,default=str)+'\n');PATH.chmod(0o600)
    print('AUTO_INTERCOMPANY='+json.dumps(r,default=str))
except Exception:
    env.cr.rollback();raise
