import unittest
import json
import hashlib
from pathlib import Path
import tempfile

from master_export import decode, normalize, account_types, prepare


def row(relation, **values):
    return {"source_relation": relation, "source_key": str(values.get("ID", "1")),
            "payload": {key: ["NoneType", None] if value is None else ["str", value]
                        for key, value in values.items()}}


class ExportTests(unittest.TestCase):
    def test_exact_source_scalars_and_reject_unknown_encoding(self):
        self.assertIsNone(decode(["NoneType", None]))
        self.assertEqual(decode(["float", "0x1.999999999999ap-4"]), "0.1000000000000000055511151231257827021181583404541015625")
        with self.assertRaises(ValueError):
            decode(["surprise", "value"])

    def test_party_roles_and_source_identity_survive_duplicate_names(self):
        records = [row("CARDFILE", ID="1", TIPE="1", KODE="A", PERUSAHAAN="Same", CORPORATE="1"),
                   row("CARDFILE", ID="2", TIPE="1", KODE="B", PERUSAHAAN="same", CORPORATE="2"),
                   row("CARDFILE", ID="3", TIPE="2", KODE="C", PERUSAHAAN="Vendor", CORPORATE="1"),
                   row("CARDFILE", ID="4", TIPE="3", KODE="D", PERUSAHAAN="Employee", CORPORATE="2")]
        result = normalize(records, "a" * 64)
        parties = result["parties"]
        self.assertEqual([p["role"] for p in parties], ["customer", "customer", "supplier", "employee"])
        self.assertEqual(len({p["external_id"] for p in parties}), 4)
        self.assertNotEqual(parties[0]["erpnext_name"].casefold(), parties[1]["erpnext_name"].casefold())
        self.assertEqual(parties[0]["name"], "Same")
        self.assertEqual(parties[1]["company_type"], "person")
        self.assertEqual(result, normalize(records, "a" * 64))

    def test_unknown_party_type_and_duplicate_identity_fail_before_import(self):
        with self.assertRaises(ValueError):
            normalize([row("CARDFILE", ID="1", TIPE="9", PERUSAHAAN="Unknown")], "a" * 64)
        record = row("CARDFILE", ID="1", TIPE="1", PERUSAHAAN="One", CORPORATE="1")
        with self.assertRaises(ValueError):
            normalize([record, record], "a" * 64)

    def test_views_are_not_posted_and_service_item_keeps_unit_and_inactive_flag(self):
        result = normalize([row("DERIVED_SALES", ID="9", TOTAL="999"),
                            row("UNIT", NOINDEX="1", KODEUNIT="Day", NAMAUNIT="Days"),
                            row("INVENTOR", NOINDEX="7", KODE="RENT", DESKRIPSI="Rental",
                                INVENTORI="F", ISACTIVE="F", IDUNITDASAR="1")], "b" * 64)
        self.assertEqual(result["items"][0]["uom"], "Day")
        self.assertFalse(result["items"][0]["stock"])
        self.assertFalse(result["items"][0]["active"])
        self.assertNotIn("transactions", result)

    def test_account_classification_and_unmapped_subclass(self):
        self.assertEqual(account_types("130", "1"), ("Asset", "Receivable", "asset_receivable"))
        self.assertEqual(account_types("210", "2"), ("Liability", "Payable", "liability_payable"))
        self.assertEqual(account_types("510", "5"), ("Expense", "Cost of Goods Sold", "expense_direct_cost"))
        with self.assertRaises(ValueError):
            account_types("unknown", "unknown")

    def test_generated_names_do_not_collide_with_literal_source_names(self):
        records = [row("CARDFILE", ID=str(i), TIPE="1", PERUSAHAAN=name, CORPORATE="1")
                   for i, name in enumerate(["Same", "Same", "Same [Zahir 1]", "x" * 160], 1)]
        names = [p["erpnext_name"] for p in normalize(records, "a" * 64)["parties"]]
        self.assertEqual(len(set(n.casefold() for n in names)), 4)
        self.assertTrue(all(len(n) <= 140 for n in names))

    def test_duplicate_item_identity_is_rejected_even_when_codes_differ(self):
        records = [row("UNIT", NOINDEX="1", KODEUNIT="Day"),
                   row("INVENTOR", NOINDEX="7", KODE="A", DESKRIPSI="One", IDUNITDASAR="1", INVENTORI="F"),
                   row("INVENTOR", NOINDEX="7", KODE="B", DESKRIPSI="Two", IDUNITDASAR="1", INVENTORI="F")]
        with self.assertRaises(ValueError):
            normalize(records, "a" * 64)

    def test_erpnext_reserved_doctype_names_keep_distinct_target_names(self):
        records = [row("CARDFILE", ID="1", TIPE="1", PERUSAHAAN="Customer", CORPORATE="1"),
                   row("CARDFILE", ID="2", TIPE="2", PERUSAHAAN="Supplier", CORPORATE="1"),
                   row("CARDFILE", ID="3", TIPE="4", PERUSAHAAN="Contact", CORPORATE="1")]
        parties = normalize(records, "a" * 64)["parties"]
        for party in parties:
            self.assertNotEqual(party["name"], party["erpnext_name"])
            self.assertIn(party["source_id"], party["erpnext_name"])

    def test_private_output_replaces_old_file_with_restricted_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            records = root / "records.jsonl"
            records.write_text("")
            (root / "manifest.json").write_text(json.dumps({"source": "gdb", "field_errors": 0,
                "records_sha256": hashlib.sha256(b"").hexdigest(), "source_sha256": "a" * 64}))
            output = root / "masters.json"
            output.write_text("old")
            output.chmod(0o644)
            prepare(root, output)
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(output.read_text())["parties"], [])


if __name__ == "__main__":
    unittest.main()
