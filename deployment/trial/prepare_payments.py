"""Derive exact July invoice allocations from source subsidiary identities."""
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
import json

from common import STATE, private_json


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def prepare(pilot, operations, accounts, month='2026-07'):
    canonical = {row["source_header_id"]: row for row in pilot["journals"]}
    result, reasons = [], Counter()
    for operation in operations:
        if operation["source_group"] not in ["CR", "CD"]:
            continue
        controls = [line for line in operation["lines"] if line["party_type"]]
        if len(controls) != 1:
            reasons["control_count"] += 1
            continue
        control = controls[0]
        refs = [ref for ref in operation["subsidiary_references"] if ref["party_id"] and
                Decimal(ref["source_amount"]) != 0 and ref["source_master_header_id"] != operation["source_header_id"]]
        if not refs:
            reasons["no_invoice_references"] += 1
            continue
        grouped, rejected = {}, None
        for ref in refs:
            invoice = canonical.get(ref["source_master_header_id"])
            relation = "SALES" if operation["source_group"] == "CR" else "BELI"
            if not invoice or (month is not None and invoice["date"][:7] != month):
                rejected = "older_or_unavailable_invoice"
                break
            docs = invoice["source_documents"]
            if (len(docs) != 1 or docs[0]["relation"] != relation or docs[0]["party_id"] != ref["party_id"]
                    or ref["party_id"] != control["party_id"] or ref["currency_id"] != "IDR" or Decimal(ref["source_amount"]) >= 0):
                rejected = "invoice_reference_mismatch"
                break
            key = invoice["operation_id"]
            if key not in grouped:
                grouped[key] = {"invoice_operation_id": key, "amount": Decimal(0), "source_references": []}
            grouped[key]["amount"] -= Decimal(ref["source_amount"])
            grouped[key]["source_references"].append({"source_key": ref["source_key"], "amount": str(-Decimal(ref["source_amount"]))})
        if rejected:
            reasons[rejected] += 1
            continue
        expected = abs(money(control["debit"]) - money(control["credit"]))
        if sum((money(pair["amount"]) for pair in grouped.values()), Decimal(0)) != expected:
            reasons["allocation_total_mismatch"] += 1
            continue
        banks = [line for line in operation["lines"] if accounts[line["account_code"]]["account_type"] in ["Bank", "Cash"]]
        if len(banks) != 1 or len(operation["lines"]) != 2:
            reasons["requires_complex_native_payment"] += 1
            continue
        result.append({"cash_operation_id": operation["operation_id"], "source_cash_header_id": operation["source_header_id"],
            "source_group": operation["source_group"], "date": operation["date"], "party_id": control["party_id"],
            "control_account": control["account_code"], "bank_account": banks[0]["account_code"],
            "amount": str(expected), "pairs": [{**pair, "amount": str(money(pair["amount"]))} for pair in grouped.values()]})
    return {"source_sha256": pilot["source_sha256"], "records_sha256": pilot["records_sha256"], "month": "2026-07",
            "events": result, "counts": {"events": len(result), "allocations": sum(len(row["pairs"]) for row in result)},
            "excluded_reason_counts": dict(reasons), "policy": "Exact source references only; unsupported and older balances retain journals"}


def main():
    p = STATE / "source1"
    pilot = json.loads((p / "financial-analysis/july-pilot.json").read_text())
    operations = json.loads((p / "financial-analysis/july-nonsales-native.json").read_text())["operations"]
    accounts = {row["code"]: row for row in json.loads((p / "masters.json").read_text())["accounts"]}
    result = prepare(pilot, operations, accounts)
    private_json(p / "financial-analysis/july-exact-native-payments.json", result)
    print(json.dumps({"counts": result["counts"], "excluded_reason_counts": result["excluded_reason_counts"]}))


if __name__ == "__main__":
    main()
