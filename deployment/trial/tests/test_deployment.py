import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "erpnext-app"))
from common import read_env, private_write
from prepare_itsaplan import patch_runtime
from prepare_payments import prepare
from easyrent_multicompany.scope import validate_selection, append_company_filter


class DeploymentTests(unittest.TestCase):
    def test_environment_is_data_and_roundtrips_literal_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "env"
            original = {"KEY": "literal $(id) `id` 'quote' \\ slash", "A": 'double "quote"'}
            private_write(path, "".join(key + "=" + repr(value) + "\n" for key, value in original.items()))
            self.assertEqual(read_env(path, deployment=True), original)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_private_write_refuses_symlinks(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target"
            target.write_text("preserve")
            link = Path(directory) / "link"
            link.symlink_to(target)
            with self.assertRaises(ValueError): private_write(link, "replace")
            self.assertEqual(target.read_text(), "preserve")

    def test_company_scope_separates_view_and_posting(self):
        self.assertEqual(validate_selection(["A", "B", "C"], ["A", "C"], "B"),
                         {"selected": ["A", "C"], "posting": "B"})
        for selected, posting in [(["A", "D"], "A"), (["A"], "D")]:
            with self.assertRaises(PermissionError): validate_selection(["A", "B"], selected, posting)
        for selected in [[], ["A", "A"], "A", [1], ["A"] * 101]:
            with self.assertRaises(ValueError): validate_selection(["A"], selected, "A")

    def test_native_filter_operators_survive_company_intersection(self):
        original = {"status": ["=", "Overdue"], "docstatus": 1, "posting_date": ["between", ["2026-07-01", "2026-07-31"]]}
        result = append_company_filter("Sales Invoice", original, ["A", "C"])
        self.assertEqual(result[0], ["Sales Invoice", "status", "=", "Overdue"])
        self.assertEqual(result[1], ["Sales Invoice", "docstatus", "=", 1])
        self.assertEqual(result[2][2:], ["between", ["2026-07-01", "2026-07-31"]])
        self.assertEqual(result[-1], ["Sales Invoice", "company", "in", ["A", "C"]])
        self.assertEqual(original["status"], ["=", "Overdue"])
        with self.assertRaises(ValueError): append_company_filter("Sales Invoice", "bad", ["A"])

    def test_responses_adapter_is_exact_endpoint_and_model_only(self):
        source = "async function resolveModel(row: AiAgentRow, sessionId: string): Promise<ModelConfig> {\n  const baseUrl = secret.config.baseUrl ? String(secret.config.baseUrl) : null;\nreturn {};\n}"
        result = patch_runtime(source)
        self.assertIn("createOpenAI", result)
        self.assertIn("baseUrl === process.env.ACCOUNTING_RESPONSES_BASE_URL", result)
        self.assertIn("modelId === process.env.ACCOUNTING_RESPONSES_MODEL", result)
        self.assertIn(".responses(modelId)", result)
        self.assertIn("return {};", result)
        with self.assertRaises(ValueError): patch_runtime("changed upstream")

    def test_all_public_ports_are_loopback_and_databases_private(self):
        for path in ROOT.glob("compose.*.json"):
            data = json.loads(path.read_text())
            for name, service in data["services"].items():
                for port in service.get("ports", []): self.assertTrue(port.startswith("127.0.0.1:"), (path, name))
                if name in ["postgres", "mariadb", "redis-cache", "redis-queue", "minio"]:
                    self.assertFalse(service.get("ports"), (path, name))
                self.assertIn("mem_limit", service)
                self.assertNotIn("privileged", service)

    def test_native_payment_derivation_ignores_self_and_zero_references(self):
        invoice = {"source_header_id": "i", "date": "2026-07-02", "operation_id": "invoice",
                   "source_documents": [{"relation": "SALES", "party_id": "p"}]}
        op = {"source_group": "CR", "source_header_id": "cash", "operation_id": "cashop", "date": "2026-07-03",
              "lines": [{"party_type": "Receivable", "party_id": "p", "account_code": "ar", "debit": "0", "credit": "10"},
                        {"party_type": None, "account_code": "bank", "debit": "10", "credit": "0"}],
              "subsidiary_references": [{"source_master_header_id": "cash", "party_id": "p", "source_amount": "10"},
                  {"source_master_header_id": "i", "party_id": "p", "source_amount": "-10", "currency_id": "IDR", "source_key": "ref"}]}
        result = prepare({"source_sha256": "sha", "records_sha256": "r", "journals": [invoice]}, [op],
                         {"ar": {"account_type": "Receivable"}, "bank": {"account_type": "Bank"}})
        self.assertEqual(result["counts"], {"events": 1, "allocations": 1})
        self.assertEqual(result["events"][0]["pairs"][0]["amount"], "10.00")
        invalid = {**op, "subsidiary_references": [{**op["subsidiary_references"][1], "source_master_header_id": "older"}]}
        result = prepare({"source_sha256": "sha", "records_sha256": "r", "journals": [invoice]}, [invalid],
                         {"ar": {"account_type": "Receivable"}, "bank": {"account_type": "Bank"}})
        self.assertFalse(result["events"])


if __name__ == "__main__": unittest.main()
