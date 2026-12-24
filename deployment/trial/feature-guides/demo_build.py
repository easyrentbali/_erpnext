"""Portable Indonesian walkthroughs with real native screenshots and ledger facts."""
import argparse
from decimal import Decimal
from html import escape
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(Path(__file__).parent)]
from common import STATE,private_write,private_json
from build import CSS,SCRIPT,NAMES,image_data,preview,caption

VERSION='1.2.0'
TITLES=['Pilih perusahaan B sebagai penerbit faktur','Isi satu faktur sewa kendaraan','Catat faktur B: draf A dibuat otomatis','Periksa draf tagihan di perusahaan A','Finance A menyetujui dan mencatat tagihan','Periksa jurnal perusahaan B','Periksa jurnal perusahaan A']


def party_explanation(app):
    mapping=('ERPNext: Customer internal mewakili Company A; Supplier internal mewakili Company B. Aturan memeriksa tautan represents_company dan perusahaan transaksi.'
             if app=='erpnext' else 'Odoo: kontak partner perusahaan A terhubung ke Company A; kontak partner perusahaan B terhubung ke Company B. Company pada dokumen menentukan pemilik pembukuan.')
    return '''<section id="parties"><h2>Siapa A, B, dan pelanggan sebenarnya?</h2><p><strong>A dan B adalah dua badan usaha internal, bukan nama wisatawan atau penyewa akhir.</strong> Dalam contoh ini A menggunakan kendaraan milik B. Jika A menyewakannya kepada pelanggan luar, penjualan kepada pelanggan luar merupakan transaksi lain.</p><table class="ledger"><thead><tr><th>Identitas</th><th>Peran dan letak pencatatan</th></tr></thead><tbody><tr><td>Company B — pemilik kendaraan</td><td>Perusahaan penerbit faktur antarperusahaan. Dokumen dan jurnal penjualannya milik B.</td></tr><tr><td>Customer internal A di buku B</td><td>Kontak yang mewakili badan usaha A, sebagai pembeli jasa dari B. Nama QA IC Vehicle User A / QA Accounting A pada gambar berarti perusahaan A, bukan pelanggan luar.</td></tr><tr><td>Company A — pengguna kendaraan</td><td>Perusahaan penerima tagihan B. Beban dan utang kepada B dicatat di buku A.</td></tr><tr><td>Supplier / Vendor internal B di buku A</td><td>Kontak yang mewakili badan usaha B, sebagai pemasok jasa kepada A.</td></tr><tr><td>Pelanggan luar — contoh Budi</td><td>Orang atau badan usaha yang benar-benar menyewa dari A. Faktur A kepada Budi terpisah dari faktur B kepada A. Budi tidak dipetakan sebagai Company A.</td></tr></tbody></table><p>'''+mapping+'''</p><p><strong>Nama kontak saja tidak cukup untuk memicu otomatisasi.</strong> Company penerbit dan pemetaan kontak internal yang disetujui harus cocok. Tidak wajib menggandakan setiap pelanggan luar menjadi “pelanggan A” dan “pelanggan B”. Kontak dapat dibagikan atau dibatasi menurut kebijakan akses; dokumen, akun, pajak, piutang dan utangnya tetap mengikuti perusahaan transaksi.</p><p><strong>Contoh dua alur:</strong> B → A: Rp1.250.000 untuk penggunaan kendaraan, menghasilkan faktur B dan tagihan A. A → Budi: faktur pelanggan tersendiri dengan referensi ERP 31210. Nominal faktur 31210 belum diberikan; tidak disamakan dengan nilai antarperusahaan. Penjualan ke Budi belum dibuat atau diuji dalam demo ini.</p><p>Yang otomatis pada demo ini adalah pasangan <strong>faktur B → draf tagihan A</strong>. Pemesanan, faktur A kepada pelanggan luar, pembayaran dan pemindahan kepemilikan kendaraan tidak dibuat oleh tindakan tersebut. Masing-masing perlu alur dan pengujian sendiri.</p></section>'''


def rental_example():
    return '''<section id="budi-31210"><h2>Contoh nama nyata: Budi, faktur ERP 31210</h2><p><strong>Asumsi peran untuk contoh:</strong> PT AIZE = A, perusahaan yang menyewakan kepada Budi; PT EBM = B, pemilik kendaraan. Kepemilikan/peran ini belum dikonfirmasi pengguna. Nama badan usaha berikut belum diterapkan pada master QA.</p><table class="ledger"><thead><tr><th>Dokumen / pihak</th><th>Company dan referensi</th></tr></thead><tbody><tr><td>Faktur pelanggan luar</td><td>Penerbit: PT AIZE. Customer: Budi. Nomor faktur pada ERP operasional: <strong>31210</strong>. Piutang Budi dan pendapatan sewa milik AIZE.</td></tr><tr><td>Faktur antarperusahaan</td><td>Penerbit: PT EBM. Customer internal: PT AIZE. Nomor dokumen EBM tersendiri; bukan 31210. EBM mencatat piutang AIZE dan pendapatan penggunaan kendaraan.</td></tr><tr><td>Tagihan antarperusahaan</td><td>Company penerima: PT AIZE. Vendor internal: PT EBM. Nomor tagihan AIZE tersendiri, merujuk faktur EBM. AIZE mencatat beban penggunaan kendaraan dan utang EBM setelah persetujuan Finance.</td></tr></tbody></table><p><strong>31210 bukan nomor bersama untuk ketiga dokumen.</strong> Jika perlu keterlacakan, referensi sewa <strong>ERP 31210 / Budi</strong> dapat dicantumkan pada keterangan/referensi dokumen internal, sementara nomor faktur dan tagihannya tetap masing-masing. Penerusan referensi ini adalah rancangan dokumentasi; belum diimplementasikan atau diuji.</p><p><strong>Invoice 31210 tidak otomatis memicu pasangan EBM → AIZE.</strong> Otomatisasi yang sudah diuji dimulai saat faktur internal B kepada A diposting. Integrasi ERP operasional ke ERPNext/Odoo, impor faktur 31210, pencatatan kepada Budi dan pembayaran belum dilakukan. Nominal, tanggal, pajak dan status pembayaran faktur 31210 belum diberikan.</p><h3>Urutan pengaturan dan input</h3><table class="ledger"><thead><tr><th>Langkah</th><th>Company / tindakan</th><th>Hasil</th></tr></thead><tbody><tr><td>1. Setup</td><td>Siapkan Company PT AIZE dan Company PT EBM.</td><td>Dua pembukuan terpisah, sesuai izin pengguna.</td></tr><tr><td>2. Setup pihak internal</td><td>Customer internal PT AIZE mewakili Company AIZE dan boleh bertransaksi dengan EBM. Supplier/Vendor internal PT EBM mewakili Company EBM dan boleh bertransaksi dengan AIZE.</td><td>Kontak internal dipetakan ke badan usaha, bukan sekadar nama.</td></tr><tr><td>3. Faktur internal di EBM</td><td>Company = PT EBM; Customer = PT AIZE. Buat dan posting faktur penggunaan kendaraan.</td><td>Piutang/pendapatan EBM dicatat; draf tagihan AIZE dibuat otomatis bila aturan dan izin cocok.</td></tr><tr><td>4. Tagihan di AIZE</td><td>Company = PT AIZE; Vendor = PT EBM. Buka draf hasil langkah 3, periksa dan setujui.</td><td>Beban/utang AIZE dicatat. Jangan membuat tagihan lawan kedua secara manual.</td></tr><tr><td>5. Customer luar di AIZE</td><td>Buat atau gunakan kembali kontak Customer Budi.</td><td>Budi adalah penyewa akhir, bukan perusahaan internal.</td></tr><tr><td>6. Faktur Budi di AIZE</td><td>Company = PT AIZE; Customer = Budi; referensi faktur ERP operasional = 31210.</td><td>Piutang Budi/pendapatan AIZE dicatat terpisah. Jika 31210 sudah ada, tautkan atau impor sekali; jangan input ulang.</td></tr></tbody></table><p>Langkah 5–6 boleh dilakukan sebelum penagihan internal; kedua alur tidak bergantung pada urutan input ini. Di ERPNext, master Customer/Supplier dipetakan dengan internal/represents_company dan allowed companies. Di Odoo, gunakan partner perusahaan yang terhubung dan konteks Company dokumen. Budi dapat memakai kontak bersama jika izin/kebijakan mengizinkan; tidak perlu menggandakan kontaknya untuk memisahkan buku.</p><p>Gambar di bawah tetap menunjukkan dokumen QA asli yang telah diuji, bukan invoice Budi 31210. PT AIZE/PT EBM adalah padanan penjelasan untuk A/B; tidak ada nama atau nomor pada gambar yang diganti.</p></section>'''


def step_explanations(app):
    return [
        'B adalah pemilik kendaraan dan penjual jasa sewa kepada A. Pilih QA Accounting B sebelum membuat faktur. Pilihan tampilan tidak memindahkan kepemilikan dokumen atau mencampur pembukuan.',
        'Pada buku B, pilih Customer yang mewakili badan usaha A (pelanggan internal, bukan penyewa akhir). Masukkan satu jasa sewa, kuantitas 1 dan harga Rp1.250.000. Tanggal faktur 16 Desember 2026; jatuh tempo 31 Desember 2026. Simpan sebagai draf. Ini satu-satunya input faktur untuk pasangan antarperusahaan ini.',
        'Tekan '+('Kirim / Submit dan konfirmasi Ya' if app=='erpnext' else 'Konfirmasi')+'. B mencatat piutang dan pendapatan. Dalam transaksi yang sama, aplikasi membuat tepat satu tagihan A berstatus draf dan mengisi tautan sumbernya. Tidak perlu mengetik ulang tagihan atau memilih tindakan Buat Tagihan.',
        'Beralih ke A dan buka tagihan lawan otomatis. Periksa pemasok B, referensi faktur sumber, jasa, tanggal dan nilai. Draf ini tersimpan, tetapi belum mempunyai dampak jurnal yang sudah diposting di A.',
        'Finance A memeriksa dokumen lalu menekan '+('Kirim / Submit' if app=='erpnext' else 'Konfirmasi')+'. A sekarang mencatat beban sewa dan utang kepada B. Pengguna yang hanya berhak atas A tetap tidak diberi akses ke jurnal privat B.',
        'Jurnal faktur B: debit piutang kepada A Rp1.250.000 dan kredit pendapatan sewa Rp1.250.000. Kedua baris ini hanya milik perusahaan B.',
        'Jurnal tagihan A setelah persetujuan: debit beban sewa Rp1.250.000 dan kredit utang kepada B Rp1.250.000. Saldo piutang B sama dengan utang A pada tanggal yang sama. Jurnal A dan B tetap terpisah.'
    ]


def render(app,receipt,images):
    if app not in NAMES:
        raise ValueError('Unknown application')
    data=receipt[app];screens=data['screens'];facts=data['facts']
    if data['amount']!=1250000 or not facts['draft_no_posted_gl'] or not facts['balances_match'] or not facts['source_unchanged']:
        raise ValueError('Walkthrough accounting checks are incomplete')
    if set(screens)!=set(['company','invoice-draft','invoice-posted','bill-draft','bill-posted','ledger-b','ledger-a']) or not all(r.get('passed') for r in screens.values()):
        raise ValueError('Every step requires accepted native screenshot evidence')
    for company,key in [('A','ledger_a'),('B','ledger_b')]:
        lines=facts[key]
        if len(lines)!=2 or any(line['company']!='QA Accounting '+company for line in lines):
            raise ValueError('Ledger company/line identity differs')
        values=[(Decimal(str(line['debit'])),Decimal(str(line['credit']))) for line in lines]
        if sorted(values)!=[(Decimal(0),Decimal(1250000)),(Decimal(1250000),Decimal(0))]:
            raise ValueError('Ledger amounts differ from this example')
    invoice=str(data['invoice_name']);bill=str(data['bill_name'])
    rows=[];assets=[];nav=[]
    explanations=step_explanations(app)
    keys=['company','invoice-draft','invoice-posted','bill-draft','bill-posted','ledger-b','ledger-a']
    for i,key in enumerate(keys,1):
        record=screens[key];identity='step-'+str(i)
        assets.append('<template id="asset-'+key+'"><img src="'+image_data(images,record)+'" alt=""></template>')
        nav.append('<a href="#'+identity+'">'+str(i)+'. '+escape(TITLES[i-1])+'</a>')
        rows.append(f'<tbody><tr class="feature verified" data-status="verified" id="{identity}"><td><h2>{i}. {escape(TITLES[i-1])}</h2><p>{escape(explanations[i-1])}</p><p class="meta">{escape(record["breadcrumb"])}<br>Dokumen sumber: {escape(invoice)} · Tagihan A: {escape(bill)}</p></td><td>{preview(key,record,app)}<button type="button" class="expand-button" aria-expanded="false" aria-controls="detail-{identity}">Perbesar di bawah</button></td></tr><tr class="evidence-expanded" id="detail-{identity}" hidden><td colspan="2"><figure>{caption(record,app)}{preview(key,record,app,True)}</figure></td></tr></tbody>')
    ledger=[]
    for company,key in [('B','ledger_b'),('A','ledger_a')]:
        for line in facts[key]:
            ledger.append('<tr><td>'+company+'</td><td>'+escape(line['account'])+'</td><td>'+money(line['debit'])+'</td><td>'+money(line['credit'])+'</td></tr>')
    script=SCRIPT.replace(' matching proposal requirements',' langkah ditampilkan').replace('Collapse screenshot','Tutup gambar').replace('Expand below','Perbesar di bawah').replace('Original size','Ukuran asli').replace('Fit image','Sesuaikan gambar')
    html=f'''<!doctype html><html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{NAMES[app]} — Demo pembukuan terpisah A dan B</title><style>{CSS}
.feature h2{{font-size:20px;margin:0 0 12px}}.feature td{{padding-top:24px;padding-bottom:24px}}.ledger{{table-layout:auto;font-variant-numeric:tabular-nums}}.ledger th:last-child{{width:auto}}.ledger td:nth-last-child(-n+2){{text-align:right}}.controls input{{width:260px}}
</style></head><body><div class="shell"><nav aria-label="Langkah demo"><h2>{NAMES[app]}</h2><a href="#overview">Contoh A dan B</a>{''.join(nav)}<a href="#results">Hasil pembukuan</a><a href="#language">Ganti bahasa</a><a href="#limits">Batas pengujian</a></nav><main><header id="overview"><h1>Multi Company, pembukuan terpisah</h1><p>Perusahaan <strong>A sebagai pengguna kendaraan</strong> dan perusahaan <strong>B sebagai pemilik kendaraan</strong>. Ini langkah nyata di {NAMES[app]}, memakai dua perusahaan QA dan satu jasa sewa senilai <strong>Rp1.250.000 tanpa pajak</strong>.</p><p><strong>Satu input faktur B → tagihan A terbentuk otomatis sebagai draf → Finance A menyetujui.</strong> Setiap perusahaan mempunyai dokumen, akun dan jurnal sendiri.</p><p class="meta">Sumber B: {escape(invoice)} · Tagihan A: {escape(bill)}<br>Gambar merekam tiap tahap pada 16 Desember 2026. Dokumen akhirnya sudah dicatat; membuka tautan aplikasi menampilkan status saat ini. Nama akun QA dipertahankan sesuai master.</p></header><aside class="legend"><p><strong>Gambar asli aplikasi.</strong> Thumbnail ada di samping setiap langkah. Buka gambar di bawah langkah, atau klik gambar untuk memperbesar di halaman yang sama. Tekan Escape untuk kembali.</p><p>Contoh ini menunjukkan transaksi antarperusahaan, bukan perpindahan aset kendaraan atau konsolidasi dengan eliminasi.</p></aside><div class="controls"><label>Cari langkah<input id="feature-search" type="search" placeholder="Contoh: draf atau jurnal"></label><select id="status-filter" aria-label="Status langkah" hidden><option value="">Semua</option></select><button id="clear-filter" type="button">Tampilkan semua</button><output id="visible-count" aria-live="polite"></output></div><div class="table-wrap"><table><thead><tr><th>Langkah dan tindakan</th><th>Gambar aplikasi</th></tr></thead>{''.join(rows)}</table></div><section id="results"><h2>Hasil pembukuan pada tanggal yang sama</h2><table class="ledger"><thead><tr><th>Perusahaan</th><th>Akun</th><th>Debit</th><th>Kredit</th></tr></thead><tbody>{''.join(ledger)}</tbody></table><p>Piutang B kepada A: <strong>Rp1.250.000</strong>. Utang A kepada B: <strong>Rp1.250.000</strong>. Draf A sebelum persetujuan: <strong>0 baris jurnal yang sudah diposting</strong>.</p><p>Memposting faktur tidak mengirim pembayaran bank. Contoh ini tetap belum dibayar.</p></section><section id="language"><h2>Ganti bahasa sendiri</h2><p>{'Avatar kiri bawah → My Settings → Preferences → Change Language → Indonesia atau English → Simpan, lalu muat ulang.' if app=='erpnext' else 'Avatar kanan atas → Preferensi Saya → Bahasa → Indonesian / Bahasa Indonesia atau English (US) → Update Preferensi.'}</p></section><footer id="limits"><h2>Batas pengujian</h2><p>Aturan otomatis aktif hanya untuk QA B → A, jasa bernilai positif tanpa pajak dalam IDR. Perusahaan produksi perlu pemetaan pihak internal, akun, izin dan pajak yang disetujui. Pengembalian, pajak, valuta asing, penghapusan antarperusahaan dan kepemilikan aset kendaraan tidak dibuktikan oleh contoh ini.</p><p>Jika pencatatan tagihan A gagal, pencatatan faktur B dibatalkan dalam transaksi yang sama. Pembuatan ulang memakai identitas faktur yang sama; tidak membuat tagihan kedua. Pembatalan sumber diblokir selama tagihan lawan masih aktif.</p><p class="meta">Demo {VERSION} · Data QA sintetis · Identitas sumber dan nilai cocok dengan pembacaan jurnal asli. Pembukuan sumber Zahir tidak berubah.</p></footer></main></div>{''.join(assets)}<dialog id="image-viewer" aria-labelledby="viewer-title"><div class="viewer-header"><h2 id="viewer-title">Gambar aplikasi</h2><div class="viewer-actions"><button type="button" class="close-image" id="image-zoom" aria-pressed="false">Ukuran asli</button><button type="button" class="close-image" id="image-close" autofocus>Tutup gambar</button></div></div><div class="viewer-scroll"><img id="viewer-image" alt=""></div></dialog><script>{script}</script></body></html>'''
    html=html.replace('<a href="#overview">Contoh A dan B</a>','<a href="#overview">Contoh A dan B</a><a href="#parties">Arti Company, Customer dan Vendor</a><a href="#budi-31210">Budi · ERP 31210</a>')
    html=html.replace('<aside class="legend">',party_explanation(app)+rental_example()+'<aside class="legend">')
    return (html.replace('Click image to enlarge','Klik gambar untuk memperbesar')
        .replace('Enlarge screenshot:','Perbesar gambar:').replace(' — actual deployed '+NAMES[app]+' interface',' — tampilan asli '+NAMES[app])
        .replace('<strong>Where:</strong>','<strong>Lokasi:</strong>').replace('Captured ','Direkam ')
        .replace('Open live '+NAMES[app]+' screen (new tab)','Buka dokumen di '+NAMES[app]+' (tab aplikasi, status saat ini)'))


def money(value):
    number=Decimal(str(value))
    return format(number,',.2f').replace(',','_').replace('.',',').replace('_','.')


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=Path.home()/'Downloads');args=parser.parse_args()
    receipt=json.loads((STATE/'proposal-guides/intercompany-demo.private.json').read_text())
    outputs={}
    for app in NAMES:
        filename=('ERPNext' if app=='erpnext' else 'Odoo')+' - Demo Multi Company Pembukuan Terpisah.html'
        path=args.output/filename;private_write(path,render(app,receipt,STATE/'proposal-guides/screens'))
        outputs[app]={'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size,'steps':7,'source_invoice':receipt[app]['invoice_name'],'target_bill':receipt[app]['bill_name']}
    private_json(STATE/'proposal-guides/intercompany-demo-deliverables.private.json',outputs);print(json.dumps(outputs))


if __name__=='__main__':main()
