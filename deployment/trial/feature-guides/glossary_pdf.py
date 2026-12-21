"""Each glossary topic shows its actual ERPNext and Odoo context together."""
import base64
import io
import json
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.platypus import Image,PageBreak,Spacer
from build import image_data,route_url

CONTENT=Path(__file__).with_name('accounting_glossary.json')
TOPICS=Path(__file__).with_name('context_topics.json')
TEXT_PAGES=0
SCREEN_PAGES=44


def load_inventory():
    data=json.loads(CONTENT.read_text());topics=json.loads(TOPICS.read_text())['topics']
    expected={(section,i) for section in ['groups','abbreviations','terms'] for i in range(len(data[section]))}
    actual=[tuple(t['source']) for t in topics]
    if len(topics)!=SCREEN_PAGES or len(set(actual))!=len(actual) or set(actual)!=expected:
        raise ValueError('Every glossary entry requires one paired contextual page')
    sentences=[t['sentence'] for t in topics if t.get('sentence') is not None]
    if sorted(sentences)!=list(range(len(data['sentences']))):
        raise ValueError('Every supplied example sentence needs a contextual page')
    if len({t['id'] for t in topics})!=len(topics):
        raise ValueError('Glossary topic identities must be unique')
    for topic in topics:
        if set(topic['screens'])!={'erpnext','odoo'} or not topic.get('erpnext') or not topic.get('odoo') or not topic.get('limit'):
            raise ValueError('Each topic needs two app screenshots, explanations and a limit')
    return data,topics


def append_glossary(story,state,p,table):
    data,topics=load_inventory()
    manifest=json.loads((state/'proposal-guides/context-captures.private.json').read_text())
    if manifest.get('financial_writes') is not False:
        raise ValueError('Glossary requires read-only capture evidence')
    unique={}
    for app in ['erpnext','odoo']:
        required={t['screens'][app] for t in topics};unique[app]=len(required)
        if not required<=set(manifest['apps'].get(app,{})):
            raise ValueError('Glossary screen inventory incomplete for '+app)
        cleanup=manifest.get('cleanup',{}).get(app,{})
        if cleanup.get('survivors')!=[] or cleanup.get('after_vault_delete',{}).get('survivors')!=[]:
            raise ValueError('Glossary browser and vault cleanup not verified')
        for key in required:
            shot=manifest['apps'][app][key]
            if not shot.get('passed') or not shot.get('read_only') or shot.get('qa_company')!='QA Accounting A':
                raise ValueError('Glossary screenshots require accepted QA-only evidence')
            if shot.get('viewport')!=[1600,800]:
                raise ValueError('Context screenshots require the documented readable aspect ratio')
            route_url(app,shot['url'])
            # Validate all image bytes before rendering can replace the PDF.
            image_data(state/'proposal-guides/screens',shot)
    pages=[]
    for i,topic in enumerate(topics):
        section,index=topic['source'];row=data[section][index]
        anchor='<a name="glossary-start"/>' if i==0 else ''
        story += [PageBreak(),p(anchor+escape(row[0]),'contexttitle')]
        if section=='abbreviations':
            story.append(p('<b>'+escape(row[1])+'</b>. '+escape(row[2]),'contextbody'))
        else:
            story.append(p(escape(row[1])+' <b>Contoh:</b> '+escape(row[2]),'contextbody'))
        if topic.get('sentence') is not None:
            words=data['sentences'][topic['sentence']]
            story.append(p('<b>Kalimat kerja:</b> '+escape(words[0])+'<br/>'+escape(words[1])+' '+escape(words[2]),'contextexample'))
        if section=='abbreviations' and index==0:
            story.append(p('Akun = kategori keuangan; rekening bank hanya satu jenisnya. Kode 1000 Kas, 2000 Deposit Pelanggan dan 4000 Pendapatan Rental hanyalah ilustrasi. Setiap Company memakai COA yang disetujui Finance.','contextexample'))
        if section=='abbreviations' and index==5:
            story.append(p('Aset/beban biasanya bertambah dengan debit; liabilitas/ekuitas/pendapatan dengan kredit. Total debit = kredit. Ilustrasi belum diposting: tagih sewa Rp2.000.000 → Dr piutang / Cr pendapatan; terima Rp500.000 → Dr bank / Cr piutang; deposit refundable Rp300.000 → Dr bank / Cr liabilitas deposit. Nominal Budi 31210 belum diberikan.','contextexample'))
        if section=='groups' and index==3:
            story.append(p('<b>Revenue != cash received.</b> Penghasilan diperoleh dan uang diterima dapat terjadi pada tanggal berbeda.','contextexample'))
        if section=='groups' and index==4:
            story.append(p('<b>Expense != cash paid.</b> Beban terjadi dan pembayaran bisa berbeda periode.','contextexample'))
        if section=='abbreviations' and index==7:
            story.append(p('<b>Profit != bank balance.</b> Modal, pinjaman, pembelian aset, deposit dan waktu pembayaran juga mengubah saldo bank.','contextexample'))
        story.append(p('<b>Batas contoh:</b> '+escape(topic['limit']),'contextlimit'))
        for app,label in [('erpnext','ERPNext'),('odoo','Odoo Community')]:
            record=manifest['apps'][app][topic['screens'][app]]
            story.append(p('<b>'+label+':</b> '+escape(topic[app]),'contextcaption'))
            raw=io.BytesIO(base64.b64decode(image_data(state/'proposal-guides/screens',record).split(',',1)[1]))
            story += [Image(raw,width=468,height=234),Spacer(1,7)]
        story.append(p('QA Accounting A · '+topic['id']+' · layar asli 17 Desember 2026. Baca periode/filter pada gambar. Bukan master AIZE/EBM atau faktur Budi 31210.','contextfoot'))
        pages.append({'page':13+i,'topic_id':topic['id'],'source':topic['source'],'title':row[0],'screens':topic['screens']})
    return {'groups':len(data['groups']),'abbreviations':len(data['abbreviations']),'terms':len(data['terms']),'sentences':len(data['sentences']),
            'paired_topic_pages':pages,'all_glossary_pages_have_both_apps':True,'screenshot_placements':len(topics)*2,'unique_context_screens':unique,
            'glossary_pages':list(range(13,13+len(topics))),'screens_reused_only_for_related_terms':True}
