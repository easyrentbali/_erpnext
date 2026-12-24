"""Pin the installed Compose images and record their immutable identities.

Only the three task-owned projects are accepted. No pulls, builds, container
updates or provider changes occur. Regenerate then rerun after reviewed builds.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
DOCKER = str(ROOT / 'bin/docker')


def inspect(image):
    result = subprocess.run([DOCKER, 'image', 'inspect', image], capture_output=True, text=True, check=True)
    data = json.loads(result.stdout)
    if len(data) != 1: raise ValueError('Ambiguous image inventory')
    return data[0]


def immutable_reference(image):
    # Local builds are not published repositories. Retagging can remove their
    # name@digest alias while the immutable image ID remains available locally.
    names=(image.get('RepoTags') or [])+(image.get('RepoDigests') or [])
    if any(name.startswith('accounting-') for name in names):
        return image['Id']
    return sorted(image.get('RepoDigests') or [image['Id']])[0]


def main():
    manifest = {'version': '1.0.0-trial.5', 'recorded_at': datetime.now(timezone.utc).isoformat(),
        'host': 'erb-it03', 'sources': {
            'erpnext': {'version': '16.62.0', 'frappe_observed': '16.63.1', 'custom_app_version': '0.2.1',
                'base': 'frappe/erpnext@sha256:9126e46a87c021049d1a2db50c4725e22318861806fa02b8a9efc0567e37abf6',
                'indonesia_revision': '4c5273d14370920f3517fa75780fa497a0787c02', 'indonesia_version': '1.4.1'},
            'odoo': {'version': '19.0-20261203', 'intercompany_addon_version': '19.0.1.1.0',
                'base': 'odoo@sha256:bbd1adfd309c51fe0f37bb5393cd7af7daf4b0618abffefea7809659a33d73a0',
                'odoomates_revision': '8ec8fcac3047d7ee390681d2489537ee330cb919'},
            'itsaplan': {'version': '1.15.0', 'revision': '6b84c95c30fad7f370e0961bf25ab370d4d2a91b',
                'base': 'ghcr.io/croffasia/itsaplan-api@sha256:438d004358791a5ed2fb8e1b9caf04a8eedb75efa4e7f0b1905073472356461e'}},
        'projects': {}, 'maintained_source_sha256': {}}
    for path in sorted(ROOT.glob('compose.*.json')):
        compose = json.loads(path.read_text())
        if compose['name'] not in ['accounting-erpnext', 'accounting-odoo', 'accounting-itsaplan']:
            raise ValueError('Unexpected Compose project')
        records = {}
        for service_name, service in compose['services'].items():
            previous = service['image']
            image = inspect(previous)
            selected = immutable_reference(image)
            if '@sha256:' not in selected and not selected.startswith('sha256:'):
                raise ValueError('Image identity is not immutable')
            service['image'] = selected
            records[service_name] = {'reference': selected, 'image_id': image['Id'],
                'platform': image['Os'] + '/' + image['Architecture']}
        path.write_text(json.dumps(compose, indent=2) + '\n')
        manifest['projects'][compose['name']] = {'compose_file': path.name, 'services': records,
            'compose_sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
    # Hash maintained deployment/app sources, not private state, generated
    # evidence, own manifest, caches or unrelated bank-report outputs.
    for path in sorted(ROOT.rglob('*')):
        relative = path.relative_to(ROOT)
        if not path.is_file() or any(part in ['__pycache__', '.e2e', 'bank-report'] for part in relative.parts): continue
        if path.name in ['deployment-manifest.json'] or path.suffix in ['.pyc']: continue
        if path.suffix in ['.py', '.ts', '.js', '.mjs', '.css', '.toml', '.txt', '.lock', '.json', '.csv', '.po']:
            manifest['maintained_source_sha256'][str(relative)] = hashlib.sha256(path.read_bytes()).hexdigest()
    (ROOT / 'deployment-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({'projects_pinned': len(manifest['projects']), 'maintained_sources': len(manifest['maintained_source_sha256'])}))


if __name__ == '__main__': main()
