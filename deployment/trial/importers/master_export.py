"""Prepare private, deterministic master data; never post financial records."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import tempfile


def decode(cell):
    if not isinstance(cell, list) or len(cell) != 2:
        raise ValueError("Invalid source cell")
    kind, value = cell
    if kind == "NoneType":
        return None
    if kind == "float":
        result = Decimal.from_float(float.fromhex(value))
        if not result.is_finite():
            raise ValueError("Nonfinite source number")
        return str(result)
    if kind in ("str", "int", "decimal", "bool", "date", "datetime", "time"):
        return str(value)
    raise ValueError("Unsupported source encoding: " + str(kind))


def value(row, field, default=None):
    return decode(row[field]) if field in row else default


def required(row, field):
    result = value(row, field)
    if result is None or not result.strip():
        raise ValueError("Missing source field: " + field)
    return result.strip()


def account_types(subclass, classification):
    roots = {"1": "Asset", "2": "Liability", "3": "Equity", "4": "Income",
             "5": "Expense", "6": "Expense", "7": "Expense", "8": "Income", "9": "Expense"}
    defaults = {"Asset": "asset_current", "Liability": "liability_current",
                "Equity": "equity", "Income": "income", "Expense": "expense"}
    if classification not in roots:
        raise ValueError("Unmapped account classification")
    root = roots[classification]
    special = {"110": ("Cash", "asset_cash"), "120": ("Bank", "asset_cash"),
               "130": ("Receivable", "asset_receivable"), "210": ("Payable", "liability_payable"),
               "151": ("", "asset_prepayments"), "153": ("", "asset_prepayments"),
               "160": ("", "asset_non_current"), "170": ("Fixed Asset", "asset_fixed"),
               "171": ("Accumulated Depreciation", "asset_fixed"),
               "180": ("Fixed Asset", "asset_non_current"), "190": ("", "asset_non_current"),
               "250": ("", "liability_non_current"), "510": ("Cost of Goods Sold", "expense_direct_cost"),
               "710": ("Depreciation", "expense_depreciation"), "810": ("", "income_other")}
    account_type, odoo_type = special.get(subclass, ("", defaults[root]))
    return root, account_type, odoo_type


def target_names(rows):
    group = lambda r: value(r, "TIPE") if value(r, "TIPE") in ("1", "2") else "contact"
    keys = [(group(r), required(r, "PERUSAHAAN").casefold()) for r in rows]
    counts, reserved, used = Counter(keys), set(keys), set()
    doctype_names = {"1": "customer", "2": "supplier", "contact": "contact"}
    result = {}
    for row, name_key in zip(rows, keys):
        key, name = required(row, "ID"), required(row, "PERUSAHAAN")
        candidate = name
        attempt = 0
        while ((counts[name_key] > 1 and attempt == 0) or len(candidate) > 140
               or candidate.casefold() == doctype_names[name_key[0]]
               or (name_key[0], candidate.casefold()) in used):
            suffix = " [Zahir " + key + ("-" + str(attempt) if attempt else "") + "]"
            candidate = name[:140 - len(suffix)] + suffix
            attempt += 1
            if (name_key[0], candidate.casefold()) not in reserved and (name_key[0], candidate.casefold()) not in used:
                break
        used.add((name_key[0], candidate.casefold()))
        result[key] = candidate
    return result


def normalize(records, source_sha):
    if len(source_sha) != 64 or any(c not in "0123456789abcdef" for c in source_sha):
        raise ValueError("Expected source SHA-256")
    groups = defaultdict(list)
    for record in records:
        if record["source_relation"] in {"CARDFILE", "KIRAAN", "SUBKLAS", "UNIT", "INVENTOR"}:
            groups[record["source_relation"]].append(record["payload"])
    prefix = "zahir_trial.gdb_" + source_sha[:12]
    identity = lambda relation, key: prefix + "_" + relation + "_" + hashlib.sha256(key.encode()).hexdigest()[:16]
    parties, accounts, items = [], [], []
    roles = {"1": "customer", "2": "supplier", "3": "employee", "4": "other"}
    names = target_names(groups["CARDFILE"])
    seen = set()
    for row in groups["CARDFILE"]:
        key, role_id = required(row, "ID"), required(row, "TIPE")
        if role_id not in roles or key in seen:
            raise ValueError("Unknown party role or duplicate source party identity")
        seen.add(key)
        name = required(row, "PERUSAHAAN")
        corporate = value(row, "CORPORATE")
        if corporate not in ("1", "2"):
            raise ValueError("Unknown company/person reference")
        parties.append({"source_id": key, "external_id": identity("card", key),
                        "code": value(row, "KODE"), "name": name, "role": roles[role_id],
                        "erpnext_name": names[key],
                        "company_type": "company" if corporate == "1" else "person",
                        "active": value(row, "ISNOTACTIVE") != "T"})
    subclasses = {required(r, "NOSUBKLASIFIKASI"): required(r, "NOKLASIFIKASI") for r in groups["SUBKLAS"]}
    seen = set()
    for row in groups["KIRAAN"]:
        code, subclass = required(row, "KODE"), required(row, "NOSUBKLASIFIKASI")
        if code in seen or subclass not in subclasses:
            raise ValueError("Duplicate account code or missing source subclass")
        seen.add(code)
        root, account_type, odoo_type = account_types(subclass, subclasses[subclass])
        accounts.append({"code": code, "name": required(row, "NAMA"), "external_id": identity("account", code),
                         "root_type": root, "account_type": account_type, "odoo_type": odoo_type,
                         "source_subclass": subclass, "source_parent": value(row, "PARENT"),
                         "active": value(row, "NOTACTIVE") != "T"})
    units = {required(r, "NOINDEX"): required(r, "KODEUNIT") for r in groups["UNIT"]}
    seen, seen_ids = set(), set()
    for row in groups["INVENTOR"]:
        key, code = required(row, "NOINDEX"), required(row, "KODE")
        unit_id, stock = required(row, "IDUNITDASAR"), value(row, "INVENTORI")
        if code in seen or key in seen_ids or unit_id not in units or stock not in ("T", "F"):
            raise ValueError("Duplicate item code, unknown unit or stock flag")
        seen.add(code)
        seen_ids.add(key)
        items.append({"source_id": key, "code": code, "name": required(row, "DESKRIPSI"),
                      "external_id": identity("item", key), "stock": stock == "T", "uom": units[unit_id],
                      "active": value(row, "ISACTIVE") != "F", "source_activity_flag": value(row, "ISACTIVE")})
    return {"schema_version": 1, "source_sha256": source_sha,
            "company_external_id": prefix + "_company", "parties": parties, "accounts": accounts, "items": items}


def prepare(directory, output):
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["source"] != "gdb" or manifest["field_errors"]:
        raise ValueError("Require the reviewed GDB extraction with no field errors")
    path = directory / "records.jsonl"
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    if checksum != manifest["records_sha256"]:
        raise ValueError("Extraction hash mismatch")
    with path.open() as stream:
        data = normalize((json.loads(line) for line in stream), manifest["source_sha256"])
    data["records_sha256"] = checksum
    output.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=output.name + ".", dir=output.parent)
    try:
        with os.fdopen(descriptor, "w") as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(data, stream, ensure_ascii=False)
            stream.write("\n")
        os.replace(temporary, output)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return {"parties": len(data["parties"]), "roles": dict(Counter(p["role"] for p in data["parties"])),
            "accounts": len(data["accounts"]), "items": len(data["items"]),
            "inactive_items": sum(not item["active"] for item in data["items"]), "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(prepare(args.source, args.output)))
