"""Reconstruct July source sales invoices from genuine item rows and ledger controls.

This prepares monthly activity only, without opening balances or native writes.
Inactive products remain inactive: adapters use described, nonstock invoice lines.
"""
import argparse
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import tempfile

from financial_pilot_export import scalar


SOURCE_SHA = "7891b475853bfba86dad22e4f4d45fe2707e5301de8a9d6e0febe50bd90c966a"
CENT = Decimal("0.01")
TAX_DISCOUNT = ("DISCOUNT", "DISCOUNT2", "DISCOUNT3", "DISCOUNT4", "DISCOUNT5",
                "PAJAK", "PAJAK2", "PAJAK3", "PAJAK4", "PAJAK5")


def number(value, *, positive=False):
    result = Decimal(value)
    if not result.is_finite() or result < 0 or (positive and result == 0):
        raise ValueError("Require finite nonnegative source amount or positive quantity")
    if result != result.quantize(CENT):
        raise ValueError("Source value exceeds native cent precision")
    return result


def check_invoice(journal, sale, tables, masters, items, month="2026-07"):
    header_id = journal["source_header_id"]
    if (month is not None and journal["date"][:7] != month) or not journal["exactly_balanced"]:
        raise ValueError("Require balanced July source header")
    if sale.get("NOJURNAL") != header_id or sale.get("IDPEMESAN") != journal["source_documents"][0]["party_id"]:
        raise ValueError("Source sale/header/party identity mismatch")
    party = masters["parties"].get(sale["IDPEMESAN"])
    if not party or party["role"] != "customer":
        raise ValueError("Require existing real customer master")
    if any(sale.get(k) != v for k, v in {"KURS": "IDR", "NILAIKURS": "1", "POSTED": "T", "TUNAI": "F"}.items()):
        raise ValueError("Only source posted credit IDR/rate1 sales supported")
    if sale.get("NOJURNAL_MEMO") is not None:
        raise ValueError("Memo conversion requires separate reconciliation")
    if any(Decimal(sale.get(k) or "0") != 0 for k in ("BIAYAANTAR", "NILAIDISCOUNT", "PERSENDISCOUNT")):
        raise ValueError("Header charge or discount requires explicit native mapping")
    account = sale["KODEPIUTANG"]
    if masters["accounts"].get(account, {}).get("account_type") != "Receivable":
        raise ValueError("Require source receivable account master")
    expected, receivable, lines = ledger_controls(journal, account)
    actual, native_lines = item_lines(items, masters)
    if actual != expected:
        raise ValueError("Genuine item account totals differ from authoritative source ledger")
    if sum(actual.values()) != receivable:
        raise ValueError("Source invoice debit and genuine item totals differ")
    days = int(sale.get("DUEDAYS") or "0")
    if days < 0 or days > 36500:
        raise ValueError("Invalid source due days")
    posted_date = date.fromisoformat(journal["date"][:10])
    return {"operation_id": journal["operation_id"], "source_header_id": header_id,
            "source_document_id": sale["NOINDEX"], "party_id": sale["IDPEMESAN"],
            "date": posted_date.isoformat(), "due_date": (posted_date + timedelta(days=days)).isoformat(),
            "number": tables["G_JURNAL"][header_id].get("NOJURNAL"),
            "receivable_account": account, "lines": native_lines,
            "expected_lines": lines, "total": str(receivable), "currency": "IDR", "exchange_rate": "1"}


def ledger_controls(journal, receivable_account):
    expected = defaultdict(Decimal)
    expected_lines, receivable = [], Decimal(0)
    for line in journal["lines"]:
        financial = line["financial"]
        debit, credit = number(financial["DEBIT"]), number(financial["KREDIT"])
        if (line["currency_id"] != "IDR" or financial["NILAIKURS"] != "1"
                or Decimal(financial["DEBIT_A"]) != debit or Decimal(financial["KREDIT_A"]) != credit):
            raise ValueError("Require source IDR/rate1 ledger values")
        if debit and credit:
            raise ValueError("Two-sided ledger line requires explicit mapping")
        if line["account_code"] == receivable_account:
            if credit:
                raise ValueError("Outgoing invoice has credit receivable")
            receivable += debit
        else:
            if debit:
                raise ValueError("Outgoing invoice has debit nonreceivable account")
            if credit:
                expected[line["account_code"]] += credit
        if debit or credit:
            expected_lines.append({"account_code": line["account_code"], "debit": str(debit), "credit": str(credit)})
    if not receivable:
        raise ValueError("Require positive real source receivable")
    return dict(expected), receivable, expected_lines


def item_lines(items, masters):
    totals, result = defaultdict(Decimal), []
    if not items:
        raise ValueError("Missing genuine source ITEMSALE lines")
    for row in items:
        if any(Decimal(row.get(k) or "0") != 0 for k in TAX_DISCOUNT):
            raise ValueError("Source tax or discount requires explicit native mapping")
        item = masters["items"].get(row.get("KODEBARANG"))
        if not item or row.get("IDUNIT") != "1" or item["uom"] != "Day" or row.get("KURS") != "IDR":
            raise ValueError("Require known source item with Day unit and IDR")
        account = row.get("KODE")
        if masters["accounts"].get(account, {}).get("root_type") != "Income":
            raise ValueError("Require known source income account")
        quantity = number(row["JUMLAH"], positive=True)
        rate = number(row["HARGA"])
        amount = number(str(quantity * rate))
        totals[account] += amount
        description = row.get("DESKRIPSI") or item["name"]
        result.append({"source_item_line_id": row["NOINDEX"], "item_source_id": row["KODEBARANG"],
                       "account_code": account, "description": "[Zahir item " + item["code"] + "] " + description,
                       "quantity": str(quantity), "rate": str(rate), "amount": str(amount), "uom": "Day"})
    return dict(totals), result


def build(pilot, tables, master_data, month="2026-07"):
    if pilot["month"] != month:
        raise ValueError("July activity helper requires July source package")
    masters = {"parties": {x["source_id"]: x for x in master_data["parties"]},
               "items": {x["source_id"]: x for x in master_data["items"]},
               "accounts": {x["code"]: x for x in master_data["accounts"]}}
    by_sale = defaultdict(list)
    for row in tables["ITEMSALE"].values():
        by_sale[row.get("INDEXJURNAL")].append(row)
    invoices, rejected, seen, seen_operations, seen_sales = [], [], set(), set(), set()
    for journal in pilot["journals"]:
        if journal["source_group_label"] != "SJ":
            continue
        header, operation = journal["source_header_id"], journal["operation_id"]
        if header in seen or operation in seen_operations:
            raise ValueError("Duplicate source header or operation identity")
        seen.add(header)
        seen_operations.add(operation)
        try:
            docs = journal["source_documents"]
            if len(docs) != 1 or docs[0]["relation"] != "SALES":
                raise ValueError("Require one unambiguous source SALES document")
            sale_id = docs[0]["source_id"]
            if sale_id in seen_sales:
                raise ValueError("Duplicate source SALES identity")
            seen_sales.add(sale_id)
            sale = tables["SALES"][sale_id]
            invoices.append(check_invoice(journal, sale, tables, masters, by_sale[sale_id],month=month))
        except (ValueError, KeyError, TypeError, ArithmeticError) as error:
            rejected.append({"operation_id": operation, "source_header_id": header, "reason": str(error)})
    return {"schema_version": 1, "source_sha256": pilot.get("source_sha256"), "month": "2026-07",
            "opening_balances_included": False, "native_writes_performed": False,
            "scope": "July sales activity only; historical openings and payment allocation remain separate",
            "product_policy": "Preserve inactive products; native free-text lines retain genuine source item references",
            "invoices": invoices, "rejected": rejected}


def prepare(source, pilot_path, masters_path, output):
    manifest = json.loads((source / "manifest.json").read_text())
    pilot, masters = json.loads(pilot_path.read_text()), json.loads(masters_path.read_text())
    if (manifest["source_sha256"] != SOURCE_SHA or manifest["source"] != "gdb" or manifest["field_errors"]
            or pilot["source_sha256"] != SOURCE_SHA or masters["source_sha256"] != SOURCE_SHA
            or pilot["records_sha256"] != manifest["records_sha256"]):
        raise ValueError("Require exact reviewed main source snapshot and matching packages")
    tables, checksum = defaultdict(dict), hashlib.sha256()
    with (source / "records.jsonl").open("rb") as stream:
        for line in stream:
            checksum.update(line)
            row = json.loads(line)
            if row["source_relation"] not in {"SALES", "ITEMSALE", "G_JURNAL"}:
                continue
            payload = {k: scalar(row["payload"], k) for k in row["payload"]}
            identifier = payload["NOINDEX"]
            if identifier in tables[row["source_relation"]]:
                raise ValueError("Duplicate source relation identity")
            tables[row["source_relation"]][identifier] = payload
    if checksum.hexdigest() != manifest["records_sha256"]:
        raise ValueError("Source extraction checksum mismatch")
    data = build(pilot, tables, masters)
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(dir=output.parent, prefix=output.name + ".")
    try:
        with os.fdopen(descriptor, "w") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(data, stream, ensure_ascii=False)
            stream.write("\n")
        os.replace(temporary, output)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"accepted": len(data["invoices"]), "rejected": len(data["rejected"]),
            "item_lines": sum(len(x["lines"]) for x in data["invoices"]),
            "opening_balances_included": False, "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "pilot", "masters", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source, args.pilot, args.masters, args.output)))
