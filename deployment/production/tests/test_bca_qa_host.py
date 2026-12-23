"""Capacity admission and sanitized site bundle verification; no provider calls."""
from pathlib import Path
import io
import json
import sys
import tarfile
import tempfile
import unittest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bca_qa_host as qa
from bca_qa_host import admit, site_archive, recovery_ready, fixture_program, DATABASE, NODE, SITE, QA_REQUEST_MI, QA_MEMORY


class Cluster:
    def __init__(self, used='1Gi', reserved='512Mi', healthy=True, disk_gi=25):
        self.used, self.reserved, self.healthy, self.disk_gi = used, reserved, healthy, disk_gi
    def request(self, path):
        if path.endswith('/proxy/stats/summary'):
            fs = {'capacityBytes': 50 * 1024**3, 'availableBytes': self.disk_gi * 1024**3}
            return {'node': {'fs': fs, 'runtime': {'imageFs': fs}}}
        if path.startswith('/api/v1/nodes/'):
            return {'status': {'conditions': [{'type': key, 'status': value} for key, value in
                [('Ready', 'True' if self.healthy else 'False'), ('DiskPressure', 'False'), ('MemoryPressure', 'False'), ('PIDPressure', 'False')]],
                'allocatable': {'memory': '4Gi', 'cpu': '4'}}}
        return {'usage': {'memory': self.used}}
    def list(self, path):
        return [{'metadata': {'namespace': 'unrelated'}, 'spec': {'nodeName': NODE,
            'containers': [{'resources': {'requests': {'memory': self.reserved, 'cpu': '500m'}}}]}, 'status': {'phase': 'Running'}}]


class HostedSafety(unittest.TestCase):
    def test_measured_image_replacement_requires_fresh_cached_exact_source(self):
        import copy
        old = 'ghcr.io/easyrentbali/erpnext@sha256:' + 'a' * 64
        node = {'status': {'images': [{'names': [old]}]}}
        proof = {'node': NODE, 'old_image': old, 'new_image': old.replace('a' * 64, 'b' * 64),
            'observed_at': datetime.now(timezone.utc).isoformat(), 'layers': [{'uncompressed_bytes': 10 * 1024**2}],
            'uncompressed_bytes': 10 * 1024**2, 'required_growth_budget_bytes': 64 * 1024**2}
        self.assertEqual(qa.reviewed_image_growth(node, proof), 64 * 1024**2)
        self.assertEqual(qa.reviewed_image_growth(node, None), qa.QA_DISK_GROWTH_BYTES)
        for change in [{'node': 'unapproved'}, {'old_image': 'not-cached'}, {'new_image': 'image:latest'},
                {'observed_at': (datetime.now(timezone.utc)-timedelta(minutes=6)).isoformat()},
                {'uncompressed_bytes': 1}, {'required_growth_budget_bytes': 1}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                qa.reviewed_image_growth(node, {**proof, **change})

    def test_resume_only_scales_reviewed_retained_preseed_pod(self):
        import copy
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); checkpoint = root / 'qa.json'
            ready = {'complete': True, 'applications_resumed': True, 'application_runtime': {app: {'replicas': 1} for app in ('erpnext', 'odoo')}}
            (root / 'final-backup-current.private.json').write_text(json.dumps(ready))
            template = {'spec': {'replicas': 0, 'template': {'spec': {
                'nodeSelector': {'kubernetes.io/hostname': NODE},
                'volumes': [{'persistentVolumeClaim': {'claimName': qa.NAME + '-sites'}}],
                'containers': [{'name': name, 'image': 'reviewed', 'resources': {'requests': {'memory': str(value) + 'Mi'}}} for name, value in QA_MEMORY.items()]}}}}
            class Target:
                changes = []
                current = template
                def request(self, path, method='GET', body=None, **kwargs):
                    if method == 'PATCH': self.changes.append(body); return {}
                    return self.current if path.endswith('/' + qa.NAME) else {'spec': {'replicas': 1}, 'status': {'readyReplicas': 1}}
                def close(self): pass
            for changed in (False, True):
                target = Target(); target.changes = []; target.current = copy.deepcopy(template)
                if changed: target.current['spec']['template']['spec']['containers'][0]['resources']['requests']['memory'] = '500Mi'
                checkpoint.write_text(json.dumps({'stage': 'stopped_startup_pressure', 'stage_before_stop': 'pod_prepared', 'site': SITE, 'image': 'reviewed'}))
                with patch.object(qa, 'CHECKPOINT', checkpoint), patch.object(qa, 'STATE', root), patch.object(qa, 'Kube', return_value=target), patch.object(qa, 'admit', return_value={'reserve_mi': 512}):
                    if changed:
                        with self.assertRaisesRegex(ValueError, 'requests differ'): qa.resume_pod()
                        self.assertEqual(target.changes, [])
                    else:
                        qa.resume_pod()
                        self.assertEqual(target.changes, [{'spec': {'replicas': 1}}])
                        self.assertEqual(json.loads(checkpoint.read_text())['stage'], 'pod_prepared')
    def test_seed_program_contains_public_samples_without_test_filesystem_imports(self):
        program = fixture_program()
        namespace = {}
        exec(compile(program, '<qa-fixtures>', 'exec'), namespace)
        self.assertEqual(len(namespace['ROWS']), 9)
        self.assertEqual(namespace['CONTEXT']['company'], 'PT EBM')
        self.assertTrue(namespace['pdf_fixture']().startswith(b'%PDF-1.4'))
        self.assertIn(b'RECONSTRUCTED SAMPLE', namespace['csv_fixture']())
        self.assertNotIn('__file__', program)
        self.assertNotIn('importlib', program)

    def test_quiesced_or_incomplete_recovery_cannot_admit_qa(self):
        ready = {'complete': True, 'applications_resumed': True,
            'application_runtime': {app: {'replicas': 1} for app in ('erpnext', 'odoo')}}
        recovery_ready(ready)
        for changes in [{'complete': False}, {'applications_resumed': False}, {'application_runtime': {}}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                recovery_ready({**ready, **changes})

    def test_capacity_checks_reserved_actual_and_health(self):
        self.assertEqual(admit(Cluster())['reserve_mi'], 512)
        self.assertEqual(QA_REQUEST_MI, sum(QA_MEMORY.values()))
        self.assertEqual(QA_REQUEST_MI, 1312)
        self.assertEqual(admit(Cluster())['request_mi'], 1312)
        for cluster in [Cluster(used='3Gi'), Cluster(reserved='3Gi'), Cluster(healthy=False), Cluster(disk_gi=7)]:
            with self.subTest(cluster=cluster), self.assertRaises(ValueError): admit(cluster)

    def test_bundle_does_not_copy_live_site_files_config_or_sessions(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.tar.gz'
            with tarfile.open(source, 'w:gz') as tar:
                for name in ['assets/frappe.js', 'full-gdb-20261218/site_config.json', 'full-gdb-20261218/private/files/customer.pdf']:
                    data = b'original'; member = tarfile.TarInfo(name); member.size = len(data); tar.addfile(member, io.BytesIO(data))
            config = {'db_name': DATABASE, 'pause_scheduler': 1}
            data = site_archive(source, config)
            with tarfile.open(fileobj=io.BytesIO(data)) as tar:
                self.assertEqual(set(tar.getnames()), {'assets/frappe.js', SITE + '/site_config.json', 'common_site_config.json',
                    SITE + '/logs', SITE + '/private/files', SITE + '/public/files'})
                for name in ['logs', 'private/files', 'public/files']:
                    member = tar.getmember(SITE + '/' + name)
                    self.assertTrue(member.isdir()); self.assertEqual(member.mode, 0o700)
                    self.assertEqual((member.uid, member.gid), (1000, 1000))
                self.assertEqual(json.load(tar.extractfile(SITE + '/site_config.json')), config)
                common = json.load(tar.extractfile('common_site_config.json'))
                self.assertEqual(common['redis_queue'], 'redis://127.0.0.1:6380')
                self.assertEqual(common['pause_scheduler'], 1)

    def test_unreviewed_asset_link_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'source.tar.gz'
            with tarfile.open(source, 'w:gz') as tar:
                member = tarfile.TarInfo('assets/outside'); member.type = tarfile.SYMTYPE; member.linkname = '/etc/passwd'; tar.addfile(member)
            with self.assertRaises(ValueError): site_archive(source, {})

    def test_installed_apps_manifest_is_preserved_but_rejects_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'apps.tar.gz'
            for data in [b'frappe\nerpnext\neasyrent_multicompany\n', b'frappe\n../../private\n']:
                with tarfile.open(source, 'w:gz') as tar:
                    member = tarfile.TarInfo('apps.txt'); member.size = len(data)
                    tar.addfile(member, io.BytesIO(data))
                if b'..' in data:
                    with self.assertRaises(ValueError): site_archive(source, {})
                else:
                    with tarfile.open(fileobj=io.BytesIO(site_archive(source, {}))) as tar:
                        self.assertEqual(tar.extractfile('apps.txt').read(), data)
                        assets = tar.getmember('assets')
                        self.assertTrue(assets.issym())
                        self.assertEqual(assets.linkname, qa.BENCH + '/assets')
