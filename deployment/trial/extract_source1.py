"""Extract the verified July GDB using the isolated, reviewed embedded runtime.

The upload is never attached to an engine. All output is private; stdout contains
only counts and hashes. This command is intentionally separate from target writes.
"""
from collections import defaultdict
import csv
from datetime import date, datetime, time
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import shutil

from common import STATE, private_json

SOURCE = Path("/home/it03/.paseo/uploads/upload_03154105-068c-43fa-8660-cf2979690358/PT EASY RENT BALI MOBILINDO 1.GDB")
SHA = "7891b475853bfba86dad22e4f4d45fe2707e5301de8a9d6e0febe50bd90c966a"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cell(value):
    if hasattr(value, "read"):
        value = value.read()
    if isinstance(value, float):
        return ["float", value.hex()]
    if isinstance(value, Decimal):
        return ["decimal", str(value)]
    if isinstance(value, (datetime, date, time)):
        return [type(value).__name__, value.isoformat()]
    if isinstance(value, bytes):
        return ["bytes", value.hex()]
    if value is None or isinstance(value, (str, int, bool)):
        return [type(value).__name__, value]
    raise ValueError("Unsupported source field type")


def quoted(value):
    return '"' + value.replace('"', '""') + '"'


def main():
    import fdb
    if digest(SOURCE) != SHA:
        raise ValueError("Original source hash mismatch")
    directory = STATE / "source1"
    directory.mkdir(mode=0o700, exist_ok=True)
    stage = directory / "extract"
    stage.mkdir(mode=0o700, exist_ok=True)
    manifest_path = stage / "manifest.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text())
        if previous["source_sha256"] == SHA and digest(stage / "records.jsonl") == previous["records_sha256"]:
            print(json.dumps({"reused_verified_extraction": True, "rows": previous["rows"], "records_sha256": previous["records_sha256"]}))
            return
        raise ValueError("Existing extraction differs; preserve and inspect")
    copy = directory / "engine-working-copy.GDB"
    shutil.copyfile(SOURCE, copy)
    copy.chmod(0o600)
    runtime = STATE / "bank-2023/runtime"
    metadata = Path(__file__).parent / "importers"
    with (metadata / "field-mapping.csv").open() as mapping:
        sensitive = {(row["source_relation"], row["source_column"]) for row in csv.DictReader(mapping)
                     if row["sensitivity"] == "secret_or_legacy_security"}
    private_relations = {row["source_relation"] for row in json.loads((metadata / "relation-inventory.json").read_text())
                         if row["source_policy"] == "private_inert_archive_metadata_only"}
    identity = json.loads((runtime / "sandbox-identity.private.json").read_text())
    fdb.load_api(str(runtime / "opt/firebird/lib/libfbembed.so.2.5.9"))
    con = fdb.connect(dsn=str(copy), user=identity["user"], password=identity["password"], charset="NONE")
    con.default_tpb = fdb.ISOLATION_LEVEL_READ_COMMITED_RO
    cursor = con.cursor()
    cursor.execute("SELECT TRIM(RDB$RELATION_NAME), RDB$VIEW_BLR FROM RDB$RELATIONS WHERE COALESCE(RDB$SYSTEM_FLAG,0)=0 ORDER BY RDB$RELATION_NAME")
    relations = [(str(name).strip(), view is not None) for name, view in cursor.fetchall()]
    counts = {}
    temporary = stage / "records.jsonl.partial"
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w") as output:
            for relation, view in relations:
                cursor.execute("SELECT TRIM(RF.RDB$FIELD_NAME), F.RDB$FIELD_TYPE FROM RDB$RELATION_FIELDS RF JOIN RDB$FIELDS F ON F.RDB$FIELD_NAME=RF.RDB$FIELD_SOURCE WHERE RF.RDB$RELATION_NAME=? ORDER BY RF.RDB$FIELD_POSITION", (relation,))
                all_fields = [(row[0].strip(), row[1]) for row in cursor.fetchall()]
                fields = [name for name, kind in all_fields if kind != 261 and (relation, name) not in sensitive and relation not in private_relations]
                cursor.execute("SELECT " + (",".join(map(quoted, fields)) or "1") + " FROM " + quoted(relation))
                occurrences = defaultdict(int)
                count = 0
                while rows := cursor.fetchmany(256):
                    for values in rows:
                        payload = {field: cell(value) for field, value in zip(fields, values)}
                        text = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
                        row_hash = hashlib.sha256(text.encode()).hexdigest()
                        ordinal = occurrences[row_hash]
                        occurrences[row_hash] += 1
                        record = {"source_relation": relation, "source_key": f"content:{row_hash}:{ordinal}",
                                  "payload": payload, "row_sha256": row_hash}
                        output.write(json.dumps(record, ensure_ascii=True, separators=(",", ":"), allow_nan=False) + "\n")
                        count += 1
                counts[relation] = {"rows": count, "is_view": view, "fields": len(fields),
                                    "excluded_fields": [name for name, _ in all_fields if name not in fields]}
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, stage / "records.jsonl")
    finally:
        cursor.close()
        con.rollback()
        con.close()
    row_count = sum(x["rows"] for x in counts.values())
    base_count = sum(not x["is_view"] for x in counts.values())
    view_count = sum(x["is_view"] for x in counts.values())
    if (row_count, base_count, view_count) != (441496, 140, 100):
        raise ValueError("Complete source population differs from approved source expectation")
    if digest(SOURCE) != SHA:
        raise ValueError("Original source changed")
    manifest = {"source": "gdb", "source_sha256": SHA, "parser_version": "it03-typed-complete-1",
                "records_sha256": digest(stage / "records.jsonl"), "field_errors": 0,
                "rows": row_count, "base_tables": base_count, "derived_views": view_count,
                "relations": counts, "original_unchanged": True,
                "field_coverage": "Mapped fields; legacy credential/archive fields and BLOB payloads withheld by reviewed source policy",
                "engine_copy_unchanged": digest(copy) == SHA,
                "note": "Engine copy bookkeeping may change even with read-only transactions; original upload is never attached"}
    private_json(manifest_path, manifest)
    print(json.dumps({key: manifest[key] for key in ["rows", "base_tables", "derived_views", "records_sha256", "field_errors", "original_unchanged"]}))


if __name__ == "__main__":
    main()
