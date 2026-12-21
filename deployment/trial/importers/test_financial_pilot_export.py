import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from financial_pilot_export import normalize, prepare


SOURCE = "a" * 64


def row(relation, key, **values):
    return {"source_relation": relation, "source_key": key,
            "payload": {k: ["NoneType", None] if v is None else ["str", str(v)] for k, v in values.items()}}


def fixture():
    return [row("KIRAAN", "a1", KODE="11010"), row("KIRAAN", "a2", KODE="41010"),
            row("G_JURNAL", "h1", NOINDEX="7", TANGGAL="2026-07-02T00:00:00", KELOMPOK="GJ", POSTING="F"),
            row("JURNALVC", "l1", NOINDEX="1", NOINDEX_JURNAL="7", KODE="11010", KURS="1", NILAIKURS="1", DEBIT="10.25", KREDIT="0", DEBIT_A="10.25", KREDIT_A="0"),
            row("JURNALVC", "l2", NOINDEX="2", NOINDEX_JURNAL="7", KODE="41010", KURS="1", NILAIKURS="1", DEBIT="0", KREDIT="10.25", DEBIT_A="0", KREDIT_A="10.25")]


class FinancialPilotTests(unittest.TestCase):
    def test_only_authoritative_population_and_stable_ids(self):
        records = fixture() + [row("JURNAL", "duplicate", NOINDEX_JURNAL="7", KODE="11010", DEBIT="999", KREDIT="0")]
        result = normalize(records, SOURCE, "2026-07")
        self.assertEqual(result, normalize(list(reversed(records)), SOURCE, "2026-07"))
        self.assertFalse(result["posting_ready"])
        self.assertEqual(len(result["journals"]), 1)
        self.assertEqual(len(result["journals"][0]["lines"]), 2)
        self.assertEqual(result["journals"][0]["flags"]["POSTING"], "F")
        self.assertEqual(result["journals"][0]["balance_difference"], "0.00")

    def test_excludes_only_explicit_nonmonetary_rows(self):
        empty = row("JURNALVC", "null", NOINDEX="3", NOINDEX_JURNAL="7", KODE=None,
                    DEBIT=None, KREDIT=None, DEBIT_A=None, KREDIT_A=None)
        result = normalize(fixture() + [empty], SOURCE, "2026-07")
        self.assertEqual(result["excluded_nonmonetary_source_keys"], ["null"])
        empty["payload"]["DEBIT"] = ["decimal", "1"]
        with self.assertRaises(ValueError):
            normalize(fixture() + [empty], SOURCE, "2026-07")

    def test_unknown_account_null_money_and_unbalanced_journal_fail(self):
        for field, cell in [("KODE", ["str", "unknown"]), ("DEBIT", ["NoneType", None]),
                            ("DEBIT", ["decimal", "11.25"])]:
            records = fixture()
            records[3]["payload"][field] = cell
            with self.subTest(field=field, cell=cell), self.assertRaises(ValueError):
                normalize(records, SOURCE, "2026-07")

    def test_duplicate_identity_and_invalid_numeric_encoding_fail(self):
        records = fixture()
        with self.assertRaises(ValueError):
            normalize(records + [records[3]], SOURCE, "2026-07")
        records[3]["payload"]["DEBIT"] = ["float", "nan"]
        with self.assertRaises(ValueError):
            normalize(records, SOURCE, "2026-07")

    def test_unjoined_rows_are_explicit_exceptions_and_source_group_labels_retained(self):
        records = fixture() + [row("KELOMPOK", "group", KELOMPOK="GJ", NAMAKELOMPOK="General Journal"),
                               row("JURNALVC", "orphan", NOINDEX="9", NOINDEX_JURNAL="missing", KODE="11010", DEBIT="99", KREDIT="0")]
        result = normalize(records, SOURCE, "2026-07")
        self.assertEqual(result["unjoined_global_source_keys"], ["orphan"])
        self.assertEqual(result["journals"][0]["source_group_label"], "General Journal")

    def test_exact_float_values_and_account_party_references(self):
        records = fixture()
        records[3]["payload"]["DEBIT"] = ["float", "0x1.4800000000000p+3"]
        records += [row("SALES", "doc1", NOINDEX="8", NOJURNAL="7", IDPEMESAN="42"),
                    row("SUBSIDER", "alloc1", ID="42", NOINDEX_JURNAL="7", INDEXJURNALUMUM="7", TOTAL="10.25", KURS="1")]
        result = normalize(records, SOURCE, "2026-07")
        journal = result["journals"][0]
        self.assertEqual(journal["lines"][0]["financial"]["DEBIT"], "10.25")
        self.assertEqual(journal["source_documents"][0]["party_id"], "42")
        self.assertEqual(journal["subsidiary_references"][0]["party_id"], "42")

    def test_hash_mismatch_refuses_and_output_is_private(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            content = "".join(json.dumps(r) + "\n" for r in fixture())
            (root / "records.jsonl").write_text(content)
            manifest = {"source": "gdb", "field_errors": 0, "source_sha256": SOURCE,
                        "records_sha256": hashlib.sha256(content.encode()).hexdigest()}
            (root / "manifest.json").write_text(json.dumps(manifest))
            output = root / "pilot.json"
            output.write_text("old")
            output.chmod(0o644)
            receipt = prepare(root, output, "2026-07")
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            self.assertEqual(receipt["journals"], 1)
            manifest["records_sha256"] = "b" * 64
            (root / "manifest.json").write_text(json.dumps(manifest))
            with self.assertRaises(ValueError):
                prepare(root, output, "2026-07")

    def test_backup_snapshot_is_explicit_and_never_combined_with_main(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            content = "".join(json.dumps(r) + "\n" for r in fixture())
            (root / "records.jsonl").write_text(content)
            manifest = {"source": "gbk", "field_errors": 0, "source_sha256": "b" * 64,
                        "records_sha256": hashlib.sha256(content.encode()).hexdigest()}
            (root / "manifest.json").write_text(json.dumps(manifest))
            output = root / "backup-pilot.json"
            receipt = prepare(root, output, "2026-07")
            result = json.loads(output.read_text())
            self.assertEqual(result["source_kind"], "gbk")
            self.assertEqual(receipt["source_kind"], "gbk")
            self.assertEqual(result["source_sha256"], "b" * 64)
            self.assertNotEqual(result["journals"][0]["operation_id"],
                                normalize(fixture(), SOURCE, "2026-07")["journals"][0]["operation_id"])

    def test_cash_document_preserves_actual_employee_creditor_without_inventing_supplier(self):
        records = fixture() + [row("CARDFILE", "party55", ID="55", TIPE="3"),
                               row("KASOUT", "cash16", NOINDEX="16", NOJURNAL="7", IDPENERIMA="55", POSTED="T")]
        journal = normalize(records, SOURCE, "2026-07")["journals"][0]
        self.assertEqual(journal["source_documents"][0]["relation"], "KASOUT")
        self.assertEqual(journal["source_documents"][0]["party_id"], "55")
        self.assertEqual(journal["source_documents"][0]["source_party_type"], "3")


if __name__ == "__main__":
    unittest.main()
