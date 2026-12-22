"""Checkpointed hosted BCA QA; independent database, site, Redis and files.

Uses existing cluster capacity and a checksum-verified recovery archive. Never
starts the local original applications or mounts the live sites volume.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import base64
import hashlib
import io
import json
import secrets
import tarfile

from access import Kube, STATE, private_json
from admission import quantity
from manifests import deployment, obj, pvc, resources, service

NAME = 'bca-qa-20261223'
SITE = 'bca-qa-20261223-hosted'
DATABASE = 'accounting_bca_qa_20261223'
HOST = 'bca-qa-erpnext.intra.easyrentbali.com'
NODE = 'hostdzire-worker-3'
CHECKPOINT = STATE.parent / 'sync-20261222/erpnext-bca-hosted-qa.private.json'
BENCH = '/home/frappe/frappe-bench'
# User-approved temporary serial QA profile. Live workloads are unchanged.
QA_MEMORY = {'backend': 768, 'frontend': 64, 'websocket': 64, 'queue': 256, 'cache': 64, 'redis-queue': 96}
QA_REQUEST_MI = sum(QA_MEMORY.values())
QA_CPU = .55


def admit(k):
    node = k.request('/api/v1/nodes/' + NODE)
    status = {row['type']: row['status'] for row in node['status']['conditions']}
    if status.get('Ready') != 'True' or any(status.get(key) != 'False' for key in ('MemoryPressure', 'DiskPressure', 'PIDPressure')):
        raise ValueError('QA node health admission failed')
    reserved = {'memory': 0, 'cpu': 0}
    for pod in k.list('/api/v1/pods'):
        if pod['spec'].get('nodeName') != NODE or pod['status']['phase'] in ('Succeeded', 'Failed'):
            continue
        if pod['metadata']['namespace'] == 'accounting-erpnext' and pod['metadata'].get('labels', {}).get('app.kubernetes.io/name') == NAME:
            raise ValueError('QA already exists; preserve the exact operation checkpoint')
        for key in reserved:
            reserved[key] += max(sum(quantity(c.get('resources', {}).get('requests', {}).get(key, 0)) for c in pod['spec']['containers']),
                max([quantity(c.get('resources', {}).get('requests', {}).get(key, 0)) for c in pod['spec'].get('initContainers', [])] + [0]))
    actual = k.request('/apis/metrics.k8s.io/v1beta1/nodes/' + NODE)['usage']
    free = quantity(node['status']['allocatable']['memory']) - max(reserved['memory'], quantity(actual['memory']))
    if free < (QA_REQUEST_MI + 512) * 1024**2 or quantity(node['status']['allocatable']['cpu']) - reserved['cpu'] < QA_CPU:
        raise ValueError('QA capacity requires a specific decision; no unrelated eviction or extra spending')
    return {'node': NODE, 'free_mi': int(free / 1024**2), 'request_mi': QA_REQUEST_MI, 'reserve_mi': 512,
        'profile': 'approved-temporary-serial', 'cpu': QA_CPU}


def site_archive(source, config):
    """Only static assets and a fresh QA site config; no live files or sessions."""
    output = io.BytesIO()
    with tarfile.open(source, 'r:gz') as original, tarfile.open(fileobj=output, mode='w:gz') as target:
        for member in original:
            name = member.name.removeprefix('./')
            if name == 'apps.txt' and member.isfile():
                data = original.extractfile(member).read(4096)
                apps = data.decode().splitlines()
                if not apps or any(not value.replace('_', '').isalnum() for value in apps if value):
                    raise ValueError('Unexpected installed-apps manifest')
                member.name = name; member.uid = member.gid = 1000
                target.addfile(member, io.BytesIO(data))
                continue
            if not name.startswith('assets/') or '..' in Path(name).parts or member.islnk():
                continue
            if not (member.isfile() or member.isdir() or member.issym()):
                raise ValueError('Unsupported asset member')
            if member.issym() and (not member.linkname.startswith(BENCH + '/apps/') or '..' in Path(member.linkname).parts):
                raise ValueError('Asset link leaves the pinned image apps')
            member.name = name; member.uid = member.gid = 1000
            target.addfile(member, original.extractfile(member) if member.isfile() else None)
        common = {'redis_cache': 'redis://127.0.0.1:6379', 'redis_queue': 'redis://127.0.0.1:6380',
            'redis_socketio': 'redis://127.0.0.1:6380', 'socketio_port': 9000, 'pause_scheduler': 1, 'mute_emails': 1}
        for name, value in [(SITE + '/site_config.json', config), ('common_site_config.json', common)]:
            data = json.dumps(value).encode(); member = tarfile.TarInfo(name); member.size = len(data)
            member.uid = member.gid = 1000; member.mode = 0o600; target.addfile(member, io.BytesIO(data))
    return output.getvalue()


def prepare():
    if CHECKPOINT.exists():
        raise ValueError('Existing QA checkpoint; inspect its exact database/pod state before continuing')
    k = Kube()
    try:
        capacity = admit(k)
        image = json.loads((STATE / 'erpnext-image.private.json').read_text())
        live = k.request('/apis/apps/v1/namespaces/accounting-erpnext/deployments/erpnext')
        if not live['status'].get('readyReplicas') or any(c['image'] != image['image'] for c in live['spec']['template']['spec']['containers']):
            raise ValueError('Pinned ready image differs')
        recovery = json.loads((STATE / 'final-backup-current.private.json').read_text())
        sql = recovery['databases']['erpnext:accounting_full_gdb_20261218']; files = recovery['archives']['erpnext']
        for row in [sql, files]:
            if not recovery['complete'] or not row['scratch_restore_verified'] or hashlib.sha256(Path(row['path']).read_bytes()).hexdigest() != row['sha256']:
                raise ValueError('Checksum-verified scratch-restored recovery source required')
        password = secrets.token_hex(32)
        receipt = {'operation_id': NAME, 'database': DATABASE, 'site': SITE, 'host': HOST,
            'image': image['image'], 'image_source': image['source_commit'], 'capacity': capacity,
            'backup_sha256': sql['sha256'], 'created_at': datetime.now(timezone.utc).isoformat(),
            'incremental_cost_forecast_usd': .10, 'live_financial_writes': False, 'stage': 'prepared', 'qa_password': password}
        def record(stage):
            receipt['stage'] = stage; private_json(CHECKPOINT, receipt)
        record('prepared')
        def db(script, content=None):
            return k.kubectl(['-n', 'accounting-erpnext', 'exec', '-i', 'deployment/mariadb', '--', 'bash', '-c', script], input=content, capture_output=True)
        existing = db('MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb -u root -N -e "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME=\'' + DATABASE + '\'"')
        if existing.stdout.strip():
            raise ValueError('Existing QA schema; preserve it instead of restoring again')
        record('database_create_dispatched')
        ddl = f"CREATE DATABASE `{DATABASE}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;CREATE USER '{DATABASE}'@'%' IDENTIFIED BY '{password}';GRANT ALL ON `{DATABASE}`.* TO '{DATABASE}'@'%';"
        db('MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb -u root', ddl.encode()); record('database_created')
        remote = '/tmp/' + NAME + '.sql.gz'
        with Path(sql['path']).open('rb') as stream:
            for offset in range(0, sql['bytes'], 512 * 1024):
                content = stream.read(512 * 1024)
                command = 'set -eu; n=0; if test -f "$1"; then n=$(stat -c%s "$1"); fi; test "$n" = "$2"; umask 077; base64 -d >> "$1"; stat -c%s "$1"'
                r = k.kubectl(['-n', 'accounting-erpnext', 'exec', '-i', 'deployment/mariadb', '--', 'bash', '-c', command, 'sh', remote, str(offset)], input=base64.b64encode(content), capture_output=True)
                if int(r.stdout.strip()) != offset + len(content): raise ValueError('Incomplete QA transfer; retain exact offset')
        if db('sha256sum ' + remote).stdout.decode().split()[0] != sql['sha256']:
            raise ValueError('Transferred QA backup differs')
        record('restore_dispatched')
        db('set -o pipefail; gzip -dc ' + remote + ' | MYSQL_PWD="$MARIADB_ROOT_PASSWORD" mariadb -u root ' + DATABASE)
        record('restored')
        config = {'db_name': DATABASE, 'db_user': DATABASE, 'db_password': password, 'db_type': 'mariadb', 'db_host': 'mariadb',
            'host_name': 'https://' + HOST, 'pause_scheduler': 1, 'mute_emails': 1, 'disable_website_cache': 1,
            'developer_mode': 0, 'allow_tests': 0, 'erb_bca_allow_samples': 1}
        archive = site_archive(files['path'], config)
        nginx = 'server { listen 8080; server_name _; absolute_redirect off; client_max_body_size 12m; root ' + BENCH + '/sites; location /assets {try_files $uri =404;} location / {proxy_pass http://127.0.0.1:8000;proxy_set_header X-Frappe-Site-Name ' + SITE + ';proxy_set_header Host $host;proxy_set_header X-Forwarded-Proto https;} }'
        k.apply(obj('erpnext', 'ConfigMap', NAME, {'data': {'nginx.conf': nginx}}))
        redis_image = k.request('/apis/apps/v1/namespaces/accounting-erpnext/deployments/redis-cache')['spec']['template']['spec']['containers'][0]['image']
        # Private source attachments must survive stopping this temporary pod.
        # This dedicated Retain claim never mounts the live sites claim.
        k.apply(pvc('erpnext', NAME + '-sites', '512Mi'))
        volumes = [{'name': 'sites', 'persistentVolumeClaim': {'claimName': NAME + '-sites'}}, {'name': 'config', 'configMap': {'name': NAME}},
            *[{'name': name, 'emptyDir': {'sizeLimit': '64Mi'}} for name in ['nginx-body', 'nginx-log', 'nginx-run']]]
        mount = [{'name': 'sites', 'mountPath': BENCH + '/sites'}]
        wait = 'while ! test -f sites/.qa-ready; do sleep 1; done; exec '
        commands = {
            'backend': (wait + BENCH + '/env/bin/gunicorn --chdir=' + BENCH + '/sites --bind=0.0.0.0:8000 --workers=1 --threads=2 --worker-class=gthread --timeout=120 frappe.app:application', '300m', '768Mi', '2Gi'),
            'frontend': ('nginx -g "daemon off;"', '50m', '64Mi', '256Mi'),
            'websocket': (wait + 'node apps/frappe/socketio.js', '50m', '64Mi', '384Mi'),
            'queue': (wait + 'bench worker --queue short,default,long', '150m', '256Mi', '1Gi')}
        containers = []
        for name, (command, cpu, memory, limit) in commands.items():
            container = {'name': name, 'image': image['image'], 'workingDir': BENCH, 'command': ['sh', '-c', command],
                'volumeMounts': list(mount), 'resources': resources(cpu, memory, limit, '2')}
            if name == 'frontend':
                container['volumeMounts'] += [{'name': 'config', 'mountPath': '/etc/nginx/conf.d/frappe.conf', 'subPath': 'nginx.conf', 'readOnly': True},
                    *[{'name': name, 'mountPath': path} for name, path in [('nginx-body', '/var/lib/nginx'), ('nginx-log', '/var/log/nginx'), ('nginx-run', '/run')]]]
                container['ports'] = [{'containerPort': 8080}]
                container['readinessProbe'] = {'httpGet': {'path': '/login', 'port': 8080}, 'periodSeconds': 5, 'failureThreshold': 12}
            containers.append(container)
        for name, port, mem in [('cache', 6379, '64Mi'), ('redis-queue', 6380, '96Mi')]:
            containers.append({'name': name, 'image': redis_image, 'args': ['redis-server', '--port', str(port), '--bind', '127.0.0.1', '--save', '', '--appendonly', 'no'],
                'resources': resources('0', mem, '384Mi', '500m')})
        k.apply(deployment('erpnext', NAME, containers, volumes, NODE, {'runAsUser': 1000, 'runAsGroup': 1000, 'fsGroup': 1000}))
        k.apply(service('erpnext', NAME, 8080)); record('pod_prepared')
        k.kubectl(['-n', 'accounting-erpnext', 'wait', '--for=jsonpath={.status.phase}=Running', 'pod', '-l', 'app.kubernetes.io/name=' + NAME, '--timeout=90s'], capture_output=True)
        k.kubectl(['-n', 'accounting-erpnext', 'exec', '-i', 'deployment/' + NAME, '-c', 'backend', '--', 'tar', 'xzf', '-', '-C', BENCH + '/sites'], input=archive, capture_output=True)
        record('site_prepared')
        print('Isolated ERPNext QA schema, role, sites, Redis and workers prepared; seed before enabling HTTP')
    finally:
        k.close()


if __name__ == '__main__':
    prepare()
