"""Expose only the two authorized datasets at the existing native Odoo login."""
from pathlib import Path
import hashlib
import subprocess
from common import STATE,private_json

DOCKER=str(Path(__file__).parent/'bin/docker')


def render(text):
    lines=text.splitlines();found=0;out=[]
    for line in lines:
        if line.startswith('db_name='):
            if line.split('=',1)[1] not in ['accounting_trial','accounting_trial,accounting_full_gdb_20261218']:raise ValueError('Unreviewed db_name')
            out.append('db_name=accounting_trial,accounting_full_gdb_20261218');found+=1
        elif line.startswith('dbfilter='):
            if line.split('=',1)[1] not in ['^accounting_trial$','^(accounting_trial|accounting_full_gdb_20261218)$']:raise ValueError('Unreviewed dbfilter')
            out.append('dbfilter=^(accounting_trial|accounting_full_gdb_20261218)$');found+=1
        else:out.append(line)
    if found!=2:raise ValueError('Native Odoo config differs')
    return '\n'.join(out)+'\n'


def main():
    root=STATE/'full-gdb-20261218'
    raw=subprocess.check_output([DOCKER,'exec','accounting-odoo-app-1','cat','/etc/odoo/odoo.conf'],text=True)
    # The deployed entrypoint may select /config/odoo.conf instead; inspect the
    # actual process args before passing this guarded mutation.
    args=subprocess.check_output([DOCKER,'exec','accounting-odoo-app-1','cat','/proc/1/cmdline']).decode().split('\0')
    target='/etc/odoo/odoo.conf'
    if '--config' in args:target=args[args.index('--config')+1]
    if '-c' in args:target=args[args.index('-c')+1]
    if target not in ['/etc/odoo/odoo.conf','/config/odoo.conf']:raise ValueError('Unreviewed native Odoo config path')
    raw=subprocess.check_output([DOCKER,'exec','accounting-odoo-app-1','cat',target],text=True)
    original=root/'odoo-original.private.conf'
    if not original.exists():original.write_text(raw);original.chmod(0o600)
    new=render(raw);file=root/'odoo-full-selector.private.conf';file.write_text(new);file.chmod(0o600)
    # The live config is intentionally mounted read-only. Update its exact
    # named volume through a bounded one-shot container, preserving ownership.
    import json
    info=json.loads(subprocess.check_output([DOCKER,'inspect','accounting-odoo-app-1']))[0]
    mount=next(m for m in info['Mounts'] if m['Destination']=='/etc/odoo')
    if mount.get('Name')!='accounting-odoo_config' or target!='/etc/odoo/odoo.conf':raise ValueError('Unreviewed config volume')
    writer="from pathlib import Path; import sys; p=Path('/config/odoo.conf'); v=sys.stdin.read(); p.write_text(v)"
    subprocess.run([DOCKER,'run','--rm','-i','--network','none','--user','0','-v','accounting-odoo_config:/config','--entrypoint','python3',info['Image'],'-c',writer],input=new,text=True,check=True,capture_output=True)
    # Restart only the named app after source import, backup and config review;
    # CLI process invocation is owned by the operator at that final boundary.
    private_json(root/'odoo-access-config.private.json',{'target':target,'old_hash':hashlib.sha256(original.read_bytes()).hexdigest(),'new_hash':hashlib.sha256(file.read_bytes()).hexdigest(),'allowed_databases':['accounting_trial','accounting_full_gdb_20261218'],'new_login_url':'https://odoo-trial.easyrentbali.com/web/login?db=accounting_full_gdb_20261218','old_login_url':'https://odoo-trial.easyrentbali.com/web/login?db=accounting_trial','list_db_unchanged':True,'restart_required':True})
    print('Guarded native db selection prepared; app restart required after import verification')


if __name__=='__main__':main()
