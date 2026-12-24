import csv
from pathlib import Path
import unittest
import ast

ROOT=Path(__file__).resolve().parents[1]


class IndonesianLabels(unittest.TestCase):
    def test_payment_label_and_custom_finance_terms_preserve_meaning_and_format_tokens(self):
        path=ROOT/'erpnext-app/easyrent_multicompany/translations/id.csv'
        with path.open() as source_file:
            rows=list(csv.reader(source_file))
        self.assertEqual(len({r[0] for r in rows}),len(rows))
        terms=dict(rows)
        self.assertEqual(terms['Payments'],'Pembayaran')
        self.assertEqual(terms['Payment Entry'],'Entri Pembayaran')
        for source,target in rows:
            self.assertNotRegex(target,r'^\d+[.)]\s')
            for token in ['{0}','{1}']:
                self.assertEqual(source.count(token),target.count(token))
            self.assertNotIn('<script',target)

    def test_locale_files_are_packaged_and_odoo_has_translated_counterpart_fields(self):
        pyproject=(ROOT/'erpnext-app/pyproject.toml').read_text()
        self.assertIn('translations/*.csv',pyproject)
        po=(ROOT/'odoo-addons/erb_intercompany/i18n/id.po').read_text()
        self.assertIn('field_account_move__erb_intercompany_source_id',po)
        self.assertIn('msgstr "Faktur sumber otomatis"',po)
        manifest=ast.literal_eval((ROOT/'odoo-addons/erb_intercompany/__manifest__.py').read_text())
        self.assertTrue(manifest['installable'])
        self.assertEqual(manifest['depends'],['account'])


if __name__=='__main__':unittest.main()
