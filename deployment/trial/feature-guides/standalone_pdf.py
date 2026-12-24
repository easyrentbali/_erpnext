"""Easy Rent multi-company guide and illustrated accounting glossary.

Only owned prose and accepted QA screenshots are used. No uploaded proposal is
opened or appended. Source financial data and application records are untouched.
"""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from decimal import Decimal, ROUND_HALF_UP
from xml.sax.saxutils import escape

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak

ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(Path(__file__).parent)]
from common import STATE,private_json,read_env,DEPLOYMENT_ENV
from demo_build import render,TITLES
from build import image_data
from glossary_pdf import append_glossary, TEXT_PAGES, SCREEN_PAGES

VERSION='1.4.0'
TOTAL_PAGES=12+TEXT_PAGES+SCREEN_PAGES
OUTPUT_NAME='Easy Rent - Glosarium Bergambar per Topik ERPNext Odoo - v1.4.0.pdf'
KEYS=['company','invoice-draft','invoice-posted','bill-draft','bill-posted','ledger-b','ledger-a']
STEPS=[
    ['1','Setup','Siapkan Company PT AIZE dan Company PT EBM.'],
    ['2','Setup','Customer internal PT AIZE mewakili Company AIZE; Supplier/Vendor internal PT EBM mewakili Company EBM. Atur akses dan pasangan internal.'],
    ['3','PT EBM','Buat faktur penjualan dengan Customer = PT AIZE. Posting faktur penggunaan kendaraan.'],
    ['4','PT AIZE','Buka draf tagihan otomatis dari EBM. Vendor = PT EBM. Finance memeriksa lalu menyetujui; jangan membuat tagihan lawan kedua.'],
    ['5','PT AIZE','Buat atau gunakan kembali Customer Budi, sebagai penyewa akhir.'],
    ['6','PT AIZE','Catat faktur Budi dengan referensi ERP operasional 31210. Jika sudah ada, tautkan/impor sekali; jangan input ulang.']]


APP_URLS={'erpnext':'https://erpnext-trial.easyrentbali.com','odoo':'https://odoo-trial.easyrentbali.com'}


def load_pdf_credentials(path=DEPLOYMENT_ENV):
    values=read_env(path,deployment=True)
    result={}
    for app,prefix in [('erpnext','ERP_FINANCE'),('odoo','ODOO_FINANCE')]:
        username=values.get(prefix+'_LOGIN');password=values.get(prefix+'_PASSWORD')
        if not username or not password:
            raise ValueError('Trial Finance credentials are unavailable for '+app)
        result[app]={'username':username,'password':password}
    return result


def comparison_scores(comparison):
    categories=comparison['categories']
    if sum(c['weight'] for c in categories)!=100 or any(c['weight']<=0 for c in categories):
        raise ValueError('Comparison weights must total100')
    scores={}
    for app in APP_URLS:
        if any(not 0<=c[app]<=10 for c in categories):
            raise ValueError('Comparison score out of range')
        total=sum((Decimal(str(c[app]))*c['weight']/100 for c in categories),Decimal(0))
        scores[app]=str(total.quantize(Decimal('0.1'),rounding=ROUND_HALF_UP))
    return scores


def build(output,state=STATE,*,credentials):
    output=Path(output)
    if output.is_symlink():
        raise ValueError('Output must not be a symlink')
    for app in APP_URLS:
        if not credentials.get(app,{}).get('username') or not credentials.get(app,{}).get('password'):
            raise ValueError('Both trial Finance credentials are required')
    comparison=json.loads((Path(__file__).parent/'comparison.json').read_text())
    scores=comparison_scores(comparison)
    captures=json.loads((state/'proposal-guides/intercompany-demo.private.json').read_text())
    screens=state/'proposal-guides/screens'
    # Reuse the HTML's accounting/evidence guards, including ledger company,
    # exact amounts, historical draft proof and original-source reconciliation.
    for app in ['erpnext','odoo']:
        render(app,captures,screens)
    ink=colors.HexColor('#20242a');muted=colors.HexColor('#525b66');line=colors.HexColor('#dbe0e5')
    styles={
        'body':ParagraphStyle('body',fontName='Helvetica',fontSize=10,leading=14,spaceAfter=9,textColor=ink),
        'small':ParagraphStyle('small',fontName='Helvetica',fontSize=8.4,leading=11.4,spaceAfter=5,textColor=muted),
        'title':ParagraphStyle('title',fontName='Helvetica-Bold',fontSize=23,leading=28,spaceAfter=15,textColor=ink),
        'sub':ParagraphStyle('sub',fontName='Helvetica-Bold',fontSize=13,leading=17,spaceBefore=10,spaceAfter=8,textColor=ink),
        'walktitle':ParagraphStyle('walktitle',fontName='Helvetica-Bold',fontSize=17,leading=20,spaceAfter=6,textColor=ink),
        'walknote':ParagraphStyle('walknote',fontName='Helvetica',fontSize=7.4,leading=9,spaceAfter=4,textColor=muted),
        'stepbody':ParagraphStyle('stepbody',fontName='Helvetica',fontSize=9,leading=11,spaceAfter=3,textColor=ink),
        'refroute':ParagraphStyle('refroute',fontName='Helvetica',fontSize=8,leading=10,spaceAfter=3,textColor=muted),
        'refmeaning':ParagraphStyle('refmeaning',fontName='Helvetica',fontSize=9,leading=11,spaceAfter=4,textColor=ink),
        'reftitle':ParagraphStyle('reftitle',fontName='Helvetica-Bold',fontSize=11,leading=13,spaceAfter=3,textColor=ink),
        'contexttitle':ParagraphStyle('contexttitle',fontName='Helvetica-Bold',fontSize=19,leading=23,spaceAfter=9,textColor=ink),
        'contextbody':ParagraphStyle('contextbody',fontName='Helvetica',fontSize=10,leading=13,spaceAfter=7,textColor=ink),
        'contextexample':ParagraphStyle('contextexample',fontName='Helvetica',fontSize=9,leading=12,spaceAfter=7,textColor=ink),
        'contextlimit':ParagraphStyle('contextlimit',fontName='Helvetica',fontSize=8.5,leading=11,spaceAfter=9,textColor=muted),
        'contextcaption':ParagraphStyle('contextcaption',fontName='Helvetica',fontSize=9,leading=11,spaceBefore=3,spaceAfter=4,textColor=ink),
        'contextfoot':ParagraphStyle('contextfoot',fontName='Helvetica',fontSize=7.3,leading=9,spaceAfter=0,textColor=muted),
        'step':ParagraphStyle('step',fontName='Helvetica-Bold',fontSize=11,leading=14,spaceAfter=6,textColor=ink),
        'cell':ParagraphStyle('cell',fontName='Helvetica',fontSize=9,leading=12.2,spaceAfter=0,textColor=ink)}
    p=lambda text,style='body':Paragraph(text,styles[style])
    def table(rows,widths,compact=False):
        result=Table([[p(escape(str(cell)),'cell') for cell in row] for row in rows],colWidths=widths,hAlign='LEFT')
        result.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eef2f5')),('LINEBELOW',(0,0),(-1,-1),.4,line),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),4 if compact else 8),('BOTTOMPADDING',(0,0),(-1,-1),4 if compact else 8)]))
        return result
    story=[p('Easy Rent Bali<br/>Multi Company, pembukuan terpisah','title'),p('PT AIZE • PT EBM • Budi • ERP 31210','sub'),
        p('Panduan konsep dan urutan kerja untuk ERPNext dan Odoo Community. Satu transaksi antarperusahaan menghasilkan faktur penjual dan tagihan pembeli, sedangkan penjualan kepada penyewa akhir tetap merupakan transaksi lain.'),
        p('<b>Asumsi contoh:</b> PT AIZE menggunakan kendaraan milik PT EBM untuk melayani Budi. Peran pemilik/pengguna ini belum dikonfirmasi. Nama AIZE/EBM adalah padanan penjelasan; nama master QA pada gambar tetap asli.'),
        p('Siapa perusahaan dan siapa pelanggan?','sub'),
        table([['Objek','Peran'],['Company A: PT AIZE','Badan usaha yang menyewakan kepada Budi dan menerima tagihan penggunaan kendaraan dari EBM.'],['Company B: PT EBM','Badan usaha pemilik kendaraan; menagih AIZE atas penggunaan kendaraan.'],['Customer internal PT AIZE','Kontak yang mewakili AIZE pada faktur EBM. Bukan penyewa akhir.'],['Supplier / Vendor internal PT EBM','Kontak yang mewakili EBM pada tagihan milik AIZE.'],['Customer luar: Budi','Penyewa akhir pada faktur penjualan AIZE; referensi ERP operasional 31210.']],[155,356]),
        Spacer(1,14),p('<b>Pemisahan buku mengikuti Company dokumen.</b> Kontak pelanggan dapat dibagikan atau dibatasi sesuai kebijakan dan hak akses. Tidak wajib menggandakan semua customer agar jurnal terpisah.'),
        p('Baca panduan','sub'),p('Halaman 2: enam langkah setup/input. Halaman 3: nomor dokumen dan dampak jurnal. Halaman 4: perbandingan dan akses privat. <link href="#erpnext-start" color="#1d5a83">Halaman 5-8: ERPNext</link>. <link href="#odoo-start" color="#1d5a83">Halaman 9-12: Odoo</link>. <link href="#glossary-start" color="#1d5a83">Halaman 13-56: satu topik glosarium per halaman, masing-masing dengan layar ERPNext dan Odoo</link>. Setiap definisi langsung diikuti dua konteks aplikasi, bukan lampiran gambar terpisah.','small'),
        PageBreak(),p('Urutan setup dan input','title'),p('Setup dilakukan sekali. Penagihan antarperusahaan dan faktur Budi adalah dua alur terpisah. Tabel ini berlaku untuk kedua aplikasi.'),
        table([['Step','Where','Action'],*STEPS],[38,80,393]),
        Spacer(1,12),p('Apa yang otomatis?','sub'),p('<b>Langkah 3 → draf pada langkah 4.</b> Setelah faktur internal EBM kepada AIZE diposting, aturan yang telah dikonfigurasi membuat satu draf tagihan AIZE. Finance AIZE tetap harus memeriksa dan menyetujuinya. Jangan mengetik ulang tagihan hasil otomatis.'),
        p('<b>Langkah 5-6 boleh dilakukan lebih dulu.</b> Faktur Budi 31210 belum otomatis memicu faktur internal EBM. Integrasi ERP operasional dan pembuatan transaksi internal dari pemesanan pelanggan belum diimplementasikan.'),
        p('Penerapan pada masing-masing aplikasi','sub'),p('<b>ERPNext:</b> Company AIZE/EBM; Customer internal dengan <b>Represents Company = AIZE</b>; Supplier internal dengan <b>Represents Company = EBM</b>; allowed companies serta aturan pasangan harus cocok. Company faktur EBM dan Customer AIZE adalah field yang berbeda.'),
        p('<b>Odoo:</b> gunakan partner perusahaan yang terhubung ke AIZE/EBM dan Company dokumen yang tepat. Faktur EBM memakai Pelanggan AIZE; tagihan AIZE memakai Vendor EBM. Budi adalah kontak pelanggan luar tersendiri.'),
        p('Gambar pada halaman berikut memperlihatkan alur QA yang sudah diuji. Setup produksi dan transaksi Budi tidak dibuktikan oleh gambar QA tersebut.','small'),
        PageBreak(),p('Nomor dokumen dan pembukuan','title'),
        table([['Dokumen','Company / pihak','Nomor / referensi'],['Faktur pelanggan luar','PT AIZE → Budi','ERP operasional 31210. Nominal, tanggal, pajak dan status pembayaran belum diberikan.'],['Faktur antarperusahaan','PT EBM → PT AIZE','Nomor faktur EBM tersendiri. Bukan nomor 31210.'],['Tagihan antarperusahaan','PT AIZE menerima dari PT EBM','Nomor tagihan AIZE tersendiri; merujuk faktur EBM.']],[128,160,223]),
        Spacer(1,10),p('<b>ERP 31210 bukan nomor bersama ketiga dokumen.</b> Referensi tambahan “ERP 31210 / Budi” dapat diusulkan pada dokumen internal untuk penelusuran. Penerusan referensi itu belum dibuat atau diuji. Faktur 31210 belum diimpor atau diverifikasi dalam kedua trial; jika sudah ada pada sistem asal, tautkan atau impor sekali.'),
        p('Dampak jurnal internal: contoh QA Rp1.250.000','sub'),
        table([['Buku','Debit','Kredit'],['EBM / B, faktur diposting','Piutang AIZE: 1.250.000','Pendapatan: 1.250.000'],['AIZE / A, tagihan masih draf','Belum ada jurnal diposting','Belum ada jurnal diposting'],['AIZE / A, Finance menyetujui','Beban sewa: 1.250.000','Utang EBM: 1.250.000']],[151,180,180]),
        Spacer(1,10),p('Faktur Budi: AIZE mencatat debit piutang Budi dan kredit pendapatan AIZE sebesar nilai faktur sebenarnya. Nilai Rp1.250.000 di atas hanya transaksi internal QA, bukan nominal faktur Budi. Pembayaran bank adalah proses terpisah.'),
        p('Bukti dan batas contoh','sub'),p('ERPNext: <b>ACC-SINV-2026-00793 → ACC-PINV-2026-00142</b>.<br/>Odoo: <b>INV/2026/00006 → BILL/2026/12/0004</b>.<br/>Keduanya memakai QA B → QA A, jasa positif tanpa pajak dalam IDR. Gambar merekam tahap draf dan posting; dokumen kini sudah diposting dan belum dibayar.'),
        p('Customer Budi, PT AIZE/PT EBM dan referensi 31210 dalam narasi belum diterapkan ke master QA. Tidak ada transaksi keuangan atau data pelanggan yang diubah untuk dokumen ini. Pajak, mata uang asing, refund, booking, perpindahan aset dan eliminasi konsolidasi membutuhkan pemetaan/pengujian tersendiri.','small')]
    story += [PageBreak(),p('Perbandingan dan akses trial','title'),
        p('Skor tinjauan kualitatif, skala 0-10. Fokus: trial akuntansi yang terpasang; bukan benchmark kecepatan atau bukti seluruh kebutuhan bisnis siap produksi.','small'),
        table([['Aplikasi','Skor','Alasan skor'],*[[comparison['apps'][app]['name'],scores[app]+' / 10',comparison['apps'][app]['reason']] for app in APP_URLS]],[108,62,341]),
        Spacer(1,8),
        table([['Kriteria','Bobot','ERPNext','Odoo'],*[[c['name'],str(c['weight'])+'%',str(c['erpnext']),str(c['odoo'])] for c in comparison['categories']]],[311,60,70,70],compact=True),
        Spacer(1,8),p('Total = jumlah skor kriteria × bobot; dibulatkan satu desimal. Selisih 0,1 bukan perbedaan akurasi jurnal: keduanya cocok dengan sumber. Odoo lebih nyaman untuk pemilih perusahaan; ERPNext lebih sederhana dari sisi rakitan add-on.','small'),
        p('Batas kesiapan: dari 49 butir, masing-masing 15 terverifikasi; ERPNext 7 belum tersedia / Odoo 20 belum tersedia. Rental/booking, invoice Budi 31210 dan integrasi produksi belum dibuktikan penuh. Skor tidak menggantikan UAT Finance.','small')]
    for app in APP_URLS:
        login=credentials[app];url=APP_URLS[app]
        box=Table([[[p('<b>'+escape(comparison['apps'][app]['name'])+' — akun Finance trial</b>'),
            p('<link href="'+url+'" color="#1d5a83">'+url+'</link>','body'),
            p('<b>Username:</b> '+escape(login['username'])+'<br/><b>Password:</b> '+escape(login['password']),'body')]]],colWidths=[511],hAlign='LEFT')
        box.setStyle(TableStyle([('BOX',(0,0),(-1,-1),1,ink),('LEFTPADDING',(0,0),(-1,-1),12),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),4)]))
        story += [Spacer(1,8),box]
    story.append(p('Akun Finance untuk mencoba alur; setup tetap mengikuti izin pengguna. Privat — PDF ini memuat akun trial. Kredensial infrastruktur/database tidak disertakan.','small'))
    titles={'erpnext':'ERPNext','odoo':'Odoo Community'}
    for app in ['erpnext','odoo']:
        data=captures[app]
        # Compact summaries keep two uncropped, large screenshots on A4.
        # Full explanations remain in the HTML; meanings/states are preserved.
        descriptions=[
            'B adalah pemilik kendaraan. Pilih QA Accounting B sebagai perusahaan penerbit faktur; pilihan tampilan tidak memindahkan dokumen antarperusahaan.',
            'Di buku B, pilih Customer internal A. Isi satu jasa, qty 1, Rp1.250.000 tanpa pajak. Tanggal 16 Desember 2026; jatuh tempo 31 Desember. Simpan draf.',
            ('Kirim / Submit dan konfirmasi Ya' if app=='erpnext' else 'Konfirmasi')+' faktur B. Piutang dan pendapatan tercatat; tepat satu draf tagihan A dibuat otomatis dalam transaksi yang sama.',
            'Beralih ke A. Periksa Vendor B, faktur sumber, jasa, tanggal dan nilai. Tagihan draf sudah tersimpan, tetapi belum mempunyai jurnal yang diposting.',
            'Finance A memeriksa lalu '+('Kirim / Submit' if app=='erpnext' else 'Konfirmasi')+'. A mencatat beban dan utang. Persetujuan A tidak memberi pengguna A akses ke buku privat B.',
            'Buku B: debit piutang kepada A Rp1.250.000; kredit pendapatan Rp1.250.000. Kedua baris milik B dan terkait faktur yang sama.',
            'Buku A setelah persetujuan: debit beban Rp1.250.000; kredit utang B Rp1.250.000. Piutang B = utang A; jurnal tetap terpisah.'
        ]
        for start,stop in [(0,2),(2,4),(4,6),(6,7)]:
            story += [PageBreak(),p(('<a name="'+app+'-start"/>' if start==0 else '')+titles[app]+' · langkah '+str(start+1)+('-'+str(stop) if stop-start>1 else ''),'walktitle'),p('QA B = EBM; QA A = AIZE. Gambar dan nomor QA asli; bukan faktur Budi 31210.','walknote')]
            for i in range(start,stop):
                key=KEYS[i];record=data['screens'][key]
                # image_data checks basename, symlink, PNG signature, size and SHA.
                raw=io.BytesIO(base64.b64decode(image_data(screens,record).split(',',1)[1]))
                shot=Image(raw,width=468,height=292.5)
                story += [p(str(i+1)+'. '+escape(TITLES[i]),'step'),
                    p(escape(descriptions[i]),'stepbody'),
                    p(escape(record['breadcrumb']),'walknote'),shot,Spacer(1,8)]
            if start==6:
                story += [Spacer(1,10),p('Baca hasil pada dokumen yang sama','sub'),p('Faktur B: <b>'+escape(data['invoice_name'])+'</b>.<br/>Tagihan A: <b>'+escape(data['bill_name'])+'</b>.<br/>Piutang B dan utang A: Rp1.250.000 masing-masing; tetap terpisah per Company.','small'),p('Langkah 1-7 ini merangkum walkthrough HTML. Untuk melihat nama field atau baris jurnal lebih dekat, perbesar PDF atau buka gambar inline pada HTML masing-masing aplikasi.','small')]
    glossary=append_glossary(story,state,p,table)
    def footer(canvas,document):
        canvas.saveState();canvas.setFont('Helvetica',8);canvas.setFillColor(muted);canvas.drawString(42,23,'Easy Rent Bali | Akuntansi dan Multi Company | '+VERSION);canvas.drawRightString(A4[0]-42,23,str(document.page)+' / '+str(TOTAL_PAGES));canvas.restoreState()
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix='.easyrent-guide-',suffix='.pdf',dir=output.parent)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'wb') as stream:
            SimpleDocTemplate(stream,pagesize=A4,leftMargin=42,rightMargin=42,topMargin=34,bottomMargin=37,title='Easy Rent Bali - Multi Company PT AIZE PT EBM - ERPNext dan Odoo',author='Easy Rent Bali',subject='Konsep multi-company Budi ERP31210, COA, glosarium akuntansi dan layar ERPNext/Odoo',invariant=1).build(story,onFirstPage=footer,onLaterPages=footer)
        pdf=PdfReader(name);text='\n'.join(page.extract_text() for page in pdf.pages)
        if len(pdf.pages)!=TOTAL_PAGES or 'foxbyte' in text.lower()+str(pdf.metadata).lower():
            raise ValueError('Guide must have '+str(TOTAL_PAGES)+' owned documentation pages only; actual '+str(len(pdf.pages)))
        if [len(page.images) for page in pdf.pages]!=[0,0,0,0,2,2,2,1,2,2,2,1]+[0]*TEXT_PAGES+[2]*SCREEN_PAGES:
            raise ValueError('Every HTML step requires its own accepted screenshot')
        os.replace(name,output)
    finally:
        if os.path.exists(name):os.unlink(name)
    receipt={'path':str(output),'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'bytes':output.stat().st_size,'version':VERSION,'pages':TOTAL_PAGES,'concept_pages':[1,2,3],'erpnext_pages':[5,6,7,8],'odoo_pages':[9,10,11,12],'comparison_access_page':4,'comparison_scores':scores,'credentials_included':True,'credential_values_recorded':False,'app_urls':APP_URLS,'screenshots':14+SCREEN_PAGES*2,'steps_per_page_max':2,'screenshot_width_pt':468,'previous_width_pt':212,'original_proposal_included':False,'branding':'Easy Rent Bali','six_step_table':STEPS,'app_writes':False,'glossary':glossary}
    private_json(state/'proposal-guides/standalone-pdf.private.json',receipt)
    return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=Path.home()/'Downloads'/OUTPUT_NAME);args=parser.parse_args()
    print(json.dumps(build(args.output,credentials=load_pdf_credentials())))
