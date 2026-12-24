"""Prepare reviewed Community add-ons and a secret-free Compose definition."""
import ast
import json
from pathlib import Path
import shutil
import subprocess

from common import STATE, private_json
BASE_IMAGE = 'odoo@sha256:bbd1adfd309c51fe0f37bb5393cd7af7daf4b0618abffefea7809659a33d73a0'

MODULES = ["om_account_accountant", "accounting_pdf_reports", "om_report_engine", "om_dynamic_reports", "om_account_reconcile",
           "om_account_bank_statement_import", "om_account_asset", "om_account_budget",
           "om_recurring_payments", "om_account_followup", "om_fiscal_year", "om_excel_reports",
           "om_account_daily_reports", "om_currency_revaluation"]


def main():
    here = Path(__file__).parent
    source = STATE / "sources/odoomates"
    context = STATE / "build/odoo"
    addons = context / "addons"
    addons.mkdir(parents=True, exist_ok=True, mode=0o700)
    modules = set(MODULES)
    pending = list(modules)
    while pending:
        name = pending.pop()
        manifest = ast.literal_eval((source / name / "__manifest__.py").read_text())
        if manifest.get("installable") is False:
            raise ValueError("Selected module is not installable")
        for dependency in manifest.get("depends", []):
            if (source / dependency / "__manifest__.py").exists() and dependency not in modules:
                modules.add(dependency)
                pending.append(dependency)
        shutil.copytree(source / name, addons / name, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".git"))
    shutil.copytree(here / "odoo-addons/erb_intercompany", addons / "erb_intercompany", dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    modules.add("erb_intercompany")
    docker = str(here / "bin/docker")
    base = BASE_IMAGE
    shutil.copyfile(here / 'requirements-odoo.txt', context / 'requirements-odoo.txt')
    # The upstream /mnt/extra-addons is a VOLUME. Recreating a service can retain
    # its old anonymous volume and hide newly packaged modules. Keep reviewed
    # image code outside that data-volume path.
    (context / "Dockerfile").write_text(f"FROM {base}\nUSER root\n" +
        "COPY requirements-odoo.txt /tmp/accounting-requirements.txt\n" +
        "RUN python3 -m pip install --break-system-packages --no-deps --require-hashes --only-binary=:all: -r /tmp/accounting-requirements.txt && python3 -m pip check\n" +
        "USER odoo\nCOPY --chown=odoo:odoo addons/ /opt/accounting-addons/\n" +
        'LABEL org.easyrent.odoomates-revision="8ec8fcac3047d7ee390681d2489537ee330cb919"\n')
    private_json(context / "provenance.json", {"base_image": base, "modules": sorted(modules),
                 "odoomates_source": "8ec8fcac3047d7ee390681d2489537ee330cb919"})
    image = "accounting-odoo:19-community.4"
    common = {"image": image, "logging": {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}}
    config_script = """import os,pathlib
p=pathlib.Path('/config/odoo.conf')
p.write_text('[options]\\naddons_path=/usr/lib/python3/dist-packages/odoo/addons,/opt/accounting-addons\\ndata_dir=/var/lib/odoo\\ndb_host=postgres\\ndb_port=5432\\ndb_user='+os.environ['DB_USER']+'\\ndb_password='+os.environ['DB_PASSWORD']+'\\ndb_name='+os.environ['DB_NAME']+'\\ndbfilter=^'+os.environ['DB_NAME']+'$\\nadmin_passwd='+os.environ['MASTER_PASSWORD']+'\\nlist_db=False\\nproxy_mode=True\\nworkers=2\\nmax_cron_threads=1\\ndb_maxconn=32\\nlimit_memory_soft=1073741824\\nlimit_memory_hard=1610612736\\nlimit_time_cpu=120\\nlimit_time_real=240\\nlog_level=warn\\n')
os.chown(p,100,101);p.chmod(0o600)
"""
    compose = {"name": "accounting-odoo", "services": {
        "postgres": {"image": "postgres:17-alpine", "restart": "no", "mem_limit": "1g", "cpus": 1,
            "environment": {"POSTGRES_DB": "${ODOO_DB_NAME}", "POSTGRES_USER": "${ODOO_DB_USER}", "POSTGRES_PASSWORD": "${ODOO_DB_PASSWORD}"},
            "volumes": ["postgres:/var/lib/postgresql/data"],
            "healthcheck": {"test": ["CMD-SHELL", "pg_isready -U ${ODOO_DB_USER} -d ${ODOO_DB_NAME}"], "interval": "5s", "timeout": "5s", "retries": 20}},
        "configurator": {**common, "user": "0:0", "entrypoint": ["python3", "-c", config_script], "restart": "no", "mem_limit": "256m",
            "environment": {"DB_USER": "${ODOO_DB_USER}", "DB_PASSWORD": "${ODOO_DB_PASSWORD}", "DB_NAME": "${ODOO_DB_NAME}", "MASTER_PASSWORD": "${ODOO_MASTER_PASSWORD}"},
            "volumes": ["config:/config"]},
        "init": {**common, "restart": "no", "mem_limit": "2500m", "cpus": 2,
            "command": ["odoo", "--stop-after-init", "--without-demo=all", "-i", ",".join(["account", "l10n_id", "l10n_id_efaktur_coretax"] + sorted(modules))],
            "volumes": ["config:/etc/odoo:ro", "filestore:/var/lib/odoo"],
            "depends_on": {"postgres": {"condition": "service_healthy"}, "configurator": {"condition": "service_completed_successfully"}}},
        "app": {**common, "restart": "no", "mem_limit": "3g", "cpus": 2,
            "ports": ["127.0.0.1:18069:8069"], "volumes": ["config:/etc/odoo:ro", "filestore:/var/lib/odoo"],
            "depends_on": {"init": {"condition": "service_completed_successfully"}},
            "healthcheck": {"test": ["CMD", "python3", "-c", "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8069/web/health',timeout=5)"], "interval": "20s", "timeout": "10s", "retries": 6, "start_period": "30s"}},
    }, "volumes": {"postgres": {}, "filestore": {}, "config": {}}}
    (here / "compose.odoo.json").write_text(json.dumps(compose, indent=2) + "\n")
    print(json.dumps({"image": image, "context": str(context), "modules": sorted(modules)}))


if __name__ == "__main__":
    main()
