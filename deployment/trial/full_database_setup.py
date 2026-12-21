"""Create only the explicitly named new full-import databases; preserve trials."""
import json
from pathlib import Path
import subprocess
from common import STATE,read_env,DEPLOYMENT_ENV,private_json

DOCKER=str(Path(__file__).parent/'bin/docker')
SITE='full-gdb-20261218'
ERP_DB='accounting_full_gdb_20261218'
ODOO_DB='accounting_full_gdb_20261218'


def run():
    values=read_env(DEPLOYMENT_ENV,deployment=True);out=STATE/'full-gdb-20261218';out.mkdir(mode=0o700,exist_ok=True)
    code='''import json,sys,subprocess
from pathlib import Path
v=json.load(sys.stdin);site='full-gdb-20261218';target=Path('sites')/site
if target.exists():
 config=json.loads((target/'site_config.json').read_text());assert config['db_name']=='accounting_full_gdb_20261218';print('Existing owned site reused')
else:
 subprocess.run(['bench','new-site',site,'--db-name','accounting_full_gdb_20261218','--mariadb-user-host-login-scope=%','--db-root-username','root','--db-root-password',v['root'],'--admin-password',v['admin'],'--install-app','erpnext'],check=True)
for app in ['erpnext_indonesia_localization','easyrent_multicompany']:
 subprocess.run(['bench','--site',site,'install-app',app],check=True)
for key,value in [('host_name','https://erpnext-trial.easyrentbali.com'),('mute_emails','1'),('enable_scheduler','0')]:subprocess.run(['bench','--site',site,'set-config',key,value],check=True)
subprocess.run(['bench','--site',site,'disable-scheduler'],check=True)
print('New ERP site ready; original site untouched')
'''
    script=out/'erp-create.private.py';script.write_text(code);script.chmod(0o600)
    subprocess.run([DOCKER,'cp',str(script),'accounting-erpnext-backend-1:/tmp/full-gdb-site-create.py'],check=True,capture_output=True)
    with (out/'create-erp.private.log').open('w') as log:
        r=subprocess.run([DOCKER,'exec','-i','accounting-erpnext-backend-1','/home/frappe/frappe-bench/env/bin/python','/tmp/full-gdb-site-create.py'],input=json.dumps({'root':values['ERP_DB_ROOT_PASSWORD'],'admin':values['ERP_ADMIN_PASSWORD']}),text=True,stdout=log,stderr=subprocess.STDOUT)
    if r.returncode:raise RuntimeError('New ERP site setup failed; inspect private log')
    from prepare_odoo import MODULES
    modules=['base','account','l10n_id','l10n_id_efaktur_coretax',*MODULES,'erb_intercompany']
    with (out/'create-odoo.private.log').open('w') as log:
        r=subprocess.run([DOCKER,'exec','accounting-odoo-app-1','odoo','--no-http','--stop-after-init','--workers=0','--max-cron-threads=0','-d',ODOO_DB,'--without-demo=all','-i',','.join(dict.fromkeys(modules))],stdout=log,stderr=subprocess.STDOUT)
    if r.returncode:raise RuntimeError('New Odoo database initialization failed; inspect private log')
    private_json(out/'targets.private.json',{'erpnext':{'site':SITE,'database':ERP_DB},'odoo':{'database':ODOO_DB},'existing_trials_modified':False,'new_targets_initialized':True})
    print('Both new full-import targets initialized; existing trials preserved')


if __name__=='__main__':run()
