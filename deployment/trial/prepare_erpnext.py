"""Prepare the pinned native ERPNext image plus reviewed custom apps."""
from pathlib import Path
import json
import shutil
import subprocess

from common import STATE, private_json
BASE_IMAGE = 'frappe/erpnext@sha256:9126e46a87c021049d1a2db50c4725e22318861806fa02b8a9efc0567e37abf6'


def patch_indonesia(source):
    """Escape every XML field once and keep generated tax files private.

    The pinned exporter escaped customer labels manually but omitted item and
    reference labels. Apply guarded substitutions; never edit upstream core.
    """
    replacements = {
        'import frappe\n': 'import frappe\nfrom html import escape\n',
        'def get_preview_sales_invoice(company, start_invoice_date, end_invoice_date, branch=None):\n':
            'def get_preview_sales_invoice(company, start_invoice_date, end_invoice_date, branch=None):\n\tfrappe.get_doc("Company", company).check_permission("read")\n',
        '\t:return: invoices_docs, company_docs\n\t"""\n':
            '\t:return: invoices_docs, company_docs\n\t"""\n\tfrappe.get_doc("Company", doc.company).check_permission("read")\n',
        '\n\tinvoices = frappe.get_all(': '\n\tinvoices = frappe.get_list(',
        '\n\tinvoice_docs = frappe.get_all(': '\n\tinvoice_docs = frappe.get_list(',
        'order_by=\'posting_date\'': 'order_by=\'posting_date\', limit_page_length=0',
        '{company_name}': '{escape(str(company_name))}',
        'env = Environment(loader=FileSystemLoader(template_dir))':
            'env = Environment(loader=FileSystemLoader(template_dir), autoescape=True)',
        '"customer_name": escape_xml_fast(customer_info.customer_name),':
            '"customer_name": customer_info.customer_name,',
        'else escape_xml_fast(\n\t\t\t\tcustomer_info.company_address_tax_id),':
            'else customer_info.company_address_tax_id,',
        '"file_name": file_name,': '"file_name": file_name,\n\t\t"is_private": 1,',
    }
    for before, after in replacements.items():
        expected = 2 if before == "order_by='posting_date'" else 1
        if source.count(before) != expected:
            raise ValueError('Pinned localization XML implementation changed')
        source = source.replace(before, after)
    return source


def patch_tax_importer(source):
    replacements = {
        'import frappe\n': 'import frappe\nfrom html import escape\n',
        '<td>{content}</td>': '<td>{escape(str(content))}</td>',
        "{log['message']}": "{escape(str(log['message']))}",
        '\t\t\tif is_invoice_exsist:\n':
            '\t\t\tif is_invoice_exsist:\n\t\t\t\tfrappe.get_doc("Sales Invoice", referensi).check_permission("write")\n',
    }
    for before, after in replacements.items():
        if source.count(before) != 1:
            raise ValueError('Pinned localization importer implementation changed')
        source = source.replace(before, after)
    return source


def main():
    here = Path(__file__).parent
    context = STATE / "build/erpnext"
    context.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name, source in [("easyrent_multicompany", here / "erpnext-app"),
                         ("erpnext_indonesia_localization", STATE / "sources/indonesia")]:
        shutil.copytree(source, context / name, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".git"))
    exporter = context / 'erpnext_indonesia_localization/erpnext_indonesia_localization/erpnext_indonesia_localization/doctype/coretax_xml_exporter/coretax_xml_exporter.py'
    exporter.write_text(patch_indonesia(exporter.read_text()))
    importer = exporter.parent.parent / 'coretax_importer/coretax_importer.py'
    importer.write_text(patch_tax_importer(importer.read_text()))
    shutil.copyfile(here / 'requirements-runtime.txt', context / 'requirements-runtime.txt')
    docker = str(here / "bin/docker")
    base = BASE_IMAGE
    (context / "Dockerfile").write_text(f"FROM {base}\n" +
        "COPY requirements-runtime.txt /tmp/accounting-requirements-runtime.txt\n" +
        "RUN env/bin/pip install --no-deps --require-hashes --only-binary=:all: -r /tmp/accounting-requirements-runtime.txt && env/bin/pip check\n" +
        "COPY --chown=frappe:frappe easyrent_multicompany /home/frappe/frappe-bench/apps/easyrent_multicompany\n" +
        "COPY --chown=frappe:frappe erpnext_indonesia_localization /home/frappe/frappe-bench/apps/erpnext_indonesia_localization\n" +
        "RUN env/bin/pip install --no-deps -e apps/easyrent_multicompany -e apps/erpnext_indonesia_localization && ls -1 apps > sites/apps.txt && bench build --apps easyrent_multicompany,erpnext_indonesia_localization && ln -sfn /home/frappe/frappe-bench/apps/easyrent_multicompany/easyrent_multicompany/public /home/frappe/frappe-bench/assets/easyrent_multicompany && ln -sfn /home/frappe/frappe-bench/apps/erpnext_indonesia_localization/erpnext_indonesia_localization/public /home/frappe/frappe-bench/assets/erpnext_indonesia_localization\n" +
        'LABEL org.easyrent.custom-app="easyrent_multicompany0.2.1" org.easyrent.indonesia-revision="4c5273d14370920f3517fa75780fa497a0787c02"\n')
    private_json(context / "provenance.json", {"base_image": base, "custom_version": "0.2.1",
                 "indonesia_source": "4c5273d14370920f3517fa75780fa497a0787c02"})
    image = "accounting-erpnext:16.62.0-finance.5"
    log = {"driver": "json-file", "options": {"max-size": "10m", "max-file": "3"}}
    common = {"image": image, "volumes": ["sites:/home/frappe/frappe-bench/sites"],
              "restart": "no", "logging": log}
    ready = {"configurator": {"condition": "service_completed_successfully"},
             "site-init": {"condition": "service_completed_successfully"}}
    configure = """ls -1 apps > sites/apps.txt
bench set-config -g db_host mariadb
bench set-config -gp db_port 3306
bench set-config -g redis_cache redis://redis-cache:6379
bench set-config -g redis_queue redis://redis-queue:6379
bench set-config -g redis_socketio redis://redis-queue:6379
bench set-config -gp socketio_port 9000
bench set-config -g webserver_host backend
bench set-config -gp webserver_port 8000
bench set-config -g chromium_path /usr/lib/chromium/chromium-headless-shell
ln -sfn /home/frappe/frappe-bench/apps/easyrent_multicompany/easyrent_multicompany/public sites/assets/easyrent_multicompany
ln -sfn /home/frappe/frappe-bench/apps/erpnext_indonesia_localization/erpnext_indonesia_localization/public sites/assets/erpnext_indonesia_localization
"""
    initialize = """if [ ! -f sites/erpnext-trial.easyrentbali.com/site_config.json ]; then
bench new-site erpnext-trial.easyrentbali.com --mariadb-user-host-login-scope='%' --db-root-username root --db-root-password "$$DB_ROOT_PASSWORD" --admin-password "$$ADMIN_PASSWORD" --install-app erpnext --set-default
fi
bench --site erpnext-trial.easyrentbali.com install-app erpnext_indonesia_localization
bench --site erpnext-trial.easyrentbali.com install-app easyrent_multicompany
bench --site erpnext-trial.easyrentbali.com execute easyrent_multicompany.install.setup
bench --site erpnext-trial.easyrentbali.com set-config host_name https://erpnext-trial.easyrentbali.com
bench --site erpnext-trial.easyrentbali.com set-config mute_emails 1
bench --site erpnext-trial.easyrentbali.com enable-scheduler
bench --site erpnext-trial.easyrentbali.com set-maintenance-mode off
bench --site erpnext-trial.easyrentbali.com clear-cache
ln -sfn /home/frappe/frappe-bench/apps/easyrent_multicompany/easyrent_multicompany/public sites/assets/easyrent_multicompany
ln -sfn /home/frappe/frappe-bench/apps/erpnext_indonesia_localization/erpnext_indonesia_localization/public sites/assets/erpnext_indonesia_localization
"""
    services = {
        "mariadb": {"image": "mariadb:11.8", "restart": "no", "mem_limit": "1500m", "cpus": 1,
            "environment": {"MARIADB_ROOT_PASSWORD": "${ERP_DB_ROOT_PASSWORD}", "MARIADB_ROOT_HOST": "%"},
            "command": ["--character-set-server=utf8mb4", "--collation-server=utf8mb4_unicode_ci", "--innodb-buffer-pool-size=384M", "--max-connections=100"],
            "volumes": ["mariadb:/var/lib/mysql"], "logging": log,
            "healthcheck": {"test": ["CMD", "healthcheck.sh", "--connect", "--innodb_initialized"], "interval": "5s", "timeout": "5s", "retries": 30}},
        "redis-cache": {"image": "redis:7.4-alpine", "restart": "no", "mem_limit": "256m", "cpus": 0.5, "logging": log},
        "redis-queue": {"image": "redis:7.4-alpine", "restart": "no", "mem_limit": "384m", "cpus": 0.5,
            "command": ["redis-server", "--appendonly", "yes"], "volumes": ["queue:/data"], "logging": log},
        "configurator": {**common, "restart": "no", "entrypoint": ["bash", "-ec", configure], "mem_limit": "512m",
            "depends_on": {"mariadb": {"condition": "service_healthy"}, "redis-cache": {"condition": "service_started"}, "redis-queue": {"condition": "service_started"}}},
        "site-init": {**common, "restart": "no", "entrypoint": ["bash", "-ec", initialize], "mem_limit": "3g", "cpus": 2,
            "environment": {"DB_ROOT_PASSWORD": "${ERP_DB_ROOT_PASSWORD}", "ADMIN_PASSWORD": "${ERP_ADMIN_PASSWORD}"},
            "depends_on": {"configurator": {"condition": "service_completed_successfully"}}},
        "backend": {**common, "mem_limit": "2g", "cpus": 2, "depends_on": ready,
            "environment": {"GUNICORN_WORKERS": "2", "GUNICORN_THREADS": "2", "FORWARDED_ALLOW_IPS": "*"}},
        "frontend": {**common, "mem_limit": "256m", "cpus": 1, "command": ["nginx-entrypoint.sh"],
            "ports": ["127.0.0.1:18080:8080"], "depends_on": {"backend": {"condition": "service_started"}, "websocket": {"condition": "service_started"}},
            "environment": {"BACKEND": "backend:8000", "SOCKETIO": "websocket:9000", "FRAPPE_SITE_NAME_HEADER": "erpnext-trial.easyrentbali.com", "TRUST_UPSTREAM_FORWARDED_PROTO": "on", "CLIENT_MAX_BODY_SIZE": "50m"},
            "healthcheck": {"test": ["CMD", "curl", "-fsS", "-o", "/dev/null", "http://127.0.0.1:8080/login"], "interval": "20s", "timeout": "10s", "retries": 6, "start_period": "30s"}},
        "websocket": {**common, "mem_limit": "384m", "cpus": 1, "command": ["node", "/home/frappe/frappe-bench/apps/frappe/socketio.js"], "depends_on": ready},
        "queue-short": {**common, "mem_limit": "1g", "cpus": 1, "command": ["bench", "worker", "--queue", "short,default"], "depends_on": ready},
        "queue-long": {**common, "mem_limit": "1g", "cpus": 1, "command": ["bench", "worker", "--queue", "long"], "depends_on": ready},
        "scheduler": {**common, "mem_limit": "512m", "cpus": 0.5, "command": ["bench", "schedule"], "depends_on": ready},
    }
    (here / "compose.erpnext.json").write_text(json.dumps({"name": "accounting-erpnext", "services": services,
        "volumes": {"sites": {}, "mariadb": {}, "queue": {}}}, indent=2) + "\n")
    print(json.dumps({"context": str(context), "image": image, "base": base}))


if __name__ == "__main__":
    main()
