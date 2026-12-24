"""Offline agent-browser regression for the portable guide (no web server)."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from common import STATE, private_json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tests'))
from owned_browser_cleanup import close_owned


def verify(directory, session):
    def command(*args, script=None):
        result = subprocess.run(['agent-browser', '--session', session, '--json', *args],
            input=script, text=True, capture_output=True, timeout=45, check=True)
        payload = json.loads(result.stdout)
        if not payload.get('success'):
            raise RuntimeError(payload.get('error'))
        return payload.get('data', {})

    def evaluate(script):
        return command('eval', '--stdin', script=script)['result']

    results = {}
    try:
        for app, name in [('erpnext', 'ERPNext'), ('odoo', 'Odoo')]:
            path = directory / f'{name} - Foxbyte proposal feature guide.html'
            command('open', path.as_uri())
            command('snapshot', '-i')
            before = evaluate('({url:location.href,rows:document.querySelectorAll("tr.feature").length})')
            assert before['rows'] == 49, before
            images = evaluate('''(async()=>{const images=[...document.querySelectorAll('img[data-screen]')];
                images.forEach(img=>img.loading='eager');await Promise.all(images.map(img=>img.decode()));
                return {decoded:images.length,external:images.some(img=>!img.src.startsWith('data:image/png;base64,')),
                assets:document.querySelectorAll('template').length,oldLinks:document.querySelectorAll('a[href^="#screen-"]').length};})()''')
            assert not images['external'] and not images['oldLinks'], images
            captures = json.loads((STATE / 'proposal-guides/captures.private.json').read_text())
            assert images['assets'] == sum(bool(r.get('passed')) and not r.get('superseded_by') for r in captures[app].values()), images
            checks = []
            screens = []
            for width in [1440, 1091]:
                command('set', 'viewport', str(width), '1000')
                evaluate("document.querySelector('#feature-A01').scrollIntoView()")
                geometry = evaluate('''(()=>{const r=document.querySelector('#feature-A01 .preview').getBoundingClientRect();return {overflow:document.documentElement.scrollWidth>innerWidth,width:r.width};})()''')
                assert not geometry['overflow'] and 180 <= geometry['width'] <= 240, geometry
                if width == 1440:
                    screen = STATE / f'proposal-guides/{app}-inline-list.png'
                    command('screenshot', str(screen)); screens.append(str(screen))
                command('click', '#feature-A01 .expand-button')
                assert evaluate("!document.querySelector('#detail-A01').hidden"), 'Inline expansion failed'
                evaluate("document.querySelector('#feature-A01 .preview').focus()")
                command('press', 'Enter')
                assert evaluate("document.querySelector('#image-viewer').open"), 'Keyboard enlargement failed'
                command('snapshot', '-i')
                command('click', '#image-zoom')
                assert evaluate("document.querySelector('.viewer-scroll').classList.contains('full')")
                command('click', '#image-zoom')
                assert not evaluate("document.querySelector('.viewer-scroll').classList.contains('full')")
                for _ in range(4): command('press', 'Tab')
                assert evaluate("document.querySelector('#image-viewer').contains(document.activeElement)"), 'Focus escaped dialog'
                if width == 1091:
                    screen = STATE / f'proposal-guides/{app}-inline-enlarged.png'
                    command('screenshot', str(screen)); screens.append(str(screen))
                command('press', 'Escape')
                assert evaluate("!document.querySelector('#image-viewer').open && document.activeElement===document.querySelector('#feature-A01 .preview')"), 'Escape/focus return failed'
                command('click', '#detail-A01 .preview')
                command('click', '#image-close')
                assert evaluate("!document.querySelector('#image-viewer').open && document.activeElement===document.querySelector('#detail-A01 .preview')")
                if width == 1091:
                    evaluate("document.querySelector('#feature-A01').scrollIntoView()")
                    screen = STATE / f'proposal-guides/{app}-inline-expanded.png'
                    command('screenshot', str(screen)); screens.append(str(screen))
                command('fill', '#feature-search', 'no-such-requirement-789')
                assert evaluate("document.querySelectorAll('tr.feature:not([hidden])').length===0 && document.querySelector('#detail-A01').hidden")
                command('click', '#clear-filter')
                assert evaluate("document.querySelectorAll('tr.feature:not([hidden])').length===49 && !document.querySelector('#detail-A01').hidden")
                command('select', '#status-filter', 'missing')
                assert evaluate("[...document.querySelectorAll('tr.feature:not([hidden])')].every(row=>row.dataset.status==='missing') && document.querySelector('#detail-A01').hidden")
                command('click', '#clear-filter')
                command('click', '#feature-A01 .expand-button')
                assert evaluate("document.querySelector('#detail-A01').hidden"), 'Collapse failed'
                command('click', '#feature-A01 .preview')
                # Native pointer event outside the dialog dismisses the same-page viewer.
                evaluate("document.querySelector('#image-viewer').dispatchEvent(new MouseEvent('click',{bubbles:true,clientX:0,clientY:0}))")
                assert evaluate("!document.querySelector('#image-viewer').open")
                assert evaluate('location.href') == before['url'], 'Screenshot interaction navigated'
                tabs = command('tab', 'list')
                assert len(tabs['tabs']) == 1, 'Screenshot opened another tab'
                checks.append({'width':width,'passed':True,'checks':['compact-adjacent-preview','inline-expand-collapse','keyboard-enlarge','original-size-fit','focus-containment','escape-focus-return','close-focus-return','backdrop-dismiss','search-empty-clear','status-filter','no-navigation'], 'tabs':tabs})
            results[app] = {'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                'rows':49,'images':images,'viewports':checks,'screenshots':screens}
    finally:
        close_owned(session)
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--directory', type=Path, default=Path.home() / 'Downloads')
    parser.add_argument('--session', default='guide-inline-regression')
    args = parser.parse_args()
    results = verify(args.directory.resolve(), args.session)
    receipt = STATE / 'proposal-guides/inline-browser.private.json'
    private_json(receipt, results)
    print(json.dumps({'passed':True,'receipt':str(receipt),'apps':list(results)}))
