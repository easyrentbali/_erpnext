"""Apply the user-requested native Indonesian default without financial writes."""
import json
from pathlib import Path
import frappe

frappe.init(site='erpnext-trial.easyrentbali.com',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
try:
    assert frappe.db.exists('Language','id') and frappe.db.exists('Language','en')
    language=frappe.get_doc('Language','id');language.enabled=1;language.save()
    settings=frappe.get_single('System Settings');settings.language='id';settings.save()
    users=frappe.get_all('User',filters={'enabled':1,'user_type':'System User'},pluck='name')
    before={user:frappe.db.get_value('User',user,'language') for user in users}
    for user in users:
        document=frappe.get_doc('User',user);document.language='id';document.save()
        frappe.clear_cache(user=user)
    frappe.db.commit()
    from frappe.translate import get_all_translations,clear_cache
    clear_cache()
    translations=get_all_translations('id')
    samples={s:translations.get(s,s) for s in ['Save','Cancel','Sales Invoice','Purchase Invoice','Company','Language']}
    assert samples['Save']!='Save' and len(translations)>1000
    result={'passed':True,'system_default':'id','user_count':len(users),'user_languages':{user:frappe.db.get_value('User',user,'language') for user in users},
            'before':before,'translation_entries':len(translations),'sample_terms':samples,'english_available':True,'financial_writes':False}
    path=Path('/home/frappe/frappe-bench/sites/.accounting-inputs/indonesian-language.json');path.write_text(json.dumps(result,indent=2)+'\n');path.chmod(0o600)
    print('LANGUAGE='+json.dumps(result))
finally:frappe.destroy()
