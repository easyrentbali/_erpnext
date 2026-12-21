"""Matched private snapshots and isolated native restore verification.

Only task-owned container/volume/database identities are allowed. Restores use
new scratch databases/volumes, never overwrite live trial or production data.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess

from common import STATE, DEPLOYMENT_ENV, read_env, private_json

DOCKER = str(Path(__file__).parent / "bin/docker")


def run(args, **kwargs):
    result = subprocess.run([DOCKER, *args], capture_output=not any(key in kwargs for key in ["stdout", "stderr"]), **kwargs)
    if result.returncode:
        raise RuntimeError("Owned backup/restore command failed; response withheld")
    return result


def file_run(path, args):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as output:
        result = subprocess.run([DOCKER, *args], stdout=output, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError("Owned backup command failed; private partial retained")
    with path.open("rb") as source:
        checksum = hashlib.file_digest(source, "sha256").hexdigest()
    return {"path": str(path), "bytes": path.stat().st_size, "sha256": checksum}


def volume_snapshot(directory, volume):
    if not volume.startswith(("accounting-erpnext_", "accounting-odoo_", "accounting-itsaplan_")):
        raise ValueError("Unexpected volume scope")
    archive = directory / (volume + ".tar.gz")
    record = file_run(archive, ["run", "--rm", "--network", "none", "--memory", "256m", "--cpus", "1",
        "-v", volume + ":/source:ro", "--entrypoint", "tar", "nginx:1.29-alpine", "-czf", "-", "-C", "/source", "."])
    restore_volume = volume + "_restore_" + directory.name
    run(["volume", "create", restore_volume])
    with archive.open("rb") as source:
        result = subprocess.run([DOCKER, "run", "--rm", "-i", "--network", "none", "--memory", "256m", "--cpus", "1",
            "-v", restore_volume + ":/restore", "--entrypoint", "tar", "nginx:1.29-alpine", "-xzf", "-", "-C", "/restore"],
            stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError("Scratch file restore failed")
    # Compare regular-file contents; symlinks and ownership are preserved by tar.
    script = "cd /data && find . -type f -exec sha256sum {} \\; | sort"
    checks = []
    for name in [volume, restore_volume]:
        result = run(["run", "--rm", "--network", "none", "--memory", "128m", "-v", name + ":/data:ro",
                      "--entrypoint", "sh", "nginx:1.29-alpine", "-c", script])
        checks.append(hashlib.sha256(result.stdout).hexdigest())
    if checks[0] != checks[1]:
        raise ValueError("Restored file multiset differs")
    run(["volume", "rm", restore_volume])
    return {**record, "restored_file_hashes_match": True, "scratch_volume_removed": True}


def postgres_snapshot(directory, name, user, database):
    container = "accounting-" + name + "-postgres-1"
    dump = directory / (name + ".pgdump")
    record = file_run(dump, ["exec", container, "pg_dump", "-U", user, "-Fc", database])
    restore = database + "_restore_" + directory.name
    run(["exec", container, "createdb", "-U", user, restore])
    with dump.open("rb") as source:
        result = subprocess.run([DOCKER, "exec", "-i", container, "pg_restore", "-U", user, "-d", restore, "--exit-on-error"],
            stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode:
        raise RuntimeError("Scratch PostgreSQL restore failed")
    sql = "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename"
    def counts(db):
        tables = run(["exec", container, "psql", "-U", user, "-d", db, "-Atc", sql]).stdout.decode().splitlines()
        result = {}
        if any(not table.replace('_', '').isalnum() for table in tables):
                raise ValueError("Unexpected maintained table identifier")
        for offset in range(0, len(tables), 100):
            query = ' UNION ALL '.join(f'''SELECT '{table}', count(*) FROM "{table}"''' for table in tables[offset:offset + 100])
            for row in run(['exec', container, 'psql', '-U', user, '-d', db, '-Atc', query]).stdout.decode().splitlines():
                table, count = row.rsplit('|', 1)
                result[table] = int(count)
        return result
    original, restored = counts(database), counts(restore)
    if original != restored:
        raise ValueError("Restored PostgreSQL table counts differ")
    run(["exec", container, "dropdb", "-U", user, restore])
    return {**record, "restored_tables": len(restored), "all_table_counts_match": True, "scratch_database_removed": True}


def main():
    config = read_env(DEPLOYMENT_ENV, deployment=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    directory = STATE / "backups" / stamp
    directory.mkdir(parents=True, mode=0o700)
    application_containers = ["accounting-odoo-app-1", "accounting-itsaplan-api-1", "accounting-itsaplan-worker-1",
        "accounting-itsaplan-bot-1", "accounting-itsaplan-web-1", "accounting-itsaplan-proxy-1",
        "accounting-erpnext-backend-1", "accounting-erpnext-frontend-1", "accounting-erpnext-scheduler-1",
        "accounting-erpnext-queue-short-1", "accounting-erpnext-queue-long-1", "accounting-erpnext-websocket-1",
        "accounting-itsaplan-minio-1"]
    # Bounded owned maintenance window gives database and file snapshots the same
    # application write boundary. Database services and tunnel remain available.
    run(["stop", "--time", "30", *application_containers])
    receipt = {"started_at": stamp, "application_writes_paused": True, "postgres": {}, "volumes": {}}
    try:
        for name, prefix in [("odoo", "ODOO"), ("itsaplan", "ITSAPLAN")]:
            receipt["postgres"][name] = postgres_snapshot(directory, name, config[prefix + "_DB_USER"], config[prefix + "_DB_NAME"])
        site_result = run(["exec", "accounting-erpnext-mariadb-1", "sh", "-c",
            'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -N -e "SHOW DATABASES"'])
        candidates = [name for name in site_result.stdout.decode().splitlines() if name not in ["information_schema", "mysql", "performance_schema", "sys"]]
        if len(candidates) != 1 or not candidates[0].replace("_", "").isalnum():
            raise ValueError("Unexpected isolated MariaDB inventory")
        db = candidates[0]
        receipt["mariadb"] = file_run(directory / "erpnext.sql", ["exec", "accounting-erpnext-mariadb-1", "sh", "-c",
            'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb-dump -u root --single-transaction --routines --triggers --events "$1"', "sh", db])
        scratch = "accounting_restore_" + stamp
        run(["exec", "accounting-erpnext-mariadb-1", "sh", "-c",
             'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -e "CREATE DATABASE $1"', "sh", scratch])
        with (directory / "erpnext.sql").open("rb") as source:
            result = subprocess.run([DOCKER, "exec", "-i", "accounting-erpnext-mariadb-1", "sh", "-c",
                'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root "$1"', "sh", scratch], stdin=source, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode:
            raise RuntimeError("Scratch MariaDB restore failed")
        counts = []
        for database in [db, scratch]:
            command = ["exec", "accounting-erpnext-mariadb-1", "sh", "-c",
                'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -N "$1" -e "$2"', "sh", database]
            tables = run([*command, "SHOW TABLES"]).stdout.decode().splitlines()
            observed = []
            for offset in range(0, len(tables), 100):
                batch = tables[offset:offset + 100]
                if any("`" in table or "'" in table for table in batch):
                    raise ValueError("Unexpected maintained table identifier")
                query = " UNION ALL ".join(f"SELECT '{table}', COUNT(*) FROM `{table}`" for table in batch)
                observed.extend(run([*command, query]).stdout.decode().splitlines())
            counts.append(sorted(observed))
        if counts[0] != counts[1]:
            raise ValueError("Restored ERPNext accounting counts differ")
        run(["exec", "accounting-erpnext-mariadb-1", "sh", "-c",
             'MYSQL_PWD="$MARIADB_ROOT_PASSWORD" exec mariadb -u root -e "DROP DATABASE $1"', "sh", scratch])
        receipt["mariadb"].update({"all_table_counts_match": True, "restored_tables": len(counts[0]), "scratch_database_removed": True})
        for volume in ["accounting-erpnext_sites", "accounting-odoo_filestore", "accounting-odoo_config", "accounting-itsaplan_minio-data"]:
            receipt["volumes"][volume] = volume_snapshot(directory, volume)
        receipt["deployment_env"] = file_run(directory / "deployment-env.tar.gz", ["run", "--rm", "--network", "none", "--memory", "64m",
            "-v", str(DEPLOYMENT_ENV) + ":/secrets/.env.deployment:ro", "--entrypoint", "tar", "nginx:1.29-alpine", "-czf", "-", "-C", "/secrets", ".env.deployment"])
        receipt["restore_verified"] = True
    finally:
        run(["start", "accounting-itsaplan-minio-1"])
        run(["start", *application_containers[:-1]])
        private_json(directory / "receipt.private.json", receipt)
    private_json(STATE / "backups/latest.private.json", {"directory": str(directory), **receipt})
    print(json.dumps({"backup_directory": str(directory), "restore_verified": receipt.get("restore_verified", False),
                      "note": "Local recovery copy; independent off-host backup remains unconfigured"}))


if __name__ == "__main__":
    main()
