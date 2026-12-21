"""Portable demonstrations refuse incomplete or mismatched accounting evidence."""
import base64
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE=Path(__file__).resolve().parents[1]/'feature-guides'
spec=importlib.util.spec_from_file_location('demo_builder',SOURCE/'demo_build.py')
demo=importlib.util.module_from_spec(spec);spec.loader.exec_module(demo)

class DemoTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        content=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=')
        (self.root/'unit.png').write_bytes(content)
        self.receipt={}
        for app in demo.NAMES:
            record={'passed':True,'image':'unit.png','sha256':hashlib.sha256(content).hexdigest(),
                    'url':f'https://{app}-trial.easyrentbali.com/','title':'Gambar <contoh>',
                    'breadcrumb':'Akuntansi → QA','captured_at':'2026-12-16','data':'QA sintetis'}
            self.receipt[app]={'amount':1250000,'invoice_name':'QA-INV-1','bill_name':'QA-BILL-1',
                'screens':{key:dict(record) for key in ['company','invoice-draft','invoice-posted','bill-draft','bill-posted','ledger-b','ledger-a']},
                'facts':{'draft_no_posted_gl':True,'balances_match':True,'source_unchanged':True}}
            for company,key in [('A','ledger_a'),('B','ledger_b')]:
                self.receipt[app]['facts'][key]=[
                    {'company':'QA Accounting '+company,'account':'Debit <akun>','debit':1250000,'credit':0},
                    {'company':'QA Accounting '+company,'account':'Credit','debit':0,'credit':1250000}]

    def test_each_app_has_seven_steps_same_documents_inline_images_and_honest_limits(self):
        for app in demo.NAMES:
            html=demo.render(app,self.receipt,self.root)
            self.assertEqual(html.count('<tr class="feature '),7)
            self.assertEqual(html.count('<template id="asset-'),7)
            self.assertEqual(html.count('Dokumen sumber: QA-INV-1 · Tagihan A: QA-BILL-1'),7)
            self.assertIn('lang="id"',html)
            self.assertIn('id="parties"',html)
            for term in ['id="budi-31210"','PT AIZE','PT EBM','31210','Urutan pengaturan dan input','Company = PT EBM; Customer = PT AIZE','Company = PT AIZE; Customer = Budi','tautkan atau impor sekali','belum dikonfirmasi pengguna']:
                self.assertIn(term,html)
            self.assertIn('Customer internal A di buku B',html)
            self.assertIn('Supplier / Vendor internal B di buku A',html)
            self.assertIn('Tidak wajib menggandakan setiap pelanggan luar',html)
            self.assertIn('Budi tidak dipetakan sebagai Company A',html)
            self.assertIn('belum dibuat atau diuji',html)
            self.assertIn('id="image-viewer"',html)
            self.assertNotIn('<script src=',html)
            self.assertNotIn('<img src="https:',html)
            self.assertIn('Batas pengujian',html)
            self.assertIn('tanpa pajak',html)
            self.assertIn('bukan perpindahan aset',html)
            self.assertIn('Debit &lt;akun&gt;',html)
            self.assertIn('Perbesar gambar:',html)
            self.assertIn('0 baris jurnal',html)

    def test_rejects_missing_failed_or_changed_images(self):
        data=self.receipt['erpnext']
        data['screens']['company']['passed']=False
        with self.assertRaisesRegex(ValueError,'Every step'):demo.render('erpnext',self.receipt,self.root)
        data['screens']['company']['passed']=True
        data['screens']['company']['sha256']='bad'
        with self.assertRaisesRegex(ValueError,'changed after acceptance'):demo.render('erpnext',self.receipt,self.root)
        del data['screens']['company']
        with self.assertRaisesRegex(ValueError,'Every step'):demo.render('erpnext',self.receipt,self.root)

    def test_rejects_unverified_or_mixed_company_or_mismatched_accounting(self):
        mutations=[lambda d:d.update(amount=1),lambda d:d['facts'].update(source_unchanged=False),
            lambda d:d['facts'].update(draft_no_posted_gl=False),lambda d:d['facts'].update(balances_match=False),
            lambda d:d['facts']['ledger_a'][0].update(company='QA Accounting B'),
            lambda d:d['facts']['ledger_b'][0].update(debit=1250001),
            lambda d:d['facts']['ledger_a'].pop()]
        for mutate in mutations:
            receipt=copy.deepcopy(self.receipt);mutate(receipt['erpnext'])
            with self.assertRaises(ValueError):demo.render('erpnext',receipt,self.root)
        with self.assertRaises(ValueError):demo.render('unknown',self.receipt,self.root)

    def test_escapes_document_and_caption_metadata(self):
        self.receipt['odoo']['invoice_name']='<script>unsafe</script>'
        html=demo.render('odoo',self.receipt,self.root)
        self.assertNotIn('<script>unsafe</script>',html)
        self.assertIn('&lt;script&gt;unsafe&lt;/script&gt;',html)
        self.assertIn('Gambar &lt;contoh&gt;',html)

    def test_cli_creates_private_outputs_with_hash_receipt_and_indonesian_money(self):
        state=self.root/'state';screens=state/'proposal-guides/screens';screens.mkdir(parents=True)
        (screens/'unit.png').write_bytes((self.root/'unit.png').read_bytes())
        (screens.parent/'intercompany-demo.private.json').write_text(json.dumps(self.receipt))
        with patch.object(demo,'STATE',state),patch.object(demo.sys,'argv',['demo_build.py','--output',str(self.root/'out')]),patch('builtins.print'):
            demo.main()
        result=json.loads((screens.parent/'intercompany-demo-deliverables.private.json').read_text())
        self.assertEqual(set(result),set(demo.NAMES))
        for output in result.values():
            path=Path(output['path']);self.assertEqual(path.stat().st_mode&0o777,0o600)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),output['sha256'])
        self.assertEqual(demo.money('1250000.25'),'1.250.000,25')

if __name__=='__main__':unittest.main()
