"""Offline browser acceptance of the two portable demos; never starts a server."""
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from common import STATE,private_json
from hosted_acceptance import SESSIONS,browser,evaluate
from owned_browser_cleanup import close_owned


def verify(session='review-demo-guides'):
    SESSIONS['guide']=session
    receipts=json.loads((STATE/'proposal-guides/intercompany-demo-deliverables.private.json').read_text())
    result={}
    for app,output in receipts.items():
        path=Path(output['path']);assert hashlib.sha256(path.read_bytes()).hexdigest()==output['sha256']
        browser('guide','open',path.as_uri());browser('guide','snapshot','-i')
        parties=evaluate('guide',"({rows:document.querySelectorAll('#parties tbody tr').length,text:document.querySelector('#parties').innerText})")
        assert parties['rows']==5 and all(term in parties['text'] for term in ['Customer internal A di buku B','Supplier / Vendor internal B di buku A','Budi tidak dipetakan sebagai Company A','Tidak wajib menggandakan setiap pelanggan luar','belum dibuat atau diuji']),parties
        example=evaluate('guide',"({rows:document.querySelectorAll('#budi-31210 tbody tr').length,text:document.querySelector('#budi-31210').innerText})")
        assert example['rows']==9 and all(term in example['text'] for term in ['PT AIZE','PT EBM','31210','Customer = Budi','Customer = PT AIZE','belum dikonfirmasi','tautkan atau impor sekali']),example
        initial=evaluate('guide','location.href')
        decoded=evaluate('guide','''(async()=>{const images=[...document.querySelectorAll('img[data-screen]')];images.forEach(i=>i.loading='eager');await Promise.all(images.map(i=>i.decode()));return {images:images.length,templates:document.querySelectorAll('template').length,external:images.some(i=>!i.src.startsWith('data:image/png;base64,')),rows:document.querySelectorAll('tr.feature').length}})()''')
        assert decoded=={'images':14,'templates':7,'external':False,'rows':7},decoded
        checks=[]
        for width in [1440,1091]:
            browser('guide','set','viewport',str(width),'1000')
            dimensions=evaluate('guide',"({overflow:document.documentElement.scrollWidth>innerWidth,width:document.querySelector('#step-1 .preview').getBoundingClientRect().width})")
            assert not dimensions['overflow'] and 180<=dimensions['width']<=240,dimensions
            for step in range(1,8):
                row='#step-'+str(step);detail='#detail-step-'+str(step)
                browser('guide','click',row+' .expand-button')
                assert evaluate('guide','!document.querySelector('+json.dumps(detail)+').hidden')
                evaluate('guide','document.querySelector('+json.dumps(row+' .preview')+').focus()')
                browser('guide','press','Enter');assert evaluate('guide',"document.querySelector('#image-viewer').open")
                browser('guide','click','#image-zoom');assert evaluate('guide',"document.querySelector('.viewer-scroll').classList.contains('full')")
                browser('guide','click','#image-zoom')
                browser('guide','press','Escape')
                assert evaluate('guide',"!document.querySelector('#image-viewer').open && document.activeElement===document.querySelector("+json.dumps(row+' .preview')+")")
                evaluate('guide','document.querySelector('+json.dumps(detail+' .preview')+').scrollIntoView({block:"center"})')
                browser('guide','click',detail+' .preview');browser('guide','click','#image-close')
                assert evaluate('guide',"!document.querySelector('#image-viewer').open")
                browser('guide','click',row+' .expand-button')
            browser('guide','fill','#feature-search','no-such-step-987')
            assert evaluate('guide',"document.querySelectorAll('tr.feature:not([hidden])').length===0")
            browser('guide','click','#clear-filter')
            assert evaluate('guide',"document.querySelectorAll('tr.feature:not([hidden])').length===7")
            assert evaluate('guide','location.href')==initial
            assert len(browser('guide','tab','list')['tabs'])==1
            evaluate('guide',"document.querySelector('#step-1').scrollIntoView()")
            screen=STATE/f'proposal-guides/{app}-demo-layout-{width}.png';browser('guide','screenshot',str(screen));screen.chmod(0o600)
            checks.append({'width':width,'steps':7,'passed':True,'inline_and_dialog':True,'keyboard_escape_focus_return':True,'search_reset':True,'no_navigation':True})
        result[app]={'passed':True,'sha256':output['sha256'],'images':decoded,'checks':checks}
    private_json(STATE/'proposal-guides/intercompany-demo-browser.private.json',result)
    return result

if __name__=='__main__':
    try:
        print(json.dumps({'passed':True,'apps':verify()}))
    finally:
        close_owned('review-demo-guides')
