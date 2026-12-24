"""Synthetic contracts for genuine source invoice reconstruction."""
import copy
from decimal import Decimal
import unittest

from july_sales_prepare import build


def fixture():
    journal = {"operation_id": "source:1", "source_header_id": "1", "date": "2026-07-01T00:00:00",
               "source_group_label": "SJ", "exactly_balanced": True,
               "source_documents": [{"relation": "SALES", "source_id": "10", "party_id": "20"}],
               "lines": [{"account_code": "13010", "currency_id": "IDR", "financial": {
                   "DEBIT": "300", "KREDIT": "0", "DEBIT_A": "300", "KREDIT_A": "0", "NILAIKURS": "1"}},
                   {"account_code": "41001", "currency_id": "IDR", "financial": {
                       "DEBIT": "0", "KREDIT": "300", "DEBIT_A": "0", "KREDIT_A": "300", "NILAIKURS": "1"}}]}
    tables = {"SALES": {"10": {"NOINDEX": "10", "NOJURNAL": "1", "IDPEMESAN": "20",
                               "KURS": "IDR", "NILAIKURS": "1", "POSTED": "T", "TUNAI": "F",
                               "KODEPIUTANG": "13010", "DUEDAYS": "0"}},
              "G_JURNAL": {"1": {"NOJURNAL": "SYNTHETIC-1"}},
              "ITEMSALE": {"100": {"NOINDEX": "100", "INDEXJURNAL": "10", "KODE": "41001",
                                   "KODEBARANG": "30", "HARGA": "150", "JUMLAH": "2",
                                   "KURS": "IDR", "IDUNIT": "1", "DESKRIPSI": "Synthetic service"}}}
    masters = {"parties": [{"source_id": "20", "role": "customer"}],
               "items": [{"source_id": "30", "code": "TEST", "name": "Synthetic service", "uom": "Day"}],
               "accounts": [{"code": "13010", "account_type": "Receivable"},
                            {"code": "41001", "account_type": "", "root_type": "Income"}]}
    return {"month": "2026-07", "journals": [journal]}, tables, masters


class SalesPreparationTests(unittest.TestCase):
    def test_reconstructs_real_lines_and_due_date(self):
        data = build(*fixture())
        self.assertEqual(len(data["invoices"]), 1)
        invoice = data["invoices"][0]
        self.assertEqual(invoice["total"], "300")
        self.assertEqual(invoice["lines"][0]["quantity"], "2")
        self.assertEqual(invoice["lines"][0]["rate"], "150")
        self.assertEqual(invoice["due_date"], "2026-07-01")
        self.assertEqual(invoice["lines"][0]["item_source_id"], "30")

    def test_rejects_account_total_mismatch_without_plug(self):
        pilot, rows, masters = fixture()
        rows["ITEMSALE"]["100"]["HARGA"] = "151"
        data = build(pilot, rows, masters)
        self.assertFalse(data["invoices"])
        self.assertIn("item account totals", data["rejected"][0]["reason"])

    def test_rejects_tax_instead_of_omitting_it(self):
        pilot, rows, masters = fixture()
        rows["ITEMSALE"]["100"]["PAJAK"] = "5"
        self.assertIn("tax or discount", build(pilot, rows, masters)["rejected"][0]["reason"])

    def test_rejects_foreign_currency(self):
        pilot, rows, masters = fixture()
        pilot["journals"][0]["lines"][0]["currency_id"] = "USD"
        self.assertFalse(build(pilot, rows, masters)["invoices"])

    def test_rejects_wrong_party_or_missing_customer(self):
        pilot, rows, masters = fixture()
        rows["SALES"]["10"]["IDPEMESAN"] = "21"
        self.assertFalse(build(pilot, rows, masters)["invoices"])
        pilot, rows, masters = fixture()
        masters["parties"][0]["role"] = "supplier"
        self.assertFalse(build(pilot, rows, masters)["invoices"])

    def test_rejects_duplicate_header(self):
        pilot, rows, masters = fixture()
        pilot["journals"].append(copy.deepcopy(pilot["journals"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            build(pilot, rows, masters)

    def test_rejects_wrong_month_and_precision(self):
        pilot, rows, masters = fixture()
        pilot["journals"][0]["date"] = "2026-08-01"
        self.assertFalse(build(pilot, rows, masters)["invoices"])
        pilot, rows, masters = fixture()
        rows["ITEMSALE"]["100"]["HARGA"] = "150.001"
        self.assertFalse(build(pilot, rows, masters)["invoices"])

    def test_source_is_not_mutated_and_openings_not_claimed(self):
        source = fixture()
        original = copy.deepcopy(source)
        data = build(*source)
        self.assertEqual(source, original)
        self.assertFalse(data["opening_balances_included"])
        self.assertEqual(sum(Decimal(x["amount"]) for x in data["invoices"][0]["lines"]), Decimal("300"))


if __name__ == "__main__":
    unittest.main()
