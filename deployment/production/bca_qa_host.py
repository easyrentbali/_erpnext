"""Checkpointed hosted BCA QA; independent database, site, Redis and files.

Uses existing cluster capacity and a checksum-verified recovery archive. Never
starts the local original applications or mounts the live sites volume.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import ast
import base64
import hashlib
import io
import json
import secrets
import tarfile

from access import Kube, STATE, private_json
from admission import quantity, active_node_pods
from manifests import deployment, obj, pvc, resources, service
from cloudflare import Cloudflare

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
# Reserve image pull/unpack and temporary QA files before kubelet's 10% disk
# eviction threshold. A healthy DiskPressure condition alone is retrospective.
QA_DISK_GROWTH_BYTES = 6 * 1024**3


def recovery_ready(recovery):
    if not recovery.get('complete') or not recovery.get('applications_resumed'):
        raise ValueError('Complete recovery and resumed live applications required before QA admission')
    if not all(recovery.get('application_runtime', {}).get(app, {}).get('replicas') == 1 for app in ('erpnext', 'odoo')):
        raise ValueError('QA profile requires the reviewed single-replica live workloads')


def reviewed_image_growth(node, proof):
    """Use measured new layers only while the exact prior image is cached."""
    if not proof:
        return QA_DISK_GROWTH_BYTES
    from datetime import datetime, timezone
    import re
    images = {name for image in node['status'].get('images', []) for name in image['names']}
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(proof['observed_at'])).total_seconds()
    layers = proof['layers']
    if (proof['node'] != NODE or proof['old_image'] not in images or not 0 <= age <= 300
            or not re.fullmatch(r'ghcr\.io/easyrentbali/erpnext@sha256:[a-f0-9]{64}', proof['new_image'])
            or not layers or len(layers) > 8):
        raise ValueError('Fresh exact cached-image footprint required for smaller QA disk profile')
    measured = sum(row['uncompressed_bytes'] for row in layers)
    if any(not isinstance(row['uncompressed_bytes'], int) or row['uncompressed_bytes'] <= 0 for row in layers) or measured != proof['uncompressed_bytes'] or not 0 < measured <= 128 * 1024**2:
        raise ValueError('Measured image growth exceeds the reviewed small replacement profile')
    required = max(64 * 1024**2, measured * 2 + 32 * 1024**2)
    if proof['required_growth_budget_bytes'] != required:
        raise ValueError('Image replacement must preserve growth uncertainty and metadata reserve')
    return required


def admit(k, *, image_footprint=None):
    node = k.request('/api/v1/nodes/' + NODE)
    status = {row['type']: row['status'] for row in node['status']['conditions']}
    if status.get('Ready') != 'True' or any(status.get(key) != 'False' for key in ('MemoryPressure', 'DiskPressure', 'PIDPressure')):
        raise ValueError('QA node health admission failed')
    disk_growth = reviewed_image_growth(node, image_footprint)
    reserved = {'memory': 0, 'cpu': 0}
    for pod in active_node_pods(k, NODE):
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
    storage = k.request('/api/v1/nodes/' + NODE + '/proxy/stats/summary')['node']
    disk = {}
    for label, fs in [('node', storage.get('fs')), ('images', storage.get('runtime', {}).get('imageFs'))]:
        if not fs or not fs.get('capacityBytes') or 'availableBytes' not in fs:
            raise ValueError('Current node and image filesystem headroom required before QA')
        threshold = max(fs['capacityBytes'] // 10, 1024**3)
        if fs['availableBytes'] < threshold + disk_growth:
            raise ValueError('QA disk admission failed; preserve workloads and request a specific capacity decision')
        disk[label] = {'available_bytes': fs['availableBytes'], 'threshold_bytes': threshold,
            'qa_growth_budget_bytes': disk_growth}
    return {'node': NODE, 'free_mi': int(free / 1024**2), 'request_mi': QA_REQUEST_MI, 'reserve_mi': 512,
        'profile': 'approved-temporary-serial', 'cpu': QA_CPU, 'disk': disk}


def site_archive(source, config):
    """Only static assets and a fresh QA site config; no live files or sessions."""
    output = io.BytesIO()
    with tarfile.open(source, 'r:gz') as original, tarfile.open(fileobj=output, mode='w:gz') as target:
        has_assets = False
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
            has_assets = True
            target.addfile(member, original.extractfile(member) if member.isfile() else None)
        if not has_assets:
            # Logical recovery archives omit generated assets. Resolve those
            # from the exact retained application image, never live sites.
            member = tarfile.TarInfo('assets'); member.type = tarfile.SYMTYPE
            member.linkname = BENCH + '/assets'; member.uid = member.gid = 1000
            target.addfile(member)
        common = {'redis_cache': 'redis://127.0.0.1:6379', 'redis_queue': 'redis://127.0.0.1:6380',
            'redis_socketio': 'redis://127.0.0.1:6380', 'socketio_port': 9000, 'pause_scheduler': 1, 'mute_emails': 1}
        # Frappe opens its site logger while connecting, before any seed can
        # run. Empty QA directories are required even though live files are
        # deliberately excluded from this isolated archive.
        for name in ['logs', 'private/files', 'public/files']:
            member = tarfile.TarInfo(SITE + '/' + name)
            member.type = tarfile.DIRTYPE; member.mode = 0o700
            member.uid = member.gid = 1000; target.addfile(member)
        for name, value in [(SITE + '/site_config.json', config), ('common_site_config.json', common)]:
            data = json.dumps(value).encode(); member = tarfile.TarInfo(name); member.size = len(data)
            member.uid = member.gid = 1000; member.mode = 0o600; target.addfile(member, io.BytesIO(data))
    return output.getvalue()


def prepare():
    if CHECKPOINT.exists():
        raise ValueError('Existing QA checkpoint; inspect its exact database/pod state before continuing')
    k = Kube()
    try:
        recovery = json.loads((STATE / 'final-backup-current.private.json').read_text())
        recovery_ready(recovery)
        for app in ('erpnext', 'odoo'):
            current = k.request('/apis/apps/v1/namespaces/accounting-' + app + '/deployments/' + app)
            if current['spec']['replicas'] != 1 or current.get('status', {}).get('readyReplicas') != 1:
                raise ValueError('Both live applications must be Ready before QA admission')
        capacity = admit(k)
        image = json.loads((STATE / 'erpnext-image.private.json').read_text())
        live = k.request('/apis/apps/v1/namespaces/accounting-erpnext/deployments/erpnext')
        if not live['status'].get('readyReplicas') or any(c['image'] != image['image'] for c in live['spec']['template']['spec']['containers']):
            raise ValueError('Pinned ready image differs')
        sql = recovery['databases']['erpnext:accounting_full_gdb_20261218']; files = recovery['archives']['erpnext']
        for row in [sql, files]:
            if not recovery['complete'] or not row['scratch_restore_verified'] or hashlib.sha256(Path(row['path']).read_bytes()).hexdigest() != row['sha256']:
                raise ValueError('Checksum-verified scratch-restored recovery source required')
        password = secrets.token_hex(32)
        receipt = {'operation_id': NAME, 'database': DATABASE, 'site': SITE, 'host': HOST,
            'image': image['image'], 'image_source': image['source_commit'], 'capacity': capacity,
            'backup_sha256': sql['sha256'], 'backup_path': recovery['path'], 'created_at': datetime.now(timezone.utc).isoformat(),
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
        print('Isolated QA resources retained; use finish-site after the exact pod reaches Running')
    finally:
        k.close()


def finish_site():
    receipt = json.loads(CHECKPOINT.read_text())
    if receipt['site'] != SITE or receipt['database'] != DATABASE or receipt['stage'] != 'pod_prepared':
        raise ValueError('Only the exact unseeded QA pod checkpoint may receive its site files')
    recovery = json.loads((Path(receipt['backup_path']) / 'receipt.private.json').read_text())
    recovery_ready(recovery)
    if recovery['databases']['erpnext:accounting_full_gdb_20261218']['sha256'] != receipt['backup_sha256']:
        raise ValueError('Retained recovery identity differs; do not recopy or recreate anything')
    files = recovery['archives']['erpnext']
    if not files['scratch_restore_verified'] or hashlib.sha256(Path(files['path']).read_bytes()).hexdigest() != files['sha256']:
        raise ValueError('Retained source bundle differs')
    k = Kube()
    try:
        pods = [p for p in k.list('/api/v1/namespaces/accounting-erpnext/pods?labelSelector=app.kubernetes.io/name%3D' + NAME)
            if p['status']['phase'] not in ('Failed', 'Succeeded')]
        if len(pods) != 1 or pods[0]['status']['phase'] != 'Running':
            raise ValueError('Exact QA pod is not Running; retain it and inspect events instead of recreating resources')
        if any(c['image'] not in (receipt['image'],) for c in pods[0]['spec']['containers'] if c['name'] not in ('cache', 'redis-queue')):
            raise ValueError('QA application image differs')
        config = {'db_name': DATABASE, 'db_user': DATABASE, 'db_password': receipt['qa_password'], 'db_type': 'mariadb', 'db_host': 'mariadb',
            'host_name': 'https://' + HOST, 'pause_scheduler': 1, 'mute_emails': 1, 'disable_website_cache': 1,
            'developer_mode': 0, 'allow_tests': 0, 'erb_bca_allow_samples': 1}
        archive = site_archive(files['path'], config)
        receipt['stage'] = 'site_copy_dispatched'; private_json(CHECKPOINT, receipt)
        k.kubectl(['-n', 'accounting-erpnext', 'exec', '-i', 'deployment/' + NAME, '-c', 'backend', '--',
            'tar', 'xzf', '-', '-C', BENCH + '/sites'], input=archive, capture_output=True)
        receipt['stage'] = 'site_prepared'; private_json(CHECKPOINT, receipt)
        print('Exact retained QA pod received isolated site files; seed before enabling HTTP')
    finally:
        k.close()


def resume_pod():
    """Only resume the unchanged retained pre-seed pod after fresh admission."""
    receipt = json.loads(CHECKPOINT.read_text())
    if receipt['stage'] != 'stopped_startup_pressure' or receipt.get('stage_before_stop') != 'pod_prepared' or receipt['site'] != SITE:
        raise ValueError('Exact stopped, unseeded startup checkpoint required')
    recovery = json.loads((STATE / 'final-backup-current.private.json').read_text())
    recovery_ready(recovery)
    k = Kube()
    try:
        for app in ('erpnext', 'odoo'):
            live = k.request('/apis/apps/v1/namespaces/accounting-' + app + '/deployments/' + app)
            if live['spec']['replicas'] != 1 or live.get('status', {}).get('readyReplicas') != 1:
                raise ValueError('Live workloads must be Ready before retained QA can resume')
        capacity = admit(k)
        path = '/apis/apps/v1/namespaces/accounting-erpnext/deployments/' + NAME
        deployment = k.request(path)
        spec = deployment['spec']['template']['spec']
        if deployment['spec']['replicas'] != 0 or spec.get('nodeSelector', {}).get('kubernetes.io/hostname') != NODE:
            raise ValueError('Retained QA placement/scale differs')
        containers = spec['containers']
        if {c['name']: int(quantity(c['resources']['requests']['memory']) / 1024**2) for c in containers} != QA_MEMORY:
            raise ValueError('Retained QA requests differ from the approved smaller profile')
        if any(c['image'] != receipt['image'] for c in containers if c['name'] not in ('cache', 'redis-queue')):
            raise ValueError('Retained QA source image differs')
        if not any(v.get('persistentVolumeClaim', {}).get('claimName') == NAME + '-sites' for v in spec['volumes']):
            raise ValueError('Dedicated retained QA sites claim required')
        receipt['resume_capacity'] = capacity; receipt['stage'] = 'resume_pod_dispatched'; private_json(CHECKPOINT, receipt)
        k.request(path, 'PATCH', {'spec': {'replicas': 1}}, content_type='application/merge-patch+json')
        receipt['stage'] = 'pod_prepared'; private_json(CHECKPOINT, receipt)
        print('Exact retained QA deployment resumed after fresh memory/disk admission; no schema restore replayed')
    finally:
        k.close()


def fixture_program():
    # Ship only maintained public fixture functions, not a parser test module
    # whose filesystem imports would differ in the runtime image.
    tree = ast.parse((Path(__file__).parent / 'tests/test_bca_parser.py').read_text())
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in ('csv_fixture', 'pdf_fixture')
        or isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id in ('CONTEXT', 'ROWS') for target in node.targets)]
    return 'import csv,io\n' + '\n'.join(ast.unparse(node) for node in nodes)


def seed():
    receipt = json.loads(CHECKPOINT.read_text())
    if receipt['site'] != SITE or receipt['stage'] != 'site_prepared':
        raise ValueError('Exact isolated prepared site required; retain uncertain seed evidence')
    fixtures = fixture_program()
    k = Kube()
    try:
        app = k.request('/apis/apps/v1/namespaces/accounting-erpnext/deployments/' + NAME)
        if app['spec']['template']['spec']['containers'][0]['image'] != receipt['image']:
            raise ValueError('QA source image differs')
        k.kubectl(['-n', 'accounting-erpnext', 'exec', '-i', 'deployment/' + NAME, '-c', 'backend', '--',
            'python3', '-c', "import sys;from pathlib import Path;Path('/tmp/bca_hosted_fixtures.py').write_bytes(sys.stdin.buffer.read())"],
            input=fixtures.encode(), capture_output=True)
        receipt['stage'] = 'seed_dispatched'; private_json(CHECKPOINT, receipt)
        result = k.kubectl(['-n', 'accounting-erpnext', 'exec', '-i', 'deployment/' + NAME, '-c', 'backend', '--',
            BENCH + '/env/bin/python', '-'], input=Path(__file__).with_name('bca_qa_seed.py').read_text(), capture_output=True, text=True)
        rows = [line.split('BCA_QA_SEED=', 1)[1] for line in result.stdout.splitlines() if line.startswith('BCA_QA_SEED=')]
        if len(rows) != 1:
            raise ValueError('Uncertain native QA seed;read its retained site default before retry')
        receipt['seed'] = json.loads(rows[0]); receipt['stage'] = 'seeded'; private_json(CHECKPOINT, receipt)
        k.kubectl(['-n', 'accounting-erpnext', 'exec', 'deployment/' + NAME, '-c', 'backend', '--',
            'touch', BENCH + '/sites/.qa-ready'], capture_output=True)
        print('Isolated sample fixtures retained;QA HTTP/workers enabled;recurring scheduler absent')
    finally:
        k.close()


def certificate():
    receipt = json.loads(CHECKPOINT.read_text())
    if receipt['stage'] != 'seeded' or receipt['site'] != SITE:
        raise ValueError('Exact seeded isolated site required before TLS')
    k = Kube()
    try:
        issuer = k.request('/apis/cert-manager.io/v1/clusterissuers/accounting-bca-qa-dns01')
        selectors = issuer['spec']['acme']['solvers']
        if not any(HOST in solver.get('selector', {}).get('dnsNames', []) for solver in selectors):
            raise ValueError('The existing QA issuer does not allow the approved hostname')
        manifest = obj('erpnext', 'Certificate', NAME, {'spec': {'secretName': NAME + '-tls', 'dnsNames': [HOST],
            'issuerRef': {'name': 'accounting-bca-qa-dns01', 'kind': 'ClusterIssuer'}}}, 'cert-manager.io/v1')
        old = k.request('/apis/cert-manager.io/v1/namespaces/accounting-erpnext/certificates/' + NAME, missing=True)
        if old: raise ValueError('Existing TLS operation needs exact readback;do not create again')
        receipt['stage'] = 'certificate_dispatched'; private_json(CHECKPOINT, receipt)
        result = k.apply(manifest); receipt['certificate_uid'] = result['metadata']['uid']
        receipt['stage'] = 'certificate_requested'; private_json(CHECKPOINT, receipt)
        print('Dedicated isolated QA certificate requested;live routes unchanged')
    finally:
        k.close()


def publish():
    receipt = json.loads(CHECKPOINT.read_text())
    if receipt['stage'] != 'certificate_requested' or receipt['site'] != SITE:
        raise ValueError('Exact seeded certificate checkpoint required')
    k = Kube()
    try:
        cert = k.request('/apis/cert-manager.io/v1/namespaces/accounting-erpnext/certificates/' + NAME)
        if cert['metadata']['uid'] != receipt['certificate_uid'] or not any(c['type'] == 'Ready' and c['status'] == 'True' for c in cert.get('status', {}).get('conditions', [])):
            raise ValueError('Certificate pending;do not issue another')
        app = k.request('/apis/apps/v1/namespaces/accounting-erpnext/deployments/' + NAME)
        if not app['status'].get('readyReplicas') or app['spec']['template']['spec']['containers'][0]['image'] != receipt['image']:
            raise ValueError('Exact QA image is not ready')
        cf = Cloudflare()
        if cf.account != '0369cdefda56cab0966bfe7cccb10bdd' or cf.api('GET', 'zones/' + cf.zone)['name'] != 'easyrentbali.com':
            raise ValueError('DNS identity differs')
        path = 'zones/' + cf.zone + '/dns_records'; records = cf.api('GET', path + '?name=' + HOST)
        if records: raise ValueError('Existing DNS operation needs exact ownership review')
        route = obj('erpnext', 'Ingress', NAME, {'spec': {'ingressClassName': 'erb-traefik',
            'tls': [{'hosts': [HOST], 'secretName': NAME + '-tls'}], 'rules': [{'host': HOST, 'http': {'paths': [
                {'path': '/', 'pathType': 'Prefix', 'backend': {'service': {'name': NAME, 'port': {'number': 8080}}}}]}}]}}, 'networking.k8s.io/v1')
        route['metadata']['annotations'] = {'traefik.ingress.kubernetes.io/router.entrypoints': 'websecure', 'traefik.ingress.kubernetes.io/router.tls': 'true'}
        receipt['stage'] = 'publish_dispatched'; private_json(CHECKPOINT, receipt)
        installed = k.apply(route)
        dns = cf.api('POST', path, {'type': 'A', 'name': HOST, 'content': '185.99.135.57', 'ttl': 300, 'proxied': False, 'comment': NAME})
        receipt.update(ingress_uid=installed['metadata']['uid'], dns_record_id=dns['id'], stage='published')
        private_json(CHECKPOINT, receipt); print('Authenticated isolated ERPNext QA published at https://' + HOST)
    finally:
        k.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(); parser.add_argument('action', choices=['prepare', 'resume-pod', 'finish-site', 'seed', 'certificate', 'publish'])
    args = parser.parse_args(); {'prepare': prepare, 'resume-pod': resume_pod, 'finish-site': finish_site, 'seed': seed, 'certificate': certificate, 'publish': publish}[args.action]()
