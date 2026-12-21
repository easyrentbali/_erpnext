"""Prepend explicit internal/external party clarification to an unchanged proposal.

Runs in the private pdf-tools environment; no server or application write.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
from xml.sax.saxutils import escape

from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from common import STATE,private_json

VERSION='1.2.0'
ORIGINAL_SHA='4a3d0fccc4eff580ded9a2552712fb08e762ccf3aa9e590fe11e9d1043731241'
OUTPUT_NAME='Proposal Foxbyte - Klarifikasi Multi Company A B.pdf'


def build(original,output,state=STATE):
    original=Path(original);output=Path(output)
    if original.resolve()==output.resolve() or output.is_symlink():
        raise ValueError('Keep the original proposal unchanged')
    content=original.read_bytes()
    if hashlib.sha256(content).hexdigest()!=ORIGINAL_SHA:
        raise ValueError('Unexpected original proposal source')
    captures=json.loads((state/'proposal-guides/intercompany-demo.private.json').read_text())
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name='BodyID',fontName='Helvetica',fontSize=10,leading=14,spaceAfter=8,textColor=colors.HexColor('#20242a')))
    styles.add(ParagraphStyle(name='SmallID',parent=styles['BodyID'],fontSize=8,leading=11,spaceAfter=5))
    styles.add(ParagraphStyle(name='HeadingID',parent=styles['BodyID'],fontSize=21,leading=26,spaceAfter=13))
    styles.add(ParagraphStyle(name='SubID',parent=styles['BodyID'],fontSize=13,leading=17,spaceBefore=8,spaceAfter=8))
    styles.add(ParagraphStyle(name='CaptionID',parent=styles['SmallID'],alignment=TA_CENTER))
    p=lambda text,style='BodyID':Paragraph(text,styles[style])
    def table(rows,widths):
        result=Table([[p(escape(str(cell)),'SmallID') for cell in row] for row in rows],colWidths=widths,hAlign='LEFT')
        result.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#eef2f5')),('LINEBELOW',(0,0),(-1,0),.6,colors.HexColor('#9ca8b3')),('LINEBELOW',(0,1),(-1,-1),.3,colors.HexColor('#dbe0e5')),('LEFTPADDING',(0,0),(-1,-1),7),('RIGHTPADDING',(0,0),(-1,-1),7),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)]))
        return result
    story=[p('Multi Company:<br/>siapa perusahaan, siapa pelanggan?','HeadingID'),p('<b>Klarifikasi pembaca untuk halaman 5 proposal asli.</b> Dibuat 16 Desember 2026. Empat halaman awal ini adalah tambahan penjelasan Easy Rent, bukan perubahan penawaran, harga atau persetujuan vendor. Proposal asli 10 halaman disertakan sesudahnya.'),
        p('<b>A dan B adalah dua badan usaha internal.</b> Asumsi contoh: <b>PT AIZE = A</b> yang menyewakan kepada Budi; <b>PT EBM = B</b> pemilik kendaraan. Peran ini belum dikonfirmasi. Customer internal A berarti kontak perusahaan A di buku B, bukan penyewa akhir.'),
        table([['Objek','Makna dan tempat pencatatan'],['Company B: PT EBM','Pemilik kendaraan (asumsi); menerbitkan faktur internal kepada PT AIZE dengan nomor EBM tersendiri.'],['Customer internal A','Kontak A di transaksi penjualan B. Pada ERPNext, Customer mewakili Company A. Pada Odoo, partner A terhubung ke Company A.'],['Company A: PT AIZE','Pengguna kendaraan (asumsi); menerima tagihan EBM dan menerbitkan faktur pelanggan kepada Budi.'],['Supplier / Vendor internal B','Kontak B di transaksi pembelian A. Mewakili badan usaha B, bukan pemasok luar lain.'],['Pelanggan luar: Budi','Customer pada faktur ERP operasional 31210 milik PT AIZE. Budi bukan Company A. Nominal/tanggal/pajak/status pembayaran belum diberikan.']],[145,366]),
        Spacer(1,10),p('Dua transaksi yang berbeda','SubID'),p('<b>1. Antarperusahaan: B menagih A Rp1.250.000.</b> Posting faktur B membuat tepat satu draf tagihan A. Finance A memeriksa dan mempostingnya. B: debit piutang A / kredit pendapatan sewa. A: debit beban sewa / kredit utang B. Nilai kedua sisi masing-masing Rp1.250.000; draf A belum memiliki jurnal yang diposting.'),
        p('<b>2. Pelanggan luar: PT AIZE menagih Budi, faktur ERP 31210.</b> Ini transaksi tersendiri: debit piutang Budi / kredit pendapatan AIZE. Nominal belum diberikan. Transaksi Budi tidak dibuat atau diuji dalam demo. Pembayaran terpisah.'),
        p('<b>31210 bukan nomor bersama ketiga dokumen.</b> Faktur EBM dan tagihan AIZE memiliki nomor masing-masing. Referensi <b>ERP 31210 / Budi</b> dapat diusulkan untuk menghubungkannya; penerusan referensi belum diimplementasikan. Faktur 31210 tidak otomatis membuat pasangan internal: alur yang diuji dimulai dari posting faktur B kepada A.'),
        p('<b>Kunci pemisahan:</b> Company pada dokumen, pemetaan kontak internal, akun dan izin perusahaan. <b>Tidak wajib menggandakan setiap pelanggan luar.</b> Kontak dapat dibagikan atau dibatasi sesuai kebijakan, sementara jurnal dan piutang/utang tetap mengikuti perusahaan transaksi. Nama kontak yang mirip saja tidak memicu otomatisasi.'),
        p('Batas: otomatisasi yang telah diuji hanya pasangan QA B ke A, jasa positif tanpa pajak dalam IDR. Belum membuktikan booking, penjualan ke pelanggan luar, perpindahan aset kendaraan, pajak/valuta asing atau eliminasi konsolidasi. PT AIZE/PT EBM adalah padanan penjelasan; master QA tidak diganti. Integrasi/impor faktur ERP 31210 belum dilakukan; pemetaan produksi perlu disepakati.','SmallID')]
    story += [PageBreak(),p('Urutan input: AIZE, EBM dan Budi','HeadingID'),
        p('<b>Asumsi:</b> AIZE menyewakan kepada Budi; EBM pemilik kendaraan. Company, pihak lawan dan nomor dokumen adalah tiga hal yang berbeda.'),
        table([['Langkah','Company / tindakan','Hasil'],
            ['1. Setup perusahaan','Siapkan Company PT AIZE dan Company PT EBM.','Dua pembukuan terpisah, sesuai hak akses.'],
            ['2. Setup pihak internal','Customer internal PT AIZE mewakili Company AIZE dan dapat bertransaksi dengan EBM. Supplier/Vendor internal PT EBM mewakili Company EBM dan dapat bertransaksi dengan AIZE.','Pemetaan badan usaha untuk pasangan internal; nama kontak saja tidak cukup.'],
            ['3. Faktur internal di EBM','Company = PT EBM; Customer = PT AIZE. Buat dan posting faktur penggunaan kendaraan.','Piutang/pendapatan EBM dicatat. Draf tagihan AIZE dibuat otomatis bila aturan/izin cocok.'],
            ['4. Tagihan di AIZE','Company = PT AIZE; Vendor = PT EBM. Periksa dan setujui draf dari langkah 3.','Beban/utang AIZE dicatat. Jangan buat tagihan lawan kedua secara manual.'],
            ['5. Customer luar di AIZE','Buat atau gunakan kembali Customer Budi.','Kontak penyewa akhir; Budi bukan badan usaha AIZE.'],
            ['6. Faktur Budi di AIZE','Company = PT AIZE; Customer = Budi; referensi ERP operasional = 31210.','Piutang Budi/pendapatan AIZE. Jika 31210 sudah ada, tautkan/impor sekali; jangan input ulang.']],[88,237,186]),
        Spacer(1,12),p('<b>Langkah 5-6 boleh dilakukan sebelum penagihan internal.</b> Kedua alur terpisah. Posting faktur Budi 31210 belum otomatis memicu faktur EBM kepada AIZE. Alur yang telah diuji dimulai dari posting faktur internal B kepada A.'),
        p('<b>ERPNext:</b> siapkan Customer/Supplier internal, represents_company dan allowed companies. <b>Odoo:</b> gunakan partner perusahaan yang terhubung serta Company dokumen. Kontak Budi dapat dibagikan atau dibatasi sesuai kebijakan; pemisahan jurnal tidak mengharuskan duplikasi setiap customer.'),
        p('<b>Nomor dokumen:</b> ERP 31210 adalah faktur Budi, bukan nomor faktur EBM atau tagihan AIZE. Referensi ERP 31210 / Budi boleh diusulkan untuk keterlacakan dokumen internal, tetapi otomatisasi penerusan referensi/integrasi ERP operasional belum dibuat atau diuji.'),
        p('Ini petunjuk dokumentasi, bukan instruksi untuk menggandakan transaksi yang sudah ada. Tidak ada data pelanggan, invoice31210, nama master, atau catatan keuangan produksi yang diubah. Nominal, tanggal, pajak dan status pembayaran31210 belum diberikan.','SmallID')]
    for app,title in [('erpnext','ERPNext'),('odoo','Odoo Community')]:
        d=captures[app];story += [PageBreak(),p(title+': lihat identitas yang dipilih','HeadingID')]
        if app=='erpnext':
            explanation='<b>Company dokumen = QA Accounting B.</b> Field Customer bernama <b>QA IC Vehicle User A</b> adalah pelanggan internal yang mewakili <b>QA Accounting A</b>. Pada tagihan A, Supplier <b>QA IC Vehicle Owner B</b> mewakili perusahaan B. Ini dua kontak lawan transaksi untuk dua badan usaha.'
        else:
            explanation='<b>Company aktif/dokumen = QA Accounting B.</b> Field Pelanggan berisi <b>QA Accounting A</b>, yaitu partner internal perusahaan A. Pada tagihan milik A, field Vendor berisi <b>QA Accounting B</b>. Company adalah pemilik buku; Pelanggan/Vendor adalah pihak lawan.'
        story += [p(explanation),p('Faktur sumber B: <b>'+escape(d['invoice_name'])+'</b> → tagihan A: <b>'+escape(d['bill_name'])+'</b>. Satu input antarperusahaan, dua dokumen terkait; persetujuan Finance A tetap terpisah.','SmallID')]
        for key,caption in [('invoice-posted','B: faktur kepada kontak internal A sudah diposting.'),('bill-draft','A: tagihan dari kontak internal B dibuat otomatis sebagai draf.')]:
            shot=d['screens'][key];image_path=state/'proposal-guides/screens'/shot['image'];image=image_path.read_bytes()
            if Path(shot['image']).name!=shot['image'] or hashlib.sha256(image).hexdigest()!=shot['sha256'] or not shot['passed']:
                raise ValueError('Unaccepted screenshot evidence')
            width,height=ImageReader(io.BytesIO(image)).getSize();scale=min(511/width,266/height)
            story += [Image(io.BytesIO(image),width=width*scale,height=height*scale),p(caption,'CaptionID')]
        story += [p('Gambar asli data QA, direkam 16 Desember 2026. Draf pada gambar adalah tahap historis; kedua dokumen kini sudah diposting. Nilai Rp1.250.000 belum dibayar. Gambar tetap memakai nama dan nomor QA asli, bukan faktur Budi 31210. Contoh AIZE/EBM belum diterapkan ke master; faktur 31210 belum diimpor.','SmallID')]
    buffer=io.BytesIO()
    def footer(canvas,document):
        canvas.saveState();canvas.setFont('Helvetica',8);canvas.setFillColor(colors.HexColor('#525b66'));canvas.drawString(42,24,'Klarifikasi Easy Rent | 16 Desember 2026 | '+VERSION);canvas.drawRightString(A4[0]-42,24,'Tambahan '+str(document.page));canvas.restoreState()
    SimpleDocTemplate(buffer,pagesize=A4,rightMargin=42,leftMargin=42,topMargin=36,bottomMargin=38,title='Klarifikasi Multi Company A/B - Proposal Foxbyte',author='Easy Rent Bali').build(story,onFirstPage=footer,onLaterPages=footer)
    clarification=PdfReader(buffer)
    if len(clarification.pages)!=4:
        raise ValueError('Clarification overflowed its four designed pages')
    source=PdfReader(io.BytesIO(content));assert len(source.pages)==10
    writer=PdfWriter();writer.append(clarification);writer.append(source);writer.add_metadata({'/Title':'Proposal Foxbyte - Klarifikasi Multi Company A/B','/Author':'Easy Rent Bali (klarifikasi); Foxbyte (proposal asli)','/Subject':'Internal company counterpart versus external rental customer; original proposal preserved'})
    output.parent.mkdir(parents=True,exist_ok=True);temporary=output.with_suffix('.tmp.pdf')
    with temporary.open('wb') as stream:writer.write(stream)
    temporary.chmod(0o600);temporary.replace(output)
    actual=PdfReader(output)
    assert len(actual.pages)==14
    for n,page in enumerate(source.pages):
        assert actual.pages[n+4].extract_text()==page.extract_text(),'Original page text changed'
        assert actual.pages[n+4].get_contents().get_data()==page.get_contents().get_data(),'Original page graphics changed'
    receipt={'path':str(output),'sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'bytes':output.stat().st_size,'pages':14,'clarification_pages':4,'original_pages':10,'original_sha256':ORIGINAL_SHA,'original_text_and_graphics_unchanged':True,'screenshots':4,'version':VERSION,'synthetic_only':True,'app_writes':False}
    private_json(state/'proposal-guides/party-clarification-pdf.private.json',receipt)
    return receipt


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--original',type=Path,required=True);parser.add_argument('--output',type=Path,default=Path.home()/'Downloads'/OUTPUT_NAME);args=parser.parse_args()
    print(json.dumps(build(args.original,args.output)))
