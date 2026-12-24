"""Private-document acceptance: real identities, exact paired evidence and preservation."""
import hashlib
import json
from pathlib import Path
import sys
import unittest
from PIL import Image
from pypdf import PdfReader
ROOT=Path(__file__).resolve().parents[1];sys.path[:0]=[str(ROOT),str(ROOT/'feature-guides')]
from common import STATE,private_json
from real_pdf import OUTPUT,APP_URLS
from standalone_pdf import load_pdf_credentials
from glossary_pdf import load_inventory


class RealPdfChecks(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.state=STATE/'full-gdb-20261218';cls.output=Path.home()/'Downloads'/OUTPUT;cls.pdf=PdfReader(cls.output)
  cls.manifest=json.loads((cls.state/'real-captures.private.json').read_text())
 def test_all_topics_have_the_exact_accepted_image_for_each_app(self):
  _,topics=load_inventory();mapping=json.loads((ROOT/'feature-guides/real_topics.json').read_text())['topics'];mapping={t['id']:t for t in mapping}
  self.assertEqual(len(self.pdf.pages),56)
  self.assertEqual([len(p.images) for p in self.pdf.pages],[0]*4+[2]*52)
  for topic,page in zip(topics,self.pdf.pages[12:]):
   text=page.extract_text();self.assertIn(topic['id'],text);self.assertIn('ERPNext:',text);self.assertIn('Odoo Community:',text)
   actual=[x.image.convert('RGB').tobytes() for x in page.images]
   for app in APP_URLS:
    r=self.manifest['apps'][app][mapping[topic['id']]['screens'][app]];self.assertTrue(r['passed']);self.assertEqual(r['database'],'accounting_full_gdb_20261218')
    path=self.state/'screens'/r['image'];self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),r['sha256'])
    self.assertIn(Image.open(path).convert('RGB').tobytes(),actual)
 def test_real_customer_reference_correction_and_no_relabelled_qa(self):
  text=' '.join(p.extract_text() for p in self.pdf.pages)
  for word in ['PT EBM','PT AIZE','BUDI','Avanza','PI 27900','PI 31210','CTRIP - AINNO','441.496','19.675','4.412','Rp360.000','Rp250.000','belum diposting']:self.assertIn(word,text)
  for bad in ['foxbyte','QA Accounting','Synthetic QA','B\nUDI']:
   self.assertNotIn(bad,text if bad!='foxbyte' else text.lower())
  self.assertEqual(self.pdf.metadata.author,'Easy Rent Bali')
 def test_private_access_values_are_only_on_access_page_and_urls_click(self):
  texts=[p.extract_text() for p in self.pdf.pages];creds=load_pdf_credentials()
  for login in creds.values():
   self.assertIn(login['username'],texts[3]);self.assertIn(login['password'],texts[3])
   self.assertNotIn(login['password'],' '.join(texts[:3]+texts[4:]))
  links={str(a.get_object().get('/A',{}).get('/URI','')) for a in self.pdf.pages[3].get('/Annots',[])}
  self.assertTrue(set(APP_URLS.values())<=links);self.assertEqual(self.output.stat().st_mode&0o777,0o600)
 def test_screenshots_are_large_inside_page_and_do_not_overlap(self):
  for page in self.pdf.pages[4:]:
   draws=[]
   def collect(op,args,cm,tm):
    if op==b'Do':draws.append((abs(cm[0]),abs(cm[3]),cm[4],cm[5]))
   page.extract_text(visitor_operand_before=collect);self.assertEqual(len(draws),2)
   for w,h,x,y in draws:
    self.assertGreaterEqual(w,468);self.assertAlmostEqual(w/h,2);self.assertGreaterEqual(x,40);self.assertGreaterEqual(y,36);self.assertLessEqual(x+w,float(page.mediabox.width)-40)
   a,b=draws;self.assertGreaterEqual(a[3],b[3]+b[1]+5)
 def test_all_previous_pdf_files_are_unchanged(self):
  expected={'Easy Rent - Multi Company PT AIZE PT EBM - ERPNext dan Odoo.pdf':'73d2213f929190d6fa565a2d2f8323fbf2e4c29649cad0fe99a87fdd91efdcae','Easy Rent - Glosarium Akuntansi dan Panduan ERPNext Odoo - v1.3.0.pdf':'b7fe2fa76d3eb832cc835c6145f2c5259777613ec4555be69e29385bc4dc5a6a','Easy Rent - Glosarium Bergambar per Topik ERPNext Odoo - v1.4.0.pdf':'c5bdcb8a529b42bfc053421f00e1a47c944084f8ba187836852548e4d456afb3'}
  for name,sha in expected.items():self.assertEqual(hashlib.sha256((Path.home()/'Downloads'/name).read_bytes()).hexdigest(),sha)


if __name__=='__main__':unittest.main()
