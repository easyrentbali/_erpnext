import base64
import hashlib
import importlib.util
import json
from pathlib import Path
from html.parser import HTMLParser
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'feature-guides'
spec = importlib.util.spec_from_file_location('feature_guide_builder', SOURCE / 'build.py')
guide = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guide)


class FeatureGuideTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.images = Path(self.directory.name)
        content = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        (self.images / 'unit.png').write_bytes(content)
        self.record = {'passed': True, 'image': 'unit.png', 'sha256': hashlib.sha256(content).hexdigest(),
            'url': 'https://erpnext-trial.easyrentbali.com/desk/accounts/account',
            'title': '<script>alert(1)</script>', 'breadcrumb': 'Accounts → QA', 'captured_at': '2026-12-15', 'data': 'Unit fixture only'}
        self.inventory = json.loads((SOURCE / 'features.json').read_text())
        self.captures = {row['erpnext']['screen']: dict(self.record) for row in self.inventory['features'] if row['erpnext']['screen']}
        self.deployment = {'sources': {'erpnext': {'version': 'unit-test'}},
            'projects': {'accounting-erpnext': {'services': {'backend': {'image_id': 'unit-image'}}}}}

    def test_inventory_covers_all_proposal_areas_without_inventing_workflow_evidence(self):
        rows = self.inventory['features']
        self.assertEqual(len(rows), 49)
        self.assertEqual(len({row['id'] for row in rows}), len(rows))
        self.assertEqual({row['pdf_page'] for row in rows}, {3, 4, 5, 6, 10})
        self.assertTrue({'Accounting', 'Sales', 'Rental booking', 'Appointments', 'Multi-company'} <= {row['area'] for row in rows})
        for app in ['erpnext', 'odoo']:
            for row in rows:
                self.assertIn(row[app]['status'], guide.LABELS)
                if row[app]['status'] == 'verified': self.assertTrue(row[app]['screen'])
        intercompany = next(row for row in rows if row['id'] == 'M03')
        for app in ['erpnext', 'odoo']:
            self.assertEqual(intercompany[app]['status'], 'verified')
            self.assertEqual(intercompany[app]['screen'], 'intercompany-auto-draft')

    def test_superseded_evidence_is_retained_privately_but_not_presented_as_current(self):
        self.captures['old-manual-test'] = {**self.record, 'superseded_by': 'intercompany-auto-draft'}
        html = guide.render('erpnext', self.inventory, self.captures, self.images, self.deployment)
        self.assertNotIn('id="asset-old-manual-test"', html)
        self.captures['accounts']['superseded_by'] = 'new-account-screen'
        with self.assertRaisesRegex(ValueError, 'Required real screenshots'):
            guide.render('erpnext', self.inventory, self.captures, self.images, self.deployment)

    def test_portable_html_escapes_content_embeds_images_and_explains_limits(self):
        html = guide.render('erpnext', self.inventory, self.captures, self.images, self.deployment)
        self.assertIn('data:image/png;base64,', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertIn('Historical opening balances', html)
        self.assertIn('No app screen', html)
        self.assertEqual(html.count('<tr class="feature '), 49)
        self.assertIn('aria-live="polite"', html)
        self.assertIn('id="language"', html)
        self.assertIn('Change Language', html)
        self.assertIn('Bahasa Indonesia', html)
        self.assertNotIn('<script src=', html)

    def test_inline_previews_map_to_accepted_assets_without_image_navigation(self):
        html = guide.render('erpnext', self.inventory, self.captures, self.images, self.deployment)
        class Elements(HTMLParser):
            def __init__(self):
                super().__init__()
                self.tags = []
            def handle_starttag(self, tag, attrs):
                self.tags.append((tag, dict(attrs)))
        parsed = Elements()
        parsed.feed(html)
        ids = [attrs['id'] for _, attrs in parsed.tags if 'id' in attrs]
        self.assertEqual(len(ids), len(set(ids)))
        # Shared captures are stored once, even when several requirements use them.
        self.assertEqual(html.count('src="data:image/png;base64,'), len(self.captures))
        for row in self.inventory['features']:
            key = row['erpnext']['screen']
            if key:
                self.assertIn('detail-' + row['id'], ids)
                self.assertIn('asset-' + key, ids)
        for tag, attrs in parsed.tags:
            if tag == 'a':
                self.assertFalse(attrs.get('href', '').startswith('#screen-'))
                self.assertFalse(attrs.get('href', '').startswith('data:image'))
            if 'aria-controls' in attrs:
                self.assertIn(attrs['aria-controls'], ids)
        self.assertIn('<dialog id="image-viewer" aria-labelledby="viewer-title">', html)
        self.assertIn('Click image to enlarge', html)

    def test_builder_refuses_missing_failed_or_changed_evidence(self):
        self.captures['accounts']['passed'] = False
        with self.assertRaisesRegex(ValueError, 'Required real screenshots'):
            guide.render('erpnext', self.inventory, self.captures, self.images, self.deployment)
        with self.assertRaisesRegex(ValueError, 'changed after acceptance'):
            guide.image_data(self.images, {**self.record, 'sha256': 'wrong'})
        with self.assertRaisesRegex(ValueError, 'Invalid or oversized'):
            (self.images / 'bad.png').write_text('not a screenshot')
            guide.image_data(self.images, {**self.record, 'image': 'bad.png'})

    def test_rejects_path_traversal_symlinks_untrusted_origins_and_schemes(self):
        with self.assertRaises(ValueError): guide.image_data(self.images, {**self.record, 'image': '../unit.png'})
        (self.images / 'linked.png').symlink_to(self.images / 'unit.png')
        with self.assertRaises(ValueError): guide.image_data(self.images, {**self.record, 'image': 'linked.png'})
        for url in ['javascript:alert(1)', 'http://erpnext-trial.easyrentbali.com/desk',
                    'https://example.com', 'https://secret@erpnext-trial.easyrentbali.com/desk',
                    'https://erpnext-trial.easyrentbali.com:444/desk']:
            with self.assertRaises(ValueError): guide.route_url('erpnext', url)

    def test_cli_builds_both_private_files_and_a_hash_receipt(self):
        state = self.images / 'state'
        screens = state / 'proposal-guides/screens'
        screens.mkdir(parents=True)
        (screens / 'unit.png').write_bytes((self.images / 'unit.png').read_bytes())
        app_captures = {}
        projects, sources = {}, {}
        for app in guide.NAMES:
            app_captures[app] = {row[app]['screen']: {**self.record,
                'url': 'https://' + app + '-trial.easyrentbali.com/'}
                for row in self.inventory['features'] if row[app]['screen']}
            app_captures[app]['unaccepted'] = {'passed': False}
            projects['accounting-' + app] = {'services': {'backend' if app == 'erpnext' else 'app': {'image_id': 'fixture-image'}}}
            sources[app] = {'version': 'fixture-version'}
        (state / 'proposal-guides/captures.private.json').write_text(json.dumps(app_captures))
        root = self.images / 'root';root.mkdir()
        (root / 'deployment-manifest.json').write_text(json.dumps({'sources': sources, 'projects': projects}))
        output = self.images / 'output'
        with patch.object(guide, 'STATE', state), patch.object(guide, 'ROOT', root), \
             patch.object(guide.sys, 'argv', ['build.py', '--output', str(output)]), patch('builtins.print'):
            guide.main()
        receipt = json.loads((state / 'proposal-guides/deliverables.private.json').read_text())
        self.assertEqual(set(receipt['artifacts']), {'erpnext', 'odoo'})
        for record in receipt['artifacts'].values():
            path = Path(record['path'])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), record['sha256'])


if __name__ == '__main__':
    unittest.main()
