"""Export an exact source-review package; never create native or financial records."""

import argparse
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile


FINANCIAL = ("DEBIT", "KREDIT", "DEBIT_A", "KREDIT_A", "NILAIKURS")
FLAGS = ("POSTING", "DELETED", "VOID", "ONHOLD", "TIPE")
NEEDED = {"KIRAAN", "KELOMPOK", "G_JURNAL", "JURNALVC", "SALES", "BELI", "SUBSIDER",
          "CARDFILE", "KASIN", "KASOUT"}


def scalar(payload, field):
    cell = payload.get(field)
    if cell is None:
        return None
    if not isinstance(cell, list) or len(cell) != 2:
        raise ValueError("Malformed source cell: " + field)
    kind, value = cell
    if kind == "NoneType":
        return None
    if kind == "float":
        result = Decimal.from_float(float.fromhex(value))
        if not result.is_finite():
            raise ValueError("Nonfinite source number")
        return str(result)
    if kind in {"str", "int", "decimal", "bool", "date", "datetime", "time"}:
        return str(value)
    raise ValueError("Unsupported source encoding: " + str(kind))


def required(payload, field):
    result = scalar(payload, field)
    if result is None or not result.strip():
        raise ValueError("Missing source identity: " + field)
    return result


def money(payload, field):
    value = scalar(payload, field)
    if value is None:
        return None
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("Nonfinite financial amount")
    return result


def normalize(records, source_sha, month):
    if not re.fullmatch(r"[0-9a-f]{64}", source_sha) or (month is not None and not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month)):
        raise ValueError("Expected exact source SHA-256 and calendar month")
    groups = defaultdict(list)
    identities = set()
    for row in records:
        relation = row["source_relation"]
        if relation not in NEEDED:
            continue
        identity = (relation, row["source_key"])
        if identity in identities:
            raise ValueError("Duplicate source row identity")
        identities.add(identity)
        groups[relation].append(row)
    headers, accounts = {}, set()
    for row in groups["G_JURNAL"]:
        key = required(row["payload"], "NOINDEX")
        if key in headers:
            raise ValueError("Duplicate journal header identity")
        headers[key] = row
    for row in groups["KIRAAN"]:
        key = required(row["payload"], "KODE")
        if key in accounts:
            raise ValueError("Duplicate account identity")
        accounts.add(key)
    group_names = {required(row["payload"], "KELOMPOK"): scalar(row["payload"], "NAMAKELOMPOK")
                   for row in groups["KELOMPOK"]}
    journals, excluded, unmatched = {}, [], []
    for row in groups["JURNALVC"]:
        payload = row["payload"]
        header_id = scalar(payload, "NOINDEX_JURNAL")
        header = headers.get(header_id)
        if header is None:
            # Unjoined source rows are outside GET_ACCOUNT_BALANCE_BY_DATE's inner join.
            unmatched.append(row["source_key"])
            continue
        date = required(header["payload"], "TANGGAL")
        if month is not None and date[:7] != month:
            continue
        code = scalar(payload, "KODE")
        amounts = {field: money(payload, field) for field in FINANCIAL}
        if code is None and all(amounts[field] is None for field in FINANCIAL[:4]):
            excluded.append(row["source_key"])
            continue
        if code not in accounts or any(amounts[field] is None for field in FINANCIAL[:4]):
            raise ValueError("July source account or monetary population is invalid")
        if header_id not in journals:
            h = header["payload"]
            journals[header_id] = {
                "operation_id": "zahir:" + source_sha + ":G_JURNAL:" + header_id,
                "source_header_id": header_id, "source_header_key": header["source_key"],
                "date": date, "group": scalar(h, "KELOMPOK"),
                "source_group_label": group_names.get(scalar(h, "KELOMPOK")),
                "flags": {field: scalar(h, field) for field in FLAGS},
                "source_master_header_id": scalar(h, "MASTERJURNAL"),
                "lines": [], "source_documents": [], "subsidiary_references": [],
            }
        journals[header_id]["lines"].append({
            "source_line_key": row["source_key"], "source_line_id": required(payload, "NOINDEX"),
            "account_code": code, "currency_id": scalar(payload, "KURS"),
            "financial": {field: scalar(payload, field) for field in FINANCIAL},
            "source_job_id": scalar(payload, "NOJOB"), "source_department_id": scalar(payload, "DEPT"),
        })
    party_types = {required(row["payload"], "ID"): scalar(row["payload"], "TIPE")
                   for row in groups["CARDFILE"]}
    for relation, party_field in (("SALES", "IDPEMESAN"), ("BELI", "IDPEMESAN"),
                                  ("KASIN", "IDPEMBAYAR"), ("KASOUT", "IDPENERIMA")):
        for row in groups[relation]:
            payload = row["payload"]
            journal = journals.get(scalar(payload, "NOJURNAL"))
            if journal is not None:
                journal["source_documents"].append({"relation": relation, "source_key": row["source_key"],
                    "source_id": scalar(payload, "NOINDEX"), "party_id": scalar(payload, party_field),
                    "source_party_type": party_types.get(scalar(payload, party_field)),
                    "posted_flag": scalar(payload, "POSTED"), "cash_flag": scalar(payload, "TUNAI"),
                    "memo_header_id": scalar(payload, "NOJURNAL_MEMO")})
    for row in groups["SUBSIDER"]:
        payload = row["payload"]
        journal = journals.get(scalar(payload, "INDEXJURNALUMUM"))
        if journal is not None:
            journal["subsidiary_references"].append({"source_key": row["source_key"],
                "source_master_header_id": scalar(payload, "NOINDEX_JURNAL"),
                "party_id": scalar(payload, "ID"), "currency_id": scalar(payload, "KURS"),
                "source_amount": scalar(payload, "TOTAL"),
                "mapping_status": "Source reference only; not a native party/line allocation decision"})
    with localcontext() as context:
        context.prec = 2000
        for journal in journals.values():
            journal["lines"].sort(key=lambda row: row["source_line_key"])
            journal["source_documents"].sort(key=lambda row: (row["relation"], row["source_key"]))
            journal["subsidiary_references"].sort(key=lambda row: row["source_key"])
            difference = sum((Decimal(row["financial"]["DEBIT"]) - Decimal(row["financial"]["KREDIT"])
                              for row in journal["lines"]), Decimal(0))
            if difference.quantize(Decimal("0.01")) != 0:
                raise ValueError("Source journal does not balance at cent precision")
            journal["balance_difference"] = str(difference)
            journal["exactly_balanced"] = difference == 0
    return {
        "schema_version": 1, "source_sha256": source_sha, "month": month,
        "posting_ready": False, "purpose": "Source review and staging only; not native draft import or certification",
        "posting_gate": "Approved opening GL plus party/document AR/AP reconciliation is required",
        "authoritative_population": "GET_ACCOUNT_BALANCE_BY_DATE: JURNALVC inner joined G_JURNAL by date; no raw POSTING filter",
        "not_included": "Raw JURNAL is not appended; source monetary amounts are not rounded or replaced",
        "excluded_nonmonetary_source_keys": sorted(excluded),
        "unjoined_global_source_keys": sorted(unmatched),
        "unjoined_scope": "Retained as source exceptions outside original date-balance inner join; no date inferred",
        "journals": sorted(journals.values(), key=lambda journal: (journal["date"], journal["source_header_id"])),
    }


def prepare(source, output, month):
    manifest = json.loads((source / "manifest.json").read_text())
    if manifest["source"] not in {"gdb", "gbk"} or manifest["field_errors"]:
        raise ValueError("Require reviewed error-free GDB or GBK source extraction")
    path = source / "records.jsonl"
    checksum = hashlib.sha256()
    records = []
    with path.open("rb") as stream:
        for line in stream:
            checksum.update(line)
            row = json.loads(line)
            if row["source_relation"] in NEEDED:
                records.append(row)
    if checksum.hexdigest() != manifest["records_sha256"]:
        raise ValueError("Source extraction hash mismatch")
    data = normalize(records, manifest["source_sha256"], month)
    data["source_kind"] = manifest["source"]
    data["snapshot_scope"] = "This exact snapshot only; never concatenate backup and main histories"
    data["records_sha256"] = checksum.hexdigest()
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
    return {"month": month, "source_kind": data["source_kind"],
            "source_sha256": data["source_sha256"], "records_sha256": data["records_sha256"],
            "journals": len(data["journals"]), "monetary_lines": sum(len(row["lines"]) for row in data["journals"]),
            "nonmonetary_rows": len(data["excluded_nonmonetary_source_keys"]),
            "unjoined_global_rows": len(data["unjoined_global_source_keys"]),
            "groups": dict(Counter(row["source_group_label"] or row["group"] for row in data["journals"])),
            "posting_ready": False, "output_sha256": hashlib.sha256(output.read_bytes()).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--month", default="2026-07")
    args = parser.parse_args()
    print(json.dumps(prepare(args.source, args.output, args.month)))
