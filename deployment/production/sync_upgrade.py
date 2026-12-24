"""Checkpointed addon/schema upgrade; never initialize/import/post business records."""
from datetime import datetime, timezone
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import re
import sys
from access import Kube, STATE, TRIAL, private_json
from admission import run as admit
from final_backup import scale
from manifests import applications, restore_pod, volume, mount, resources
from common import read_env, DEPLOYMENT_ENV

ERP_SETUP = '''import frappe,json
frappe.init(site='full-gdb-20261218',sites_path='/home/frappe/frappe-bench/sites');frappe.connect();frappe.set_user('Administrator')
try:
 assert frappe.conf.db_name=='accounting_full_gdb_20261218' and frappe.conf.pause_scheduler and frappe.conf.mute_emails
 tables=['GL Entry','Sales Invoice','Purchase Invoice','Payment Entry','Journal Entry']
 before={name:frappe.db.count(name)for name in tables}
 from easyrent_multicompany.booking_sync_install import setup as setup_sync
 from easyrent_multicompany.bca_install import setup as setup_bca
 from easyrent_multicompany.navigation import setup_sidebar
 setup_sync();setup_bca();setup_sidebar()
 after={name:frappe.db.count(name)for name in tables};assert before==after,'Financial rows changed during metadata installation'
 frappe.db.commit()
 print('SYNC_MODULE_SETUP='+json.dumps({'site':frappe.local.site,'financial_counts':after,'doctypes':[name for name in ['ERB Booking Sync','ERB Sync Mapping','ERB Sync Company','ERB BCA Review']if frappe.db.exists('DocType',name)]}))
finally:frappe.destroy()
'''

def validate_source(app, image, backup):
    if app not in ('odoo', 'erpnext') or not re.fullmatch(r'ghcr[.]io/easyrentbali/' + re.escape(app) + r'@sha256:[a-f0-9]{64}', image['image']):
        raise ValueError('Exact accounting application/image required')
    if not backup.get('complete') or not backup.get('applications_resumed'):
        raise ValueError('Complete matched backup and restore proof required')
    created = datetime.fromisoformat(backup['created_at'])
    if (datetime.now(timezone.utc) - created).total_seconds() > 7200:
        raise ValueError('Capture a fresh recovery point before schema installation')
    if len(backup['databases']) != 4 or len(backup['archives']) != 2 or not all(
        row.get('scratch_restore_verified') for row in [*backup['databases'].values(), *backup['archives'].values()]):
        raise ValueError('Matched database/attachment restore evidence is incomplete')
    return image['image']


def odoo_controls(k):
    values = read_env(DEPLOYMENT_ENV, deployment=True)
    query = "SELECT json_build_object('moves',(SELECT count(*) FROM account_move),'lines',(SELECT count(*) FROM account_move_line),'payments',(SELECT count(*) FROM account_payment),'allocations',(SELECT count(*) FROM account_partial_reconcile),'modules',(SELECT json_object_agg(name,state) FROM ir_module_module WHERE name IN ('erb_booking_sync','erb_bca_statement')))"
    result = k.kubectl(['-n','accounting-odoo','exec','deployment/postgres','--','psql','-U',values['ODOO_DB_USER'],'-d','accounting_full_gdb_20261218','-Atc',query], capture_output=True, text=True)
    return json.loads(result.stdout)


def upgrade_checkpoint(app, operation):
    if app not in ('odoo', 'erpnext') or not isinstance(operation, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{7,79}', operation):
        raise ValueError('Use an explicit bounded upgrade operation identity')
    return STATE / ('sync-upgrade-' + operation + '-' + app + '.private.json')


def migrate(app, operation='20261223', upgrade=False):
    image = json.loads((STATE / (app + '-image.private.json')).read_text())
    backup = json.loads((STATE / 'final-backup-current.private.json').read_text())
    digest = validate_source(app, image, backup)
    placement = json.loads((STATE / 'admission.private.json').read_text())['candidate_placement']
    checkpoint = upgrade_checkpoint(app, operation)
    if checkpoint.exists():
        raise ValueError('An upgrade identity already exists; inspect its exact stage and native effects before recovery')
    admit()
    receipt = {'operation_id': 'sync-upgrade-' + operation + '-' + app, 'module_action': 'upgrade' if upgrade else 'install', 'created_at': datetime.now(timezone.utc).isoformat(),
        'app': app, 'image': digest, 'image_source': image['source_commit'], 'backup': backup['path'],
        'stage': 'prepared', 'financial_imports': False, 'financial_postings': False}
    private_json(checkpoint, receipt)
    k = Kube(); namespace = 'accounting-' + app
    def record(stage):
        receipt['stage'] = stage; receipt['updated_at'] = datetime.now(timezone.utc).isoformat(); private_json(checkpoint, receipt)
    try:
        current = k.request('/apis/apps/v1/namespaces/' + namespace + '/deployments/' + app)
        if current['spec']['replicas'] != 1 or not current['status'].get('readyReplicas'):
            raise ValueError('Existing application must be healthy before upgrade')
        receipt['old_image'] = current['spec']['template']['spec']['containers'][0]['image']
        record('quiescing')
        scale(k, app, app, 0)
        k.kubectl(['-n', namespace, 'wait', '--for=delete', 'pod', '-l', 'app.kubernetes.io/name=' + app, '--timeout=180s'], capture_output=True)
        staging = restore_pod(app, digest, placement[app + '-app'])
        container = staging['spec']['template']['spec']['containers'][0]
        container['resources'] = resources('500m', '1Gi', '2Gi', '2') if app == 'erpnext' else resources('450m', '1440Mi', '3Gi', '2')
        container['volumeMounts'][0]['mountPath'] = '/home/frappe/frappe-bench/sites' if app == 'erpnext' else '/var/lib/odoo'
        if app == 'odoo':
            staging['spec']['template']['spec']['volumes'].append({'name': 'runtime', 'secret': {'secretName': 'runtime', 'items': [{'key': 'odoo.conf', 'path': 'odoo.conf'}], 'defaultMode': 0o444}})
            container['volumeMounts'].append(mount('runtime', '/run/odoo', True))
        k.apply(staging)
        k.kubectl(['-n', namespace, 'rollout', 'status', 'deployment/restore', '--timeout=240s'], capture_output=True)
        if app == 'odoo': receipt['financial_controls_before'] = odoo_controls(k)
        record('installing_native_metadata')
        command = ['/home/frappe/frappe-bench/env/bin/python', '-c', ERP_SETUP] if app == 'erpnext' else [
            'odoo', '--config=/run/odoo/odoo.conf', '--no-http', '--stop-after-init', '-d', 'accounting_full_gdb_20261218', '-u' if upgrade else '-i', 'erb_booking_sync,erb_bca_statement']
        log = checkpoint.with_suffix('.log')
        with log.open('wb') as stream:
            log.chmod(0o600)
            k.kubectl(['-n', namespace, 'exec', 'deployment/restore', '--', *command], stdout=stream, stderr=subprocess.STDOUT)
        receipt['native_install_log_sha256'] = hashlib.sha256(log.read_bytes()).hexdigest()
        if app == 'odoo':
            after = odoo_controls(k); before = receipt['financial_controls_before']
            assert all(after[key] == before[key] for key in ('moves','lines','payments','allocations')), 'Financial counts changed during module installation'
            assert all(after['modules'].get(name) == 'installed' for name in ['erb_booking_sync','erb_bca_statement'])
            receipt['financial_controls_after'] = after
        record('native_metadata_installed')
        scale(k, app, 'restore', 0)
        k.kubectl(['-n', namespace, 'wait', '--for=delete', 'pod', '-l', 'app.kubernetes.io/name=restore', '--timeout=180s'], capture_output=True)
        for manifest in applications(app, digest, placement): k.apply(manifest)
        record('starting_exact_image')
        k.kubectl(['-n', namespace, 'rollout', 'status', 'deployment/' + app, '--timeout=240s'], capture_output=True)
        current = k.request('/apis/apps/v1/namespaces/' + namespace + '/deployments/' + app)
        assert current['spec']['template']['spec']['containers'][0]['image'] == digest
        receipt['generation'] = current['metadata']['generation']; record('ready_native_acceptance_pending')
        print(app + ' addon image is ready; connectors remain unconfigured pending native/hosted acceptance')
    finally:
        k.close()

if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('app', choices=['odoo', 'erpnext']); parser.add_argument('--operation-id', default='20261223'); parser.add_argument('--upgrade', action='store_true'); args = parser.parse_args(); migrate(args.app, args.operation_id, args.upgrade)
