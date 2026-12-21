"""Offline synthetic Coretax file generation; no tax authority connection."""
from decimal import Decimal
import hashlib
import json
import io
from pathlib import Path
from xml.etree import ElementTree as ET
import frappe

ROOT = Path('/home/frappe/frappe-bench/sites/.accounting-inputs')
frappe.init(site='erpnext-trial.easyrentbali.com', sites_path='/home/frappe/frappe-bench/sites')
frappe.connect()
frappe.set_user('Administrator')
try:
    from erpnext_indonesia_localization.erpnext_indonesia_localization.doctype.coretax_xml_exporter.coretax_xml_exporter import generate_xml_file
    exporter = frappe.db.get_value('Coretax XML Exporter', {'company': 'QA Accounting A', 'start_invoice_date': '2026-07-01', 'end_invoice_date': '2026-07-31'})
    exporter = frappe.get_doc('Coretax XML Exporter', exporter) if exporter else frappe.get_doc({
        'doctype': 'Coretax XML Exporter', 'company': 'QA Accounting A', 'start_invoice_date': '2026-07-01', 'end_invoice_date': '2026-07-31'}).insert()
    invoice = {'posting_date': '2026-07-05', 'opt': 'Normal', 'kode_transaksi': '01', 'additional_info': '',
        'custom_document': '', 'tax_custom_document_period': '', 'name': 'SYNTHETIC-QA & <TAX>', 'facility_stamp': '',
        'seller_id_ntku': '0000000000000000000000', 'buyer_tin': '0000000000000000', 'buyer_document': 'TIN',
        'buyer_country_code': 'IDN', 'buyer_document_number': '', 'customer_name': 'Synthetic QA & <Buyer>',
        'customer_address': 'Synthetic QA & <Address>', 'customer_email_as_per_tax_id': '', 'customers_nitku': '0000000000000000000000',
        'items': [{'opt': 'B', 'code': '000000', 'name': 'Synthetic QA & <Service>', 'unit': 'UM.0033',
            'price': '1000.00', 'qty': 1, 'total_discount': 0, 'tax_base': '1000.00', 'other_tax_base': '1000.00',
            'vatrate': 12, 'vat': '120.00', 'stlg_rate': 0, 'stlg': 0}]}
    company = frappe._dict(company_name='QA Accounting A')
    existing = frappe.db.get_all('File', filters={'attached_to_doctype': exporter.doctype, 'attached_to_name': exporter.name}, pluck='name')
    if existing:
        file = frappe.get_doc('File', existing[0])
    else:
        generate_xml_file({'tin': '0000000000000000', 'sales_invoices': [invoice]}, company, exporter)
        file = frappe.get_doc('File', {'attached_to_doctype': exporter.doctype, 'attached_to_name': exporter.name})
    data = Path(file.get_full_path()).read_bytes()
    xml = ET.fromstring(data)
    assert file.is_private == 1 and xml.tag == 'TaxInvoiceBulk'
    assert xml.findtext('.//BuyerName') == invoice['customer_name']
    assert xml.findtext('.//GoodService/Name') == invoice['items'][0]['name']
    assert xml.findtext('.//RefDesc') == invoice['name']
    assert len(xml.findall('.//GoodService')) == 1
    assert sum(Decimal(x.text) for x in xml.findall('.//TaxBase')) == Decimal('1000')
    assert sum(Decimal(x.text) for x in xml.findall('.//VAT')) == Decimal('120')
    # Exercise the real result-file reader with explicitly synthetic references.
    # No tax authority is contacted and no migrated source invoice is changed.
    from openpyxl import Workbook
    from frappe.utils.file_manager import save_file
    from erpnext_indonesia_localization.erpnext_indonesia_localization.doctype.coretax_importer.coretax_importer import update_sales_invoice_from_xlsx, CoreTaxImporter
    def result_file(reference, label):
        book = Workbook()
        book.active.append(['Referensi', 'Tanggal Faktur Pajak', 'Nomor Faktur Pajak', 'Status Faktur'])
        book.active.append([reference, '2026-07-05', 'SYNTHETIC-NOT-A-DJP-NUMBER', 'APPROVED'])
        stream = io.BytesIO(); book.save(stream)
        name = 'synthetic-coretax-result-' + label + '.xlsx'
        old = frappe.db.get_value('File', {'file_name': name, 'owner': frappe.session.user})
        file = frappe.get_doc('File', old) if old else save_file(name, stream.getvalue(), 'User', frappe.session.user, is_private=1)
        old_import = frappe.db.get_value('CoreTax Importer', {'import_file': file.file_url})
        importer = frappe.get_doc('CoreTax Importer', old_import) if old_import else frappe.get_doc({'doctype': 'CoreTax Importer', 'import_file': file.file_url}).insert()
        frappe.db.commit()
        update_sales_invoice_from_xlsx(file.file_url, importer.name)
        importer.reload()
        return importer
    allowed_invoice = frappe.db.get_value('Sales Invoice', {'custom_zahir_source_id': 'QA:SALES-C'})
    assert allowed_invoice and frappe.db.get_value('Sales Invoice', allowed_invoice, 'company') == 'QA Accounting C'
    imported = result_file(allowed_invoice, 'allowed')
    assert imported.importer_status == 'Succeed'
    assert frappe.db.get_value('Sales Invoice', allowed_invoice, 'nomor_faktur_pajak') == 'SYNTHETIC-NOT-A-DJP-NUMBER'
    frappe.db.commit()
    blocked_invoice = frappe.db.get_value('Sales Invoice', {'custom_zahir_source_id': 'QA:SALES-B'})
    before = frappe.db.get_value('Sales Invoice', blocked_invoice, ['coretax_status', 'nomor_faktur_pajak'])
    frappe.set_user('qa-finance-limited@team.easyrentbali.com')
    denied = result_file(blocked_invoice, 'denied')
    assert denied.importer_status == 'Failed'
    frappe.set_user('Administrator')
    assert frappe.db.get_value('Sales Invoice', blocked_invoice, ['coretax_status', 'nomor_faktur_pajak']) == before
    frappe.db.commit()
    result = {'offline_generation_passed': True, 'well_formed': True, 'totals_verified': True, 'escaping_verified': True,
        'private_attachment': True, 'sha256': hashlib.sha256(data).hexdigest(), 'synthetic_only': True,
        'validation': 'XML structure, field roundtrip and decimal totals; no authoritative XSD supplied', 'DJP_submission': False,
        'source_tax_identity_certified': False, 'native_result_import_verified': True, 'restricted_result_import_denied': True}
    (ROOT / 'coretax-qa.json').write_text(json.dumps(result, indent=2) + '\n')
    (ROOT / 'coretax-qa.json').chmod(0o600)
    print(json.dumps(result))
finally:
    frappe.db.rollback()
    frappe.destroy()
