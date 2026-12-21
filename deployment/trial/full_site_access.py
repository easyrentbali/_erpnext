"""Allow an explicit new-database selector on the existing trial ERP host."""
from pathlib import Path
import hashlib
import json
import subprocess
from common import STATE,private_json

HERE=Path(__file__).parent;DOCKER=str(HERE/'bin/docker');OLD='erpnext-trial.easyrentbali.com';NEW='full-gdb-20261218'


def render(original):
    if 'map $cookie_accounting_site $accounting_frappe_site' in original:return original
    if original.count('proxy_set_header X-Frappe-Site-Name '+OLD+';')!=2:raise ValueError('Unexpected reviewed nginx site template')
    mapping='map $cookie_accounting_site $accounting_frappe_site {\n    default '+OLD+';\n    "'+NEW+'" '+NEW+';\n}\n\n'
    config=mapping+original.replace('proxy_set_header X-Frappe-Site-Name '+OLD+';','proxy_set_header X-Frappe-Site-Name $accounting_frappe_site;')
    config=config.replace('/'+OLD+'/$1','/$accounting_frappe_site/$1').replace('/'+OLD+'/public/$uri','/$accounting_frappe_site/public/$uri')
    marker='\tlocation /assets {'
    if config.count(marker)!=1:raise ValueError('Unexpected assets location')
    selectors='''    location = /full-data {
        add_header Set-Cookie "accounting_site=full-gdb-20261218; Path=/; HttpOnly; Secure; SameSite=Lax" always;
        add_header Set-Cookie "sid=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax" always;
        return 302 /login;
    }
    location = /original-trial {
        add_header Set-Cookie "accounting_site=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax" always;
        add_header Set-Cookie "sid=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax" always;
        return 302 /login;
    }
'''
    return config.replace(marker,selectors+marker)


def main():
    out=STATE/'full-gdb-20261218';current=subprocess.check_output([DOCKER,'exec','accounting-erpnext-frontend-1','cat','/etc/nginx/conf.d/frappe.conf'],text=True)
    backup=out/'nginx-original.conf'
    if not backup.exists():backup.write_text(current)
    expected=render(backup.read_text())
    if current not in [backup.read_text(),expected]:raise ValueError('Unrelated nginx changes require reconciliation')
    file=out/'nginx-full-selector.conf';file.write_text(expected)
    subprocess.run([DOCKER,'cp',str(file),'accounting-erpnext-frontend-1:/etc/nginx/conf.d/frappe.conf'],check=True,capture_output=True)
    check=subprocess.run([DOCKER,'exec','accounting-erpnext-frontend-1','nginx','-t'],capture_output=True,text=True)
    if check.returncode:
        subprocess.run([DOCKER,'cp',str(backup),'accounting-erpnext-frontend-1:/etc/nginx/conf.d/frappe.conf'],check=True,capture_output=True);raise RuntimeError('Nginx validation failed; original restored')
    subprocess.run([DOCKER,'exec','accounting-erpnext-frontend-1','nginx','-s','reload'],check=True,capture_output=True)
    private_json(out/'erp-site-selector.private.json',{'original_sha256':hashlib.sha256(backup.read_bytes()).hexdigest(),'new_config_sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'default_site':OLD,'new_site':NEW,'new_url':'https://'+OLD+'/full-data','original_url':'https://'+OLD+'/original-trial','native_auth_required':True,'current_trial_default_preserved':True,'dns_changed':False,'reapply_after_frontend_recreation':'python3 infrastructure/deploy/accounting-trial/full_site_access.py'})
    print('New ERP dataset selector deployed; default/original trial preserved')


if __name__=='__main__':main()
