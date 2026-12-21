"""Exact new-database dumps and scratch restore; old trials are never stopped."""
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import subprocess
from common import STATE,read_env,DEPLOYMENT_ENV,private_json
from backup_restore import postgres_snapshot,file_run,run,DOCKER


def main():
    state=STATE/'full-gdb-20261218';stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');directory=state/'backups'/stamp;directory.mkdir(parents=True,mode=0o700)
    db='accounting_full_gdb_20261218';values=read_env(DEPLOYMENT_ENV,deployment=True);receipt={'new_database':db,'old_trials_stopped':False,'postgres':postgres_snapshot(directory,'odoo',values['ODOO_DB_USER'],db)}
    dump=directory/'erpnext.sql';receipt['mariadb']=file_run(dump,['exec','accounting-erpnext-mariadb-1','sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb-dump -u root --single-transaction --routines --triggers --events "$1"','sh',db])
    scratch='full_gdb_restore_'+stamp.lower();run(['exec','accounting-erpnext-mariadb-1','sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -e "CREATE DATABASE $1"','sh',scratch])
    with dump.open('rb') as source:
        p=subprocess.run([DOCKER,'exec','-i','accounting-erpnext-mariadb-1','sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root "$1"','sh',scratch],stdin=source,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if p.returncode:raise RuntimeError('New ERP scratch restore failed; retain scratch and dump')
    def counts(name):
        command=['exec','accounting-erpnext-mariadb-1','sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -N "$1" -e "$2"','sh',name];tables=run([*command,'SHOW TABLES']).stdout.decode().splitlines();out=[]
        for offset in range(0,len(tables),100):
            batch=tables[offset:offset+100]
            if any('`' in t or "'" in t for t in batch):raise ValueError('Unexpected table identifier')
            sql=' UNION ALL '.join("SELECT '"+t+"',COUNT(*) FROM `"+t+'`' for t in batch);out+=run([*command,sql]).stdout.decode().splitlines()
        return sorted(out)
    a,b=counts(db),counts(scratch)
    if a!=b:raise ValueError('Restored new ERP table counts differ')
    run(['exec','accounting-erpnext-mariadb-1','sh','-c','MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -e "DROP DATABASE $1"','sh',scratch]);receipt['mariadb'].update(all_table_counts_match=True,restored_tables=len(a),scratch_database_removed=True)
    for app,container,path in [('erpnext','accounting-erpnext-backend-1','/home/frappe/frappe-bench/sites/full-gdb-20261218'),('odoo','accounting-odoo-app-1','/var/lib/odoo/filestore/accounting_full_gdb_20261218')]:
        archive=directory/(app+'-files.tar.gz');receipt[app+'_files']=file_run(archive,['exec',container,'tar','czf','-','-C',path,'.'])
        # Archive integrity plus extraction into owned scratch volume, with an
        # exact file multiset hash compared to the live target folder.
        scratchvol='accounting-'+app+'_full_restore_'+stamp.lower();run(['volume','create',scratchvol])
        with archive.open('rb') as source:
            result=subprocess.run([DOCKER,'run','--rm','-i','--network','none','--memory','256m','-v',scratchvol+':/restore','--entrypoint','tar','nginx:1.29-alpine','xzf','-','-C','/restore'],stdin=source,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if result.returncode:raise RuntimeError('New file restore failed')
        current=run(['exec',container,'sh','-c',r'cd "$1" && find . -type f -exec sha256sum {} \; | sort','sh',path]).stdout
        restored=run(['run','--rm','--network','none','--memory','128m','-v',scratchvol+':/restore:ro','--entrypoint','sh','nginx:1.29-alpine','-c',r'cd /restore && find . -type f -exec sha256sum {} \; | sort']).stdout
        if current!=restored:raise ValueError('New restored files differ')
        run(['volume','rm',scratchvol]);receipt[app+'_files'].update(restored_file_hashes_match=True,scratch_volume_removed=True)
    receipt['restore_verified']=True;receipt['directory']=str(directory);private_json(directory/'receipt.private.json',receipt);private_json(state/'backup-latest.private.json',receipt)
    print('Both new databases and files backup/restores verified; current trials unchanged')


if __name__=='__main__':main()
