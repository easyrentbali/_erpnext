"""Native fixture only in the exact hosted QA site/schema; no HTTP server."""
import base64
import io
import json
import subprocess
import sys

import frappe

SITE = 'bca-qa-20261223-hosted'
DATABASE = 'accounting_bca_qa_20261223'
frappe.init(site=SITE, sites_path='/home/frappe/frappe-bench/sites')
assert frappe.conf.db_name == DATABASE and frappe.conf.db_user == DATABASE
assert frappe.conf.pause_scheduler and frappe.conf.mute_emails
frappe.connect(); frappe.set_user('Administrator')
try:
    key = 'erb_bca_hosted_20261223_seed'
    retained = frappe.db.get_single_value('System Settings', 'setup_complete')
    checkpoint = frappe.db.get_default(key)
    if checkpoint:
        result = json.loads(checkpoint)
        assert result['database'] == DATABASE and all(frappe.db.exists('ERB BCA Review', name) for name in result['reviews'])
    else:
        from easyrent_multicompany.bca_install import setup
        from frappe.utils.file_manager import save_file
        sys.path.insert(0, '/tmp')
        from bca_hosted_fixtures import CONTEXT, ROWS, csv_fixture, pdf_fixture
        setup()
        for email in frappe.get_all('Email Account', pluck='name'):
            frappe.db.set_value('Email Account', email, {'enable_incoming': 0, 'enable_outgoing': 0}, update_modified=False)
        company = 'PT EBM'
        parent = frappe.get_list('Account', filters={'company': company, 'account_type': 'Bank', 'is_group': 0},
            fields=['parent_account'], limit_page_length=1)[0]['parent_account']
        ledger = frappe.get_doc({'doctype': 'Account', 'account_name': 'SAMPEL REKONSTRUKSI BCA QA',
            'account_type': 'Bank', 'company': company, 'parent_account': parent, 'account_currency': 'IDR'}).insert()
        bank = frappe.get_doc({'doctype': 'Bank', 'bank_name': 'SAMPEL REKONSTRUKSI BCA QA'}).insert()
        account = frappe.get_doc({'doctype': 'Bank Account', 'account_name': 'SAMPEL REKONSTRUKSI BCA QA',
            'bank': bank.name, 'company': company, 'is_company_account': 1, 'account': ledger.name,
            'bank_account_no': CONTEXT['account']}).insert()
        customer = frappe.get_doc({'doctype': 'Customer', 'customer_name': 'BUDI — SAMPEL REKONSTRUKSI AVANZA',
            'customer_type': 'Individual', 'customer_group': 'Zahir Customers', 'territory': 'All Territories'}).insert()
        receivable = frappe.get_list('Account', filters={'company': company, 'account_type': 'Receivable', 'is_group': 0},
            pluck='name', limit_page_length=1)[0]
        payment = frappe.get_doc({'doctype': 'Payment Entry', 'payment_type': 'Receive', 'party_type': 'Customer',
            'party': customer.name, 'company': company, 'posting_date': '2026-12-01', 'paid_from': receivable,
            'paid_to': ledger.name, 'paid_from_account_currency': 'IDR', 'paid_to_account_currency': 'IDR',
            'paid_amount': 1000000, 'received_amount': 1000000, 'source_exchange_rate': 1, 'target_exchange_rate': 1,
            'reference_no': 'SAMPEL-QA-BUDI-AVANZA-20261223', 'reference_date': '2026-12-01'}).insert()
        payment.submit()
        xlsx_code = "import io,json,sys;from openpyxl import Workbook;w=Workbook();s=w.active;s.append(['TANGGAL','KETERANGAN','MUTASI','DB/CR','SALDO']);[s.append(r)for r in json.load(sys.stdin)];b=io.BytesIO();w.save(b);sys.stdout.buffer.write(b.getvalue())"
        xlsx = subprocess.run(['/opt/erb-bank-python/bin/python', '-c', xlsx_code], input=json.dumps(ROWS).encode(), capture_output=True, check=True, timeout=20).stdout
        scan_code = "import io,sys,pypdfium2;d=pypdfium2.PdfDocument(sys.stdin.buffer.read());i=d[0].render(scale=3).to_pil().convert('RGB');b=io.BytesIO();i.save(b,format='PDF',resolution=216);sys.stdout.buffer.write(b.getvalue());d.close()"
        scan = subprocess.run(['/opt/erb-bank-python/bin/python', '-c', scan_code], input=pdf_fixture(), capture_output=True, check=True, timeout=20).stdout
        reviews = []
        for label, extension, content in [('CSV', 'csv', csv_fixture()), ('XLSX', 'xlsx', xlsx),
                ('PDF-teks', 'pdf', pdf_fixture()), ('PDF-pindai-OCR', 'pdf', scan)]:
            review = frappe.get_doc({'doctype': 'ERB BCA Review', 'company': company, 'bank_account': account.name,
                'source_file': '/private/files/pending-sample.' + extension, 'format': extension, 'number_format': 'id-ID',
                'period_start': CONTEXT['period_start'], 'period_end': CONTEXT['period_end'], 'account_number': CONTEXT['account'],
                'account_verified': 1, 'opening_balance': CONTEXT['opening_balance'], 'closing_balance': CONTEXT['closing_balance'], 'is_sample': 1}).insert()
            file = save_file('SAMPEL-REKONSTRUKSI-BCA-' + label + '.' + extension, content, review.doctype, review.name,
                is_private=1, df='source_file')
            review.source_file = file.file_url; review.save(); reviews.append(review.name)
        result = {'database': DATABASE, 'site': SITE, 'operation_id': key, 'reviews': reviews,
            'payment': payment.name, 'payment_count': frappe.db.count('Payment Entry'), 'bank_account': account.name,
            'bank_ledger': ledger.name, 'customer': customer.name, 'row_count': 9}
        frappe.db.set_default(key, json.dumps(result)); frappe.db.commit()
    print('BCA_QA_SEED=' + json.dumps(result))
finally:
    frappe.destroy()
