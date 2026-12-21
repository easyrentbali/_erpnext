"""New private real-source edition; never overwrites any prior PDF edition."""
import argparse
import base64
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import SimpleDocTemplate,Paragraph,Table,TableStyle,Spacer,Image,PageBreak
from pypdf import PdfReader
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(Path(__file__).parent)]
from common import STATE,private_json
from standalone_pdf import load_pdf_credentials,comparison_scores
from glossary_pdf import load_inventory
from build import image_data,route_url
VERSION='2.0.0'
OUTPUT='Easy Rent - Data GDB PT EBM PT AIZE BUDI Avanza - ERPNext Odoo - v2.0.0.pdf'
APP_URLS={'erpnext':'https://erpnext-trial.easyrentbali.com/full-data','odoo':'https://odoo-trial.easyrentbali.com/web/login?db=accounting_full_gdb_20261218'}


def build(output=None):
    state=STATE/'full-gdb-20261218';profile=json.loads((state/'real-profile.private.json').read_text());manifest=json.loads((state/'real-captures.private.json').read_text());source=json.loads((state/'full-native-manifest.private.json').read_text())
    for app in APP_URLS:
        verified=json.loads((state/(app+'-independent-verification.json')).read_text());opening=json.loads((state/(app+'-opening-receipt.json')).read_text());archive=json.loads((state/(app+'-archive-receipt.json')).read_text())
        if not verified['passed'] or verified['operations']!=19675 or not opening['passed'] or archive['rows']!=441496:raise ValueError('Full imported source acceptance is incomplete')
        if manifest['cleanup'][app]['survivors'] or manifest['cleanup'][app]['after_vault_delete']['survivors']:raise ValueError('Owned browser cleanup incomplete')
    data,topics=load_inventory();overrides=json.loads((Path(__file__).parent/'real_topics.json').read_text());inventory={r['id']:r for r in overrides['topics']}
    if set(inventory)!={r['id'] for r in topics}:raise ValueError('Real glossary topic inventory incomplete')
    ink=colors.HexColor('#20242a');muted=colors.HexColor('#525b66');line=colors.HexColor('#dbe0e5')
    styles={name:ParagraphStyle(name,fontName=font,fontSize=size,leading=leading,spaceAfter=space,textColor=muted if name in ['note','foot'] else ink) for name,font,size,leading,space in [('title','Helvetica-Bold',22,27,13),('sub','Helvetica-Bold',13,17,8),('body','Helvetica',10,14,8),('small','Helvetica',9,12,7),('cell','Helvetica',9,12,0),('topic','Helvetica-Bold',19,23,9),('caption','Helvetica',9,11,5),('note','Helvetica',8.3,11,8),('foot','Helvetica',7.3,9,0)]}
    def p(text,style='body'):return Paragraph(text,styles[style])
    def table(rows,widths):
        t=Table([[p(escape(str(c)),'cell') for c in row] for row in rows],colWidths=widths,hAlign='LEFT')
        t.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eef2f5')),('LINEBELOW',(0,0),(-1,-1),.4,line),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]));return t
    def shot(app,key,caption):
        r=manifest['apps'][app].get(key)
        if not r or not r.get('passed') or r.get('database')!='accounting_full_gdb_20261218' or r.get('viewport')!=[1600,800]:raise ValueError('Missing/wrong native real-source screen '+app+'/'+key)
        route_url(app,r['url']);raw=base64.b64decode(image_data(state/'screens',r).split(',',1)[1]);return [p('<b>'+('ERPNext' if app=='erpnext' else 'Odoo Community')+':</b> '+escape(caption),'caption'),Image(io.BytesIO(raw),width=468,height=234),Spacer(1,7)]
    story=[p('Easy Rent Bali<br/>Akuntansi dengan data GDB asli','title'),p('PT EBM · PT AIZE · BUDI · Toyota Avanza','sub'),
      p('Panduan ini memakai hasil impor GDB lengkap pada database baru ERPNext dan Odoo. Nama pelanggan, kendaraan, nomor referensi dan nominal asli dipertahankan. Contoh antarperusahaan dibedakan dari transaksi sumber.'),
      table([['Identitas','Makna pada dokumen ini'],['PT EBM','Nama ringkas untuk PT EASY RENT BALI MOBILINDO, perusahaan sumber GDB.'],['BUDI','Customer sumber ID 205. Faktur asli PI 27900,1 Maret 2026, Rp360.000.'],['Toyota Avanza','Item CAR-AV-1506: TOYOTA AVANZA L 1506 BAV pada faktur BUDI.'],['Pembayaran BUDI','Rp360.000 pada2 Maret 2026, dicocokkan ke PI 27900 dari referensi sumber.'],['PT AIZE','Company tambahan untuk ilustrasi pembukuan terpisah. Tidak berasal dari master Company GDB.']],[135,376]),
      Spacer(1,12),p('Koreksi contoh sebelumnya','sub'),p('<b>PI 31210 bukan faktur BUDI.</b> Dalam GDB, PI 31210 adalah CTRIP - AINNO,17 September 2026, Rp1.400.000. Panduan lama memakai pasangan Budi/31210 sebagai ilustrasi sebelum sumber diperiksa. Di edisi ini contoh sumber BUDI menggunakan PI 27900.'),
      p('Halaman 2: alur dan input. Halaman 3: isi impor dan batas sumber. Halaman 4: perbandingan/akses privat. Halaman 5–12: dokumen bernama asli di masing-masing app. Halaman 13–56: glosarium, satu topik dengan kedua aplikasi pada halaman yang sama.','small'),
      PageBreak(),p('Alur sumber dan ilustrasi internal','title'),
      table([['Langkah','Company','Yang dilakukan / ditemukan'],['1','PT EBM','Impor COA, customer BUDI, item Avanza dan semua riwayat yang didukung; jangan input ulang transaksi sumber.'],['2','PT EBM','Buka faktur BUDI dengan referensi asli PI 27900. Nomor native aplikasi dapat berbeda; field Referensi Zahir Asli menyimpan nomor sumber.'],['3','PT EBM','Lihat pembayaran Rp360.000 tanggal2Maret dan alokasi ke PI 27900; saldo faktur sumber menjadi nol.'],['4','PT EBM / PT AIZE','Ilustrasi terpisah: PT AIZE menjadi customer internal EBM; PT EBM menjadi vendor internal AIZE.'],['5','PT EBM','Draf faktur contoh Avanza kepada PT AIZE, Rp250.000. Harga/peran pemilik masih ilustrasi, tidak berasal dari invoice BUDI.'],['6','PT AIZE','Draf tagihan contoh dari PT EBM. Kedua dokumen ilustrasi belum diposting dan bukan pasangan otomatis yang sudah disetujui.']],[37,115,359]),
      Spacer(1,12),p('Dua alur yang tidak boleh dicampur','sub'),p('<b>Impor asli:</b> PT EBM → BUDI → pembayaran sumber. <b>Ilustrasi:</b> PT EBM → PT AIZE → tagihan AIZE. Nama orang atau mobil yang sama tidak berarti kedua alur adalah transaksi yang sama.'),
      p('Otomasi B→A pada trial lama pernah diuji dengan perusahaan QA. Edisi database baru memperlihatkan draf bernama nyata yang belum diposting; aturan otomatis produksi tidak diaktifkan. Menyetujui contoh internal bukan langkah untuk menyalin invoice BUDI.'),
      PageBreak(),p('Apa yang diimpor dan apa batasnya','title'),
      table([['Lapisan','Isi / verifikasi'],['Sumber lengkap','140 tabel + 100 view, 441.496 baris, seluruh field/BLOB disimpan sebagai arsip privat admin. Upload asli tetap sama.'],['Native master','153 akun, 761 pihak, 166 item; nama asli dan detail sumber tetap dapat ditelusuri.'],['Aktivitas uang','19.675 operasi: 6.188 faktur penjualan, 753 tagihan dan 12.734 operasi lain, termasuk 3.279 pembayaran native dan 4.412 alokasi sumber.'],['Representasi khusus','22 operasi legacy menjadi jurnal native dengan debit/kredit sesuai pembulatan sen native; alasan dan angka mentah asli diarsipkan. Ini bukan 22 faktur native yang direkonstruksi.'],['Saldo awal','27 saldo akun dicocokkan dengan HISTORY Desember 2025. 19 rincian vendor asli.3 saldo tanpa rincian pihak menggunakan label holding teknis migrasi eksplisit, bukan customer sebenarnya.'],['Operasional legacy','Semua tabel tersimpan. Arsip bukan klaim payroll/booking/inventory/security menjadi seluruhnya modul native. Password/script lama tidak diaktifkan.']],[126,385]),
      Spacer(1,10),p('Saldo awal yang masih memerlukan rincian Finance','sub'),p('Piutang Usaha Rp604.132.056; Utang Deposit Rp49.000.000; Utang Mobil Titipan Rp6.750.000. Label: <b>Saldo awal GDB - rincian pihak belum tersedia</b>. Nominal tidak dibuat-buat; pihak rinci belum tersedia di sumber yang dapat dipakai.'),
      p('Cache HISTORY sesudah periode awal tidak selalu sama dengan perhitungan ulang ledger. Penerimaan ini memverifikasi sumber journal/date/account dan saldo awal; tidak mengklaim laporan lama yang cached adalah laporan pajak tersertifikasi. Tidak ada plug selisih, pembetulan sumber, pengiriman pajak atau sinkronisasi bank langsung.','small'),
      PageBreak(),p('Perbandingan dan akses privat','title')]
    comparison=json.loads((Path(__file__).parent/'comparison.json').read_text());scores=comparison_scores(comparison)
    story += [p('Skor kualitatif trial sebelumnya, bukan nilai sertifikasi migrasi atau benchmark. Impor baru diverifikasi terpisah berdasarkan identitas dan nilai sumber.','small'),table([['Aplikasi','Skor','Alasan'],*[[comparison['apps'][a]['name'],scores[a]+' / 10',comparison['apps'][a]['reason']] for a in APP_URLS]],[108,62,341]),Spacer(1,10)]
    credentials=load_pdf_credentials()
    for app in APP_URLS:
        login=credentials[app];url=APP_URLS[app];box=Table([[[p('<b>'+comparison['apps'][app]['name']+' · database lengkap</b>'),p('<link href="'+url+'" color="#1d5a83">'+escape(url)+'</link>','small'),p('<b>Username:</b> '+escape(login['username'])+'<br/><b>Password:</b> '+escape(login['password']))]]],colWidths=[511]);box.setStyle(TableStyle([('BOX',(0,0),(-1,-1),1,ink),('LEFTPADDING',(0,0),(-1,-1),12),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),6)]));story += [box,Spacer(1,12)]
    story += [p('Bahasa Indonesia aktif; English tetap tersedia melalui preferensi pengguna. Link dataset lama tetap terpisah. PDF memuat akun Finance trial: simpan privat. Kredensial database/infrastruktur tidak disertakan.','small')]
    walks=[('company','Pilih Company PT EBM untuk membaca sumber; PT AIZE hanya Company ilustrasi.'),('customer','BUDI adalah master customer asli205. Tidak diganti dengan customer lain.'),('vehicle','CAR-AV-1506, TOYOTA AVANZA L1506BAV adalah item kendaraan pada faktur BUDI.'),('invoice','PI 27900:1 Maret 2026, Rp360.000. Nomor native dan referensi sumber ditampilkan terpisah.'),('invoice-gl','Jurnal invoice yang sama: debit Piutang Usaha, kredit Pendapatan Sewa Mobil. Nilai Rp360.000.'),('payment','Penerimaan sumber2 Maret 2026, Rp360.000, dialokasikan ke invoice BUDI. Tidak ada penerimaan kedua.'),('internal-sale','ILUSTRASI: draf PT EBM kepada PT AIZE untuk Avanza Rp250.000. Tidak diposting; bukan invoice BUDI.'),('internal-bill','ILUSTRASI: draf PT AIZE dari PT EBM Rp250.000. Tidak diposting atau diklaim terbentuk otomatis.')]
    for app in APP_URLS:
        for start in range(0,8,2):
            story += [PageBreak(),p(('ERPNext' if app=='erpnext' else 'Odoo Community')+' · contoh sumber '+str(start+1)+'-'+str(start+2),'sub')]
            for key,caption in walks[start:start+2]:story += shot(app,key,caption)
            story.append(p('Referensi transaksi asli dipertahankan. Label ILUSTRASI menunjukkan draf tambahan di luar riwayat GDB.','foot'))
    topic_pages=[]
    for i,topic in enumerate(topics):
        section,index=topic['source'];row=data[section][index];real=inventory[topic['id']]
        story += [PageBreak(),p(escape(row[0]),'topic')]
        text=('<b>'+escape(row[1])+'</b>. '+escape(row[2])) if section=='abbreviations' else escape(row[1])
        story.append(p(text,'body'));story.append(p('<b>Contoh nama asli:</b> '+escape(real['example']),'small'))
        if topic['id']=='A01':story.append(p('Kode 1000 Kas, 2000 Deposit dan 4000 Pendapatan hanyalah contoh umum. COA EBM memakai nomor asli yang berbeda.','note'))
        if topic.get('sentence') is not None:

            sentence=data['sentences'][topic['sentence']];story.append(p('<b>Kalimat kerja:</b> '+escape(sentence[0])+'<br/>'+escape(sentence[1]),'small'))
        story.append(p('<b>Batas:</b> '+escape(real['limit']),'note'))
        for app in APP_URLS:story += shot(app,real['screens'][app],real[app])
        story.append(p('Data GDB: PT EBM. PT AIZE adalah ilustrasi terpisah. Tanggal/filter pada gambar tetap menjadi konteks laporan. '+topic['id'],'foot'));topic_pages.append({'page':13+i,'id':topic['id'],'source':topic['source'],'screens':real['screens']})
    output=Path(output or Path.home()/'Downloads'/OUTPUT)
    if output.is_symlink():raise ValueError('Symlink output forbidden')
    def footer(c,doc):
        c.saveState();c.setFont('Helvetica',8);c.setFillColor(muted);c.drawString(42,23,'Easy Rent Bali | Data GDB asli + ilustrasi | '+VERSION);c.drawRightString(A4[0]-42,23,str(doc.page)+' / 56');c.restoreState()
    fd,name=tempfile.mkstemp(prefix='.real-gdb-guide-',suffix='.pdf',dir=output.parent)
    try:
        os.fchmod(fd,0o600)
        with os.fdopen(fd,'wb') as stream:SimpleDocTemplate(stream,pagesize=A4,leftMargin=42,rightMargin=42,topMargin=34,bottomMargin=37,title='Easy Rent - Data GDB PT EBM PT AIZE BUDI Avanza - ERPNext Odoo',author='Easy Rent Bali',subject='Data asli GDB, PT EBM/BUDI/PI 27900, ilustrasi PT AIZE dan glosarium bergambar',invariant=1).build(story,onFirstPage=footer,onLaterPages=footer)
        pdf=PdfReader(name)
        if len(pdf.pages)!=56:raise ValueError('Expected56pages,actual'+str(len(pdf.pages)))
        for page in pdf.pages[4:]:
            if len(page.images)!=2:raise ValueError('Every app/glossary page needs two accepted images')
        text=' '.join(p.extract_text() for p in pdf.pages)
        if any(x in text for x in ['QA Accounting','Synthetic QA','QA Bank','QA Payable']):raise ValueError('Old QA wording in real guide')
        os.replace(name,output)
    finally:
        if os.path.exists(name):os.unlink(name)
    receipt={'path':str(output),'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'version':VERSION,'pages':56,'source_sha256':source['source_sha256'],'source_profile':profile,'topic_pages':topic_pages,'screenshot_placements':104,'credentials_only_page4':True,'real_finance_values_recorded':False}
    private_json(state/'real-pdf.private.json',receipt);print(json.dumps({k:v for k,v in receipt.items() if k not in ['source_profile','topic_pages']}));return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path);build(p.parse_args().output)
