"""Meaningful full-scope extraction and period guards, without native writes."""
from datetime import date
from decimal import Decimal
import io
import sys
from pathlib import Path
import unittest
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parents[1]/'importers')]
from full_extract import encode,quote
from financial_pilot_export import normalize
from full_site_access import render
from full_odoo_access import render as odoo_config


class FullSourceTests(unittest.TestCase):
    def test_blob_and_decimal_fields_are_retained_losslessly(self):
        self.assertEqual(encode(io.BytesIO(b'\x00\xffreal-notes')),['bytes','00ff7265616c2d6e6f746573'])
        self.assertEqual(encode(Decimal('10.0100')),['decimal','10.0100'])
        self.assertEqual(encode(date(2027,2,1)),['date','2027-02-01'])
        self.assertEqual(quote('A"B'),'"A""B"')
    def test_all_period_scope_accepts_none_but_still_checks_source_identity(self):
        output=normalize([], 'a'*64,None)
        self.assertEqual(output['journals'],[])
        with self.assertRaisesRegex(ValueError,'exact source'):normalize([], 'unverified',None)
        with self.assertRaisesRegex(ValueError,'calendar month'):normalize([], 'a'*64,'2026-99')
    def test_odoo_selection_preserves_unrelated_config_and_rejects_unknown_targets(self):
        original='db_name=accounting_trial\ndbfilter=^accounting_trial$\nlist_db=False\nworkers=2\n'
        updated=odoo_config(original)
        self.assertIn('db_name=accounting_trial,accounting_full_gdb_20261218',updated)
        self.assertIn('list_db=False\nworkers=2',updated)
        self.assertEqual(odoo_config(updated),updated)
        with self.assertRaisesRegex(ValueError,'Unreviewed'):odoo_config(original.replace('db_name=accounting_trial','db_name=other_customer'))
        with self.assertRaisesRegex(ValueError,'differs'):odoo_config('workers=2')

    def test_site_selector_has_fixed_allowlist_and_preserves_default(self):
        original='server {\n\tlocation /assets {\n}\nproxy_set_header X-Frappe-Site-Name erpnext-trial.easyrentbali.com;\nproxy_set_header X-Frappe-Site-Name erpnext-trial.easyrentbali.com;\ntry_files /erpnext-trial.easyrentbali.com/public/$uri @webserver;\n}'
        target=render(original)
        self.assertIn('default erpnext-trial.easyrentbali.com;',target)
        self.assertIn('"full-gdb-20261218" full-gdb-20261218;',target)
        self.assertEqual(target.count('proxy_set_header X-Frappe-Site-Name $accounting_frappe_site;'),2)
        self.assertIn('Secure; SameSite=Lax',target)
        self.assertIn('location = /original-trial',target)
        self.assertEqual(render(target),target)
        with self.assertRaisesRegex(ValueError,'Unexpected reviewed'):render('unreviewed configuration')


if __name__=='__main__':unittest.main()
