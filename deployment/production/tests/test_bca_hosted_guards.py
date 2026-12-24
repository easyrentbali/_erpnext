"""Reject live bank targets and mutating readback methods before browser startup."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch
import bca_hosted


class BrowserBankIsolation(unittest.TestCase):
    def test_pdf_expected_description_matches_its_retained_generator(self):
        expected = {'statement_date': '2026-12-01', 'direction': 'CR', 'amount': 1000000,
                    'balance': 11000000, 'description': 'BUDI Avanza — RECONSTRUCTED SAMPLE'}
        pdf = {**expected, 'description': expected['description'].replace('—', '-')}
        for label in ['pdf-text', 'pdf-scan']:
            bca_hosted.assert_fixture_row(pdf, expected, label)
            for change in [{'amount': 100000}, {'direction': 'DB'}, {'balance': 1},
                           {'statement_date': '2026-12-02'}, {'description': 'BUDI Avan2a - RECONSTRUCTED SAMPLE'}]:
                with self.subTest(label=label, change=change), self.assertRaises(AssertionError):
                    bca_hosted.assert_fixture_row({**pdf, **change}, expected, label)
        with self.assertRaises(AssertionError): bca_hosted.assert_fixture_row(pdf, expected, 'xlsx')

    def test_unpublished_live_or_wrong_site_cannot_start_browser(self):
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / 'checkpoint.json'
            accepted = {'stage': 'published', 'database': bca_hosted.DATABASE, 'site': bca_hosted.SITE}
            for change in [{'stage': 'seeded'}, {'database': 'accounting_full_gdb_20261218'}, {'site': 'full-gdb-20261218'}]:
                checkpoint.write_text(json.dumps({**accepted, **change}))
                with self.subTest(change=change), patch.object(bca_hosted, 'CHECKPOINT', checkpoint), patch.object(bca_hosted, 'call') as browser:
                    with self.assertRaises(ValueError):
                        bca_hosted.run()
                    browser.assert_not_called()

    def test_readback_cannot_import_post_or_create(self):
        for method in ['frappe.client.insert', 'frappe.client.submit', 'easyrent_multicompany.bca_statement.queue_import']:
            with self.subTest(method=method), patch.object(bca_hosted, 'evaluate') as browser:
                with self.assertRaises(ValueError):
                    bca_hosted.native(method, {})
                browser.assert_not_called()
