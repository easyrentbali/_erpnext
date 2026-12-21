"""Run in the private pdf-tools environment with accepted local QA evidence."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'feature-guides'))
from standalone_pdf import build as generate_pdf,STEPS,APP_URLS,comparison_scores,load_pdf_credentials,TOTAL_PAGES
from glossary_pdf import CONTENT,TOPICS,load_inventory
from common import STATE
from pypdf import PdfReader
from demo_build import TITLES


TEST_LOGINS={'erpnext':{'username':'erp-finance@example.test','password':'demo&<erp-password>'},'odoo':{'username':'odoo-finance@example.test','password':'demo&<odoo-password>'}}


def build(output,state):
    return generate_pdf(output,state,credentials=TEST_LOGINS)


class StandalonePdfTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name);self.state=self.base/'state'
        destination=self.state/'proposal-guides/screens';destination.mkdir(parents=True)
        self.data=json.loads((STATE/'proposal-guides/intercompany-demo.private.json').read_text())
        for app in ['erpnext','odoo']:
            for shot in self.data[app]['screens'].values():
                shutil.copyfile(STATE/'proposal-guides/screens'/shot['image'],destination/shot['image'])
        self.manifest=self.state/'proposal-guides/intercompany-demo.private.json'
        self.glossary=json.loads((STATE/'proposal-guides/context-captures.private.json').read_text())
        for records in self.glossary['apps'].values():
            for shot in records.values():
                shutil.copyfile(STATE/'proposal-guides/screens'/shot['image'],destination/shot['image'])
        self.glossary_manifest=self.state/'proposal-guides/context-captures.private.json'
        self.glossary_manifest.write_text(json.dumps(self.glossary))
        self.save()

    def save(self):
        self.manifest.write_text(json.dumps(self.data))

    def test_illustrated_glossary_preserves_html_steps_privacy_and_readable_images(self):
        output=self.base/'guide.pdf';receipt=build(output,self.state);pdf=PdfReader(output)
        self.assertEqual(receipt['pages'],TOTAL_PAGES)
        self.assertEqual(TOTAL_PAGES,56)
        self.assertEqual([len(page.images) for page in pdf.pages],[0,0,0,0,2,2,2,1,2,2,2,1]+[2]*44)
        text=' '.join(' '.join(page.extract_text().split()) for page in pdf.pages)
        self.assertNotIn('foxbyte',text.lower()+str(pdf.metadata).lower())
        self.assertNotIn('Proposal',pdf.metadata.title)
        self.assertEqual(pdf.metadata.author,'Easy Rent Bali')
        access=' '.join(pdf.pages[3].extract_text().split())
        for app,login in TEST_LOGINS.items():
            self.assertIn(login['username'],access)
            self.assertIn(login['password'],access)
            self.assertNotIn(login['password'],json.dumps(receipt))
        self.assertIn('8.0 / 10',access)
        self.assertIn('8.1 / 10',access)
        links={str(a.get_object().get('/A',{}).get('/URI','')) for a in pdf.pages[3].get('/Annots',[])}
        self.assertTrue(set(APP_URLS.values())<=links)

        sizes=[]
        expected=[2,2,2,1,2,2,2,1]+[2]*44
        screen_pages=list(pdf.pages[4:])
        for index,page in enumerate(screen_pages):
            draws=[]
            def image_draw(op,args,cm,tm):
                if op==b'Do':draws.append((abs(cm[0]),abs(cm[3]),cm[4],cm[5]))
            page.extract_text(visitor_operand_before=image_draw)
            self.assertEqual(len(draws),expected[index])
            for width,height,x,y in draws:
                self.assertGreaterEqual(width,460)
                self.assertGreater(width/212,2.1)
                self.assertGreaterEqual(x,40)
                self.assertGreaterEqual(y,35)
                self.assertLessEqual(x+width,float(page.mediabox.width)-40)
                self.assertLessEqual(y+height,float(page.mediabox.height)-30)
            if len(draws)==2:
                self.assertGreater(draws[0][3],draws[1][3]+draws[1][1])
            sizes.extend(draws)
        self.assertEqual(len(sizes),102)

        self.assertEqual(output.stat().st_mode&0o777,0o600)
        self.assertEqual(hashlib.sha256(output.read_bytes()).hexdigest(),receipt['sha256'])
        for app,pages in [('erpnext',[4,5,6,7]),('odoo',[8,9,10,11])]:
            actual=' '.join(' '.join(pdf.pages[i].extract_text().split()) for i in pages)
            for title in TITLES:self.assertIn(title,actual)
            self.assertIn(self.data[app]['invoice_name'],actual)
            self.assertIn(self.data[app]['bill_name'],actual)
        first=' '.join(' '.join(pdf.pages[i].extract_text().split()) for i in range(3))
        for word in ['PT AIZE','PT EBM','Budi','31210','Asumsi','belum dikonfirmasi','jangan input ulang','belum diimplementasikan']:
            self.assertIn(word,first)
        self.assertEqual(len(STEPS),6)
        self.assertFalse(receipt['original_proposal_included'])
        glossary_text=' '.join(' '.join(page.extract_text().split()) for page in pdf.pages[12:])
        glossary=json.loads(CONTENT.read_text())
        for section in ['groups','abbreviations','terms','sentences']:
            for row in glossary[section]:
                for cell in row:
                    self.assertIn(' '.join(cell.split()),glossary_text)
        self.assertIn('Revenue != cash received',glossary_text)
        self.assertIn('Expense != cash paid',glossary_text)
        self.assertIn('Profit != bank balance',glossary_text)
        self.assertEqual(receipt['glossary']['terms'],23)
        topics=json.loads(TOPICS.read_text())['topics']
        self.assertEqual(len(topics),44)
        self.assertTrue(receipt['glossary']['all_glossary_pages_have_both_apps'])
        for topic,page in zip(topics,pdf.pages[12:]):
            actual=' '.join(page.extract_text().split())
            self.assertIn('ERPNext:',actual)
            self.assertIn('Odoo Community:',actual)
            for app in ['erpnext','odoo']:
                self.assertIn(topic[app],actual)
                record=self.glossary['apps'][app][topic['screens'][app]]
                # Verify each page embeds the exact accepted image assigned
                # to this topic and app, not two arbitrary screenshots.
                from PIL import Image as PILImage
                original=PILImage.open(self.state/'proposal-guides/screens'/record['image']).convert('RGB')
                native=[image.image.convert('RGB').tobytes() for image in page.images]
                self.assertIn(original.tobytes(),native)
            self.assertIn(topic['limit'],actual)
            section,index=topic['source']
            for cell in glossary[section][index]:self.assertIn(cell,actual)
        for login in TEST_LOGINS.values():
            for page in list(pdf.pages[:3])+list(pdf.pages[4:]):
                self.assertNotIn(login['password'],page.extract_text())
        # Invariant metadata/assets make identical accepted sources reproducible.
        before=output.read_bytes();build(output,self.state);self.assertEqual(output.read_bytes(),before)

    def test_failed_evidence_cannot_replace_an_existing_document(self):
        output=self.base/'guide.pdf';output.write_bytes(b'preserve')
        self.data['erpnext']['screens']['bill-draft']['passed']=False;self.save()
        with self.assertRaisesRegex(ValueError,'Every step'):build(output,self.state)
        self.assertEqual(output.read_bytes(),b'preserve')
        self.assertEqual(list(self.base.glob('.easyrent-guide-*')),[])

    def test_changed_screenshot_and_wrong_ledger_are_rejected(self):
        original=copy.deepcopy(self.data)
        self.data['odoo']['screens']['company']['sha256']='changed';self.save()
        with self.assertRaisesRegex(ValueError,'changed after acceptance'):build(self.base/'guide.pdf',self.state)
        self.data=original;self.data['erpnext']['facts']['ledger_a'][0]['company']='QA Accounting B';self.save()
        with self.assertRaisesRegex(ValueError,'company/line'):build(self.base/'guide.pdf',self.state)

    def test_comparison_weights_and_private_configuration_validation(self):
        comparison=json.loads((ROOT/'feature-guides/comparison.json').read_text())
        self.assertEqual(comparison_scores(comparison),{'erpnext':'8.0','odoo':'8.1'})
        wrong=copy.deepcopy(comparison);wrong['categories'][0]['weight']=24
        with self.assertRaisesRegex(ValueError,'weights'):comparison_scores(wrong)
        wrong=copy.deepcopy(comparison);wrong['categories'][0]['erpnext']=11
        with self.assertRaisesRegex(ValueError,'out of range'):comparison_scores(wrong)
        settings=self.base/'env';settings.write_text("ERP_FINANCE_LOGIN='fixture@example.test'\n")
        with self.assertRaisesRegex(ValueError,'unavailable'):load_pdf_credentials(settings)
        with self.assertRaisesRegex(ValueError,'Both trial'):generate_pdf(self.base/'guide.pdf',self.state,credentials={})

    def test_glossary_missing_or_changed_evidence_preserves_previous_pdf(self):
        output=self.base/'guide.pdf';output.write_bytes(b'preserve')
        original=copy.deepcopy(self.glossary)
        del self.glossary['apps']['odoo']['cf']
        self.glossary_manifest.write_text(json.dumps(self.glossary))
        with self.assertRaisesRegex(ValueError,'inventory incomplete'):build(output,self.state)
        self.assertEqual(output.read_bytes(),b'preserve')
        self.glossary=original
        self.glossary['apps']['erpnext']['coa']['sha256']='changed'
        self.glossary_manifest.write_text(json.dumps(self.glossary))
        with self.assertRaisesRegex(ValueError,'changed after acceptance'):build(output,self.state)
        self.assertEqual(output.read_bytes(),b'preserve')
        self.assertEqual(list(self.base.glob('.easyrent-guide-*')),[])

    def test_symlink_destination_does_not_overwrite_target(self):
        target=self.base/'target';target.write_bytes(b'preserve');output=self.base/'link.pdf';output.symlink_to(target)
        with self.assertRaisesRegex(ValueError,'symlink'):build(output,self.state)
        self.assertEqual(target.read_bytes(),b'preserve')


if __name__=='__main__':unittest.main()
