"""Build portable, private HTML guides from the PDF inventory and real captures."""
import argparse
import base64
from collections import Counter
import hashlib
from html import escape
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from common import STATE, private_write, private_json

LABELS = {'verified': 'Verified workflow/readback', 'available': 'Screen available',
          'partial': 'Partial', 'missing': 'Missing', 'not_verified': 'Not verified', 'excluded': 'Proposal exclusion'}
NAMES = {'erpnext': 'ERPNext', 'odoo': 'Odoo Community'}
GUIDE_VERSION = '1.3.0'


def readable(value):
    value = str(value).replace('sourceinvoices', 'source invoices')
    value = re.sub(r'(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])', ' ', value)
    return escape(value)


def image_data(directory, record):
    name = record['image']
    if Path(name).name != name or Path(name).suffix.lower() != '.png':
        raise ValueError('Unexpected capture file identity')
    path = directory / name
    if path.is_symlink() or path.resolve().parent != directory.resolve():
        raise ValueError('Capture must stay within its owned directory')
    content = path.read_bytes()
    if len(content) > 8_000_000 or not content.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('Invalid or oversized screenshot')
    if hashlib.sha256(content).hexdigest() != record['sha256']:
        raise ValueError('Capture changed after acceptance')
    return 'data:image/png;base64,' + base64.b64encode(content).decode()


def route_url(app, value):
    parsed = urlsplit(value)
    if parsed.scheme != 'https' or parsed.hostname != app + '-trial.easyrentbali.com' or parsed.username or parsed.password:
        raise ValueError('Unexpected screenshot application origin')
    if parsed.port not in [None, 443]:
        raise ValueError('Unexpected application port')
    return escape(value, quote=True)


CSS = """
:root{color-scheme:light;--ink:#20242a;--muted:#525b66;--line:#dbe0e5;--paper:#fff;--wash:#f4f6f8;--accent:#1d5a83}
*{box-sizing:border-box}html{scroll-behavior:auto}body{margin:0;color:var(--ink);background:var(--paper);font:15px/1.55 system-ui,sans-serif}
a{color:var(--accent);text-underline-offset:3px}a:hover{text-decoration-thickness:2px}button,input,select{font:inherit}button{cursor:pointer}
:focus-visible{outline:3px solid #2875a4;outline-offset:3px}::selection{background:#d6e9f5}input{caret-color:var(--accent)}
.shell{display:grid;grid-template-columns:224px minmax(0,1fr);min-height:100vh}nav{position:sticky;top:0;height:100vh;overflow:auto;padding:28px 20px;background:var(--wash);border-right:1px solid var(--line)}
nav h2{font-size:16px;margin:0 0 16px;font-weight:600}nav a{display:block;padding:6px 0;color:var(--ink);text-decoration:none}nav a:hover{text-decoration:underline}main{padding:40px 40px 64px;min-width:0;max-width:1440px}
h1{font-size:32px;line-height:1.2;font-weight:600;margin:0 0 16px}h2{font-size:23px;line-height:1.3;font-weight:600;margin:40px 0 16px}h3{font-size:18px;font-weight:600;margin:0 0 8px}p{max-width:74ch;margin:8px 0 16px}.meta{color:var(--muted);font-size:13px;overflow-wrap:anywhere}.summary{font-size:16px;margin-top:24px}
.controls{display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin:24px 0}.controls label{display:grid;gap:4px;font-size:13px}.controls input,.controls select,.controls button,.size-button{padding:8px 12px;border:1px solid #a6afb8;border-radius:4px;background:white;color:var(--ink)}.controls input{width:300px}.controls button:hover,.size-button:hover{background:var(--wash)}
.table-wrap{overflow:auto}table{border-collapse:collapse;width:100%;text-align:left;font-size:14px}th{font-weight:600;color:var(--muted);background:var(--wash)}th,td{padding:14px 12px;border-bottom:1px solid var(--line);vertical-align:top}table{table-layout:fixed}th:last-child{width:232px}.feature td:first-child{width:auto}.feature td:last-child{width:232px}.feature td{overflow-wrap:anywhere}.feature .status{display:block;margin:7px 0}.feature .observation{margin:10px 0}.evidence-expanded[hidden]{display:none}td strong{font-weight:600}td p{margin:5px 0 0}.status{display:inline-block;font-size:12px;font-weight:600;margin-bottom:6px}.verified .status{color:#25603d}.partial .status,.not_verified .status{color:#80520a}.missing .status{color:#a32e2a}.excluded .status,.available .status{color:#425567}.feature[hidden]{display:none}
.area-heading th{color:var(--ink);font-size:17px;padding-top:24px}.preview{display:block;width:100%;padding:4px;background:var(--wash);border:1px solid var(--line);border-radius:4px;cursor:zoom-in}.preview img{display:block;width:100%;height:auto;aspect-ratio:16/10;object-fit:contain}.preview:hover{border-color:var(--accent)}.preview-hint{display:block;font-size:12px;color:var(--accent);margin:5px 0}.expand-button,.close-image{padding:6px 10px;border:1px solid #a6afb8;border-radius:4px;background:white;color:var(--ink)}.expand-button:hover,.close-image:hover{background:var(--wash)}.evidence-expanded td{padding:18px 12px 24px;background:var(--wash)}figure{margin:0}figcaption{margin:0 0 12px}.expanded-image img{aspect-ratio:auto}.additional-item{display:grid;grid-template-columns:minmax(0,1fr) 208px;gap:24px;padding:20px 0;border-bottom:1px solid var(--line)}.additional-item .expanded-panel{grid-column:1/-1}.expanded-panel[hidden]{display:none}.legend{padding:16px 20px;background:var(--wash);max-width:90ch}.legend p{margin:0 0 8px}.legend p:last-child{margin:0}code{font-size:12px;overflow-wrap:anywhere}footer{margin-top:40px;padding-top:20px;border-top:1px solid var(--line)}
#image-viewer{width:calc(100vw - 48px);max-width:1600px;max-height:calc(100vh - 48px);padding:16px;border:1px solid var(--line);border-radius:6px;color:var(--ink);background:var(--paper)}#image-viewer::backdrop{background:rgb(20 28 36 / .75)}.viewer-header{display:flex;justify-content:space-between;align-items:center;gap:20px;margin-bottom:12px}.viewer-header h2{font-size:18px;margin:0}.viewer-scroll{overflow:auto;max-height:calc(100vh - 160px);text-align:center}.viewer-scroll img{display:block;width:100%;height:auto}.viewer-scroll.full img{width:auto;max-width:none}.viewer-actions{display:flex;gap:10px;flex-shrink:0}body:has(#image-viewer[open]){overflow:hidden}
@media(max-width:1100px){.shell{grid-template-columns:184px minmax(0,1fr)}main{padding:32px 24px}nav{padding:24px 16px}}
@media print{nav,.controls,.expand-button,.preview-hint,#image-viewer{display:none}.shell{display:block}main{max-width:none;padding:0}thead{display:table-header-group}tr{break-inside:avoid}a{color:inherit}.preview{border:0}}

"""

SCRIPT = """
const search=document.getElementById('feature-search'),status=document.getElementById('status-filter'),count=document.getElementById('visible-count');
function filterRows(){let n=0;document.querySelectorAll('tr.feature').forEach(row=>{const show=(!status.value||row.dataset.status===status.value)&&row.textContent.toLowerCase().includes(search.value.toLowerCase());row.hidden=!show;const button=row.querySelector('.expand-button');if(button)document.getElementById(button.getAttribute('aria-controls')).hidden=!show||button.getAttribute('aria-expanded')!=='true';if(show)n++;});count.textContent=n+' matching proposal requirements';}
search.addEventListener('input',filterRows);status.addEventListener('change',filterRows);document.getElementById('clear-filter').addEventListener('click',()=>{search.value='';status.value='';filterRows();search.focus();});
document.querySelectorAll('img[data-screen]').forEach(img=>{img.src=document.getElementById('asset-'+img.dataset.screen).content.querySelector('img').src;});
document.querySelectorAll('.expand-button').forEach(button=>button.addEventListener('click',()=>{const open=button.getAttribute('aria-expanded')!=='true';button.setAttribute('aria-expanded',String(open));button.textContent=open?'Collapse screenshot':'Expand below';document.getElementById(button.getAttribute('aria-controls')).hidden=!open;}));
const viewer=document.getElementById('image-viewer'),viewerImage=document.getElementById('viewer-image'),viewerTitle=document.getElementById('viewer-title'),zoom=document.getElementById('image-zoom'),scroll=document.querySelector('.viewer-scroll');let opener;
document.querySelectorAll('.preview').forEach(button=>button.addEventListener('click',()=>{opener=button;viewerImage.src=button.querySelector('img').src;viewerImage.alt=button.querySelector('img').alt;viewerTitle.textContent=button.dataset.title;scroll.classList.remove('full');zoom.setAttribute('aria-pressed','false');zoom.textContent='Original size';viewer.showModal();scroll.scrollTop=0;scroll.scrollLeft=0;}));
document.getElementById('image-close').addEventListener('click',()=>viewer.close());
viewer.addEventListener('click',event=>{if(event.target===viewer){const r=viewer.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)viewer.close();}});
viewer.addEventListener('close',()=>{viewerImage.removeAttribute('src');if(opener?.isConnected)opener.focus();});
zoom.addEventListener('click',()=>{const full=scroll.classList.toggle('full');zoom.setAttribute('aria-pressed',String(full));zoom.textContent=full?'Fit image':'Original size';});
filterRows();
"""


def preview(key, record, app, expanded=False):
    title = escape(record['title'], quote=True)
    return f'<button type="button" class="preview{ " expanded-image" if expanded else ""}" data-title="{title}" aria-haspopup="dialog" aria-controls="image-viewer" aria-label="Enlarge screenshot: {title}"><img data-screen="{escape(key,quote=True)}" alt="{title} — actual deployed {NAMES[app]} interface" loading="lazy"><span class="preview-hint">Click image to enlarge</span></button>'


def caption(record, app):
    return f'<figcaption><h3>{escape(record["title"])}</h3><p><strong>Where:</strong> {escape(record["breadcrumb"])}</p><p class="meta">{escape(record["data"])}. Captured {escape(record["captured_at"])}.</p><a href="{route_url(app,record["url"])}" target="_blank" rel="noopener">Open live {NAMES[app]} screen (new tab)</a></figcaption>'



def render(app, inventory, captures, images, deployment):
    features = inventory['features']
    if app not in NAMES or len({row['id'] for row in features}) != len(features):
        raise ValueError('Invalid app or duplicate feature ID')
    required = {row[app]['screen'] for row in features if row[app]['screen']}
    if any(key not in captures or (not captures[key].get('passed') or captures[key].get('superseded_by')) for key in required):
        raise ValueError('Required real screenshots have not passed capture')
    if any(row[app]['status'] not in LABELS for row in features):
        raise ValueError('Unknown feature state')
    capture_dates = sorted({record['captured_at'][:10] for record in captures.values() if record.get('passed') and not record.get('superseded_by')})
    capture_period = escape(' to '.join([capture_dates[0], capture_dates[-1]]) if len(capture_dates) > 1 else capture_dates[0])
    areas = list(dict.fromkeys(row['area'] for row in features))
    counts = Counter(row[app]['status'] for row in features)
    title = NAMES[app] + ' · Foxbyte proposal feature guide'
    toc = ''.join(f'<a href="#area-{i}">{escape(area)}</a>' for i, area in enumerate(areas))
    table, assets, additional = [], [], []
    for key, record in captures.items():
        if not record.get('passed') or record.get('superseded_by'): continue
        assets.append(f'<template id="asset-{escape(key,quote=True)}"><img src="{image_data(images,record)}" alt=""></template>')
        if key not in required:
            identity = 'extra-' + key
            additional.append(f'<article class="additional-item"><div>{caption(record,app)}</div><div>{preview(key,record,app)}<button type="button" class="expand-button" aria-expanded="false" aria-controls="{identity}">Expand below</button></div><div class="expanded-panel" id="{identity}" hidden>{preview(key,record,app,True)}</div></article>')
    for index, area in enumerate(areas):
        table.append(f'<tbody><tr class="area-heading" id="area-{index}"><th colspan="2">{escape(area)}</th></tr>')
        for row in [r for r in features if r['area'] == area]:
            state = row[app]
            key, identity = state['screen'], 'detail-' + row['id']
            evidence = f'{preview(key,captures[key],app)}<button type="button" class="expand-button" aria-expanded="false" aria-controls="{identity}">Expand below</button>' if key else '<span class="meta">No app screen</span>'
            table.append(f'<tr class="feature {state["status"]}" data-status="{state["status"]}" id="feature-{row["id"]}"><td><strong>{escape(row["title"])}</strong><p class="meta">{row["id"]} · PDF p.{row["pdf_page"]}</p><span class="status">{LABELS[state["status"]]}</span><p class="observation">{readable(state["observation"])}</p><p class="meta">Proposal: {readable(row["expected"])}</p></td><td>{evidence}</td></tr>')
            if key:
                record = captures[key]
                table.append(f'<tr class="evidence-expanded" id="{identity}" hidden><td colspan="2"><figure>{caption(record,app)}{preview(key,record,app,True)}</figure></td></tr>')
        table.append('</tbody>')
    options = ''.join(f'<option value="{key}">{value}</option>' for key, value in LABELS.items())
    summary = ' · '.join(f'{counts[key]} {value.lower()}' for key, value in LABELS.items() if counts[key])
    language_steps = (
        'Menu Pengguna (avatar kiri bawah) → My Settings → Preferences → Change Language → pilih id (Bahasa Indonesia) atau en (English) → Simpan / Save.'
        if app == 'erpnext' else
        'Avatar kanan atas → Preferensi Saya / My Preferences → Bahasa / Language → Indonesian / Bahasa Indonesia atau English (US) → Update Preferensi / Update Preferences.'
    )
    language_section = f'<section id="language"><h2>Bahasa dan language settings</h2><p>Default aplikasi: <strong>Bahasa Indonesia</strong>. Pilihan bahasa tersimpan untuk setiap pengguna; English tetap tersedia.</p><p>{escape(language_steps)}</p><p class="meta">Reload atau masuk ulang setelah menyimpan. Perubahan bahasa tidak mengubah perusahaan, izin, mata uang, nominal, nama akun, atau data jurnal. Screenshot yang berbahasa Inggris merekam pengujian sebelumnya; sebagian label modul tambahan belum diterjemahkan oleh penerbitnya.</p></section>'
    source = deployment['sources'][app]
    image_id = deployment['projects']['accounting-' + app]['services']['backend' if app == 'erpnext' else 'app']['image_id']
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{escape(title)}</title><style>{CSS}</style></head><body><div class="shell"><nav aria-label="Guide sections"><h2>{NAMES[app]}</h2><a href="#overview">How to use this guide</a><a href="#checklist">Proposal checklist</a>{toc}<a href="#screenshots">Additional screenshots</a><a href="#language">Bahasa / Language</a><a href="#provenance">Sources and limits</a></nav><main><header id="overview"><h1>{escape(title)}</h1><p>See where each proposed feature exists in the current trial, what has been demonstrated, and what still needs implementation or approval. Screenshots sit beside each feature. Expand them below the row, or click an image to enlarge it here. Close the image or press Escape to return to your place.</p><p class="meta">{escape(source['version'])} · Captured {capture_period} · Synthetic QA examples · Native application login</p><p class="summary">{len(features)} proposal requirements · {len(assets)} screenshots</p><p>{escape(summary)}</p></header><aside class="legend" aria-label="Evidence states"><p><strong>Verified workflow/readback:</strong> native accounting or permission checks passed, with a current screen shown. Screenshots demonstrate the interface; the accompanying acceptance receipt records deterministic checks.</p><p><strong>Screen available:</strong> the route exists; the proposed business workflow has not been accepted. <strong>Partial / Not verified:</strong> configuration, business approval or an end-to-end scenario remains open. <strong>Missing:</strong> the required app or workflow is absent. <strong>Proposal exclusion:</strong> the PDF explicitly excludes this work.</p><p>Financial reports show the trial data. Historical opening balances and statutory certification remain unapproved. Rental and Appointment gaps are listed explicitly.</p></aside><section id="checklist"><h2>Proposal checklist</h2><div class="controls"><label>Find a feature<input id="feature-search" type="search" placeholder="For example, deposit or invoice"></label><label>Evidence state<select id="status-filter"><option value="">All states</option>{options}</select></label><button type="button" id="clear-filter">Clear filters</button><output id="visible-count" aria-live="polite"></output></div><div class="table-wrap"><table><thead><tr><th scope="col">Feature, current state and proposal reference</th><th scope="col">Screenshot</th></tr></thead>{''.join(table)}</table></div></section><section id="screenshots"><h2>Additional screenshots</h2><p>These are captures of the deployed application. Select QA Accounting A in the application to reproduce the synthetic examples. Empty screens are kept visible where configuration is incomplete. Additional asset, budget, recurrence and closing screens document capabilities beyond the proposal checklist. Menu visibility depends on the signed-in role.</p>{''.join(additional)}</section>{language_section}<footer id="provenance"><h2>Sources and limits</h2><p>Source: <strong>{escape(inventory['proposal']['title'])}</strong>, {inventory['proposal']['pages']} pages. Page references point to the uploaded proposal. Its pricing and implementation schedule are commercial terms; they do not establish installed software behavior.</p><p class="meta">Proposal SHA-256: <code>{escape(inventory['proposal']['sha256'])}</code><br>Running application image: <code>{escape(image_id)}</code><br>Guide layout version: {GUIDE_VERSION} · Inventory version: {escape(inventory['version'])}</p><p>The sandbox contains one migrated source company and three synthetic QA companies. Screens in this guide use synthetic examples. Production cutover, approved openings, production intercompany rollout, human UAT/training and remaining proposal gaps need their own acceptance. Live bank/tax execution and production email remain disabled. Luna inference and independent off-host recovery remain unverified.</p><p>The dedicated Indonesian walkthrough is in the adjacent file <strong>{('ERPNext' if app == 'erpnext' else 'Odoo')} - Demo Multi Company Pembukuan Terpisah.html</strong>. It follows one synthetic B invoice through automatic A draft creation and Finance approval.</p><p>All screenshots are embedded in this HTML file. It opens locally without an asset server. Links to the apps require native login. No credentials or source customer lists are embedded.</p></footer></main></div><noscript><p>Enable JavaScript to view embedded screenshots and use search, expansion and enlargement.</p></noscript>{"".join(assets)}<dialog id="image-viewer" aria-labelledby="viewer-title"><div class="viewer-header"><h2 id="viewer-title">Screenshot</h2><div class="viewer-actions"><button type="button" class="close-image" id="image-zoom" aria-pressed="false">Original size</button><button type="button" class="close-image" id="image-close" autofocus>Close image</button></div></div><div class="viewer-scroll"><img id="viewer-image" alt=""></div></dialog><script>{SCRIPT}</script></body></html>'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=Path.home() / 'Downloads')
    args = parser.parse_args()
    inventory = json.loads((Path(__file__).parent / 'features.json').read_text())
    captures = json.loads((STATE / 'proposal-guides/captures.private.json').read_text())
    deployment = json.loads((ROOT / 'deployment-manifest.json').read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    receipt = {'guide_version': GUIDE_VERSION, 'proposal_sha256': inventory['proposal']['sha256'], 'features': len(inventory['features']), 'artifacts': {}}
    for app in NAMES:
        html = render(app, inventory, captures[app], STATE / 'proposal-guides/screens', deployment)
        target = args.output / (('ERPNext' if app == 'erpnext' else 'Odoo') + ' - Foxbyte proposal feature guide.html')
        private_write(target, html)
        receipt['artifacts'][app] = {'path': str(target), 'bytes': target.stat().st_size,
            'sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
            'screenshots': sum(bool(row.get('passed')) and not row.get('superseded_by') for row in captures[app].values()),
            'states': dict(Counter(row[app]['status'] for row in inventory['features']))}
    private_json(STATE / 'proposal-guides/deliverables.private.json', receipt)
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
