"""Reconstructed statements only. No customer files, bank access or live imports."""
from datetime import date
from pathlib import Path
import csv
import importlib.util
import io
import json
import os
import shutil
import unittest

SOURCE = Path(__file__).resolve().parents[2] / 'image/bank_parser/bca.py'
spec = importlib.util.spec_from_file_location('bca_parser', SOURCE)
bca = importlib.util.module_from_spec(spec); spec.loader.exec_module(bca)
CONTEXT = {'company': 'PT EBM', 'bank': 'BCA', 'account': '0001112222', 'currency': 'IDR', 'number_format': 'id-ID',
    'period_start': '2026-12-01', 'period_end': '2026-12-31', 'opening_balance': '10.000.000,00',
    'closing_balance': '11.043.500,00', 'account_verified_from_source': True}
ROWS = [
    ['01/12', 'BUDI Avanza receipt — RECONSTRUCTED SAMPLE', '1.000.000,00', 'CR', '11.000.000,00'],
    ['02/12', 'Partial receipt', '500.000,00', 'CR', '11.500.000,00'],
    ['03/12', 'Combined receipt', '750.000,00', 'CR', '12.250.000,00'],
    ['04/12', 'BCA fee', '6.500,00', 'DB', '12.243.500,00'],
    ['05/12', 'Refundable deposit receipt', '300.000,00', 'CR', '12.543.500,00'],
    ['06/12', 'Deposit release', '400.000,00', 'DB', '12.143.500,00'],
    ['07/12', 'Customer refund', '1.150.000,00', 'DB', '10.993.500,00'],
    ['08/12', 'Repeated genuine transaction', '25.000,00', 'CR', '11.018.500,00'],
    ['08/12', 'Repeated genuine transaction', '25.000,00', 'CR', '11.043.500,00'],
]


def csv_fixture(rows=ROWS):
    stream = io.StringIO(); writer = csv.writer(stream, delimiter=';'); writer.writerow(['TANGGAL', 'KETERANGAN', 'MUTASI', 'DB/CR', 'SALDO']); writer.writerows(rows)
    return stream.getvalue().encode()


def pdf_fixture():
    # Minimal machine-generated PDF with public reconstructed rows; no external service or report dependency.
    lines = ['RECONSTRUCTED BCA SAMPLE - NOT A BANK STATEMENT', 'NO REKENING : 0001112222', 'PERIODE : DESEMBER 2026',
        'TANGGAL KETERANGAN CBG MUTASI SALDO', 'SALDO AWAL : 10.000.000,00']
    for row in ROWS:
        description = row[1].replace('—', '-')
        lines.append(f'{row[0]} {description} 0998 {row[2]} {row[3]} {row[4]}')
    lines.append('SALDO AKHIR : 11.043.500,00')
    content = 'BT /F1 9 Tf 35 805 Td 14 TL\n' + '\n'.join('(' + line.replace('(', '\\(').replace(')', '\\)') + ') Tj T*' for line in lines) + '\nET'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
        b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>', b'<< /Length ' + str(len(content.encode())).encode() + b' >>\nstream\n' + content.encode() + b'\nendstream']
    output = b'%PDF-1.4\n'; offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(output)); output += str(index).encode() + b' 0 obj\n' + obj + b'\nendobj\n'
    xref = len(output); output += b'xref\n0 6\n0000000000 65535 f \n' + b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets[1:])
    return output + b'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n' + str(xref).encode() + b'\n%%EOF'


class BcaParserTests(unittest.TestCase):
    def test_indonesian_and_english_number_formats_and_precision(self):
        self.assertEqual(bca.money('1.234.567,89', 'id-ID'), 123456789)
        self.assertEqual(bca.money('1,234,567.89', 'en-US'), 123456789)
        self.assertEqual(bca.money(1234.5, 'id-ID'), 123450)
        self.assertIsNone(bca.money('-', 'id-ID'))
        for value, locale in [('1.234', 'en-US'), ('12.34,00', 'id-ID'), ('NaN', 'id-ID'), ('1', 'automatic'), ('1.001', 'en-US')]:
            with self.subTest(value=value), self.assertRaises(bca.StatementError):
                bca.money(value, locale)

    def test_yearless_period_validation_and_invalid_dates(self):
        start, end = date(2026, 12, 1), date(2026, 12, 31)
        self.assertEqual(bca.statement_date('01/12', start, end), '2026-12-01')
        self.assertEqual(bca.statement_date('01/12/2026', start, end), '2026-12-01')
        self.assertEqual(bca.statement_date(date(2026, 12, 1), start, end), '2026-12-01')
        for value in ['01/11', '31/02', 'PEND', '2025-12-01']:
            with self.assertRaises((bca.StatementError, ValueError)):
                bca.statement_date(value, start, end)

    def test_csv_preserves_repeat_occurrences_and_private_row_provenance(self):
        result = bca.parse_statement(csv_fixture(), 'csv', CONTEXT)
        self.assertTrue(result['valid'], result['issues'])
        self.assertEqual(len(result['rows']), 9)
        self.assertEqual(len({row['id'] for row in result['rows']}), 9)
        self.assertEqual(result['rows'][-1]['description'], result['rows'][-2]['description'])
        self.assertEqual(result['rows'][-1]['amount_minor'], result['rows'][-2]['amount_minor'])
        self.assertNotEqual(result['rows'][-1]['id'], result['rows'][-2]['id'])
        self.assertEqual(result['calculated_closing_minor'], 1104350000)
        replay = bca.parse_statement(csv_fixture(), 'csv', CONTEXT)
        self.assertEqual(result['source_sha256'], replay['source_sha256'])
        self.assertEqual(result['rows'][0]['source_rows'], [2])

    def test_multiline_description_continuation_and_independent_credit_debit_columns(self):
        rows = [['01/12', 'Receipt\nBUDI', '1.000.000,00', 'CR', '11.000.000,00'], ['', 'Avanza detail', '', '', '']]
        result = bca.parse_statement(csv_fixture(rows), 'csv', {**CONTEXT, 'closing_balance': '11.000.000,00'})
        self.assertTrue(result['valid']); self.assertIn('Avanza detail', result['rows'][0]['description']); self.assertEqual(result['rows'][0]['source_rows'], [2, 3, 4])
        content = b'TANGGAL;KETERANGAN;DEBIT;CREDIT;SALDO\n01/12;Payment;;1.000.000,00;11.000.000,00\n'
        self.assertTrue(bca.parse_statement(content, 'csv', {**CONTEXT, 'closing_balance': '11.000.000,00'})['valid'])

    def test_invalid_balances_accounts_directions_and_duplicate_selection_block_import(self):
        result = bca.parse_statement(csv_fixture(), 'csv', {**CONTEXT, 'closing_balance': '1,00'})
        self.assertFalse(result['valid'])
        with self.assertRaises(bca.StatementError):
            bca.reviewed_selection(result, [result['rows'][0]['id']])
        result = bca.parse_statement(csv_fixture([['01/12', 'Payment', '1.000.000,00', '', '11.000.000,00']]), 'csv', {**CONTEXT, 'closing_balance': '11.000.000,00'})
        self.assertFalse(result['valid']); self.assertIn('direction', result['rows'][0]['errors'][0])
        result = bca.parse_statement(csv_fixture(), 'csv', CONTEXT)
        for ids in [[], [result['rows'][0]['id']] * 2, ['missing']]:
            with self.assertRaises(bca.StatementError):
                bca.reviewed_selection(result, ids)
        self.assertEqual(len(bca.reviewed_selection(result, [result['rows'][0]['id']])), 1)
        self.assertFalse(bca.parse_statement(csv_fixture(), 'csv', {**CONTEXT, 'account_verified_from_source': False})['valid'])

    def test_text_pdf_preserves_dates_amounts_and_printed_balances(self):
        result = bca.parse_statement(pdf_fixture(), 'pdf', CONTEXT)
        self.assertTrue(result['valid'], {'issues': result['issues'], 'rows': result['rows']})
        self.assertEqual(len(result['rows']), 9)
        self.assertFalse(result['ocr_review_required'])
        self.assertEqual(result['rows'][0]['page'], 1)
        self.assertFalse(bca.parse_statement(pdf_fixture(), 'pdf', {**CONTEXT, 'account': '9991112222'})['valid'])

    def test_xlsx_uses_one_plain_sheet_and_rejects_formulas(self):
        from openpyxl import Workbook
        workbook = Workbook(); sheet = workbook.active; sheet.append(['TANGGAL', 'KETERANGAN', 'MUTASI', 'DB/CR', 'SALDO'])
        for row in ROWS:
            sheet.append(row)
        stream = io.BytesIO(); workbook.save(stream)
        result = bca.parse_statement(stream.getvalue(), 'xlsx', CONTEXT)
        self.assertTrue(result['valid']); self.assertEqual(len(result['rows']), 9)
        sheet['C2'] = '=1+1'; stream = io.BytesIO(); workbook.save(stream)
        with self.assertRaises(bca.StatementError):
            bca.parse_statement(stream.getvalue(), 'xlsx', CONTEXT)

    @unittest.skipUnless(shutil.which('tesseract'), 'Local Tesseract is not installed in this test runtime')
    def test_printed_scan_requires_explicit_per_row_human_confirmation(self):
        import pypdfium2
        document = pypdfium2.PdfDocument(pdf_fixture()); image = document[0].render(scale=3).to_pil().convert('RGB')
        stream = io.BytesIO(); image.save(stream, format='PDF', resolution=216); document.close()
        result = bca.parse_statement(stream.getvalue(), 'pdf', CONTEXT)
        self.assertTrue(result['ocr_review_required'])
        self.assertTrue(result['valid'], result)
        selected = [row['id'] for row in result['rows']]
        with self.assertRaises(bca.StatementError):
            bca.reviewed_selection(result, selected)
        self.assertEqual(len(bca.reviewed_selection(result, selected, confirmed_ocr_ids=selected)), len(ROWS))

    def test_file_period_and_workbook_limits(self):
        for content, format, context in [(b'', 'csv', CONTEXT), (b'x' * (bca.MAX_BYTES + 1), 'csv', CONTEXT),
                (b'x', 'ofx', CONTEXT), (b'not a workbook', 'xlsx', CONTEXT), (csv_fixture(), 'csv', {**CONTEXT, 'currency': 'USD'}),
                (csv_fixture(), 'csv', {**CONTEXT, 'period_end': '2025-12-01'}), (b'no rows', 'csv', CONTEXT)]:
            with self.subTest(format=format), self.assertRaises((bca.StatementError, ValueError)):
                bca.parse_statement(content, format, context)

    def test_explicit_corrections_retain_original_cells_and_cannot_change_provenance(self):
        content = csv_fixture([['01/12', 'Printed scan transfer', '1.000.000,00', '?', '11.000.000,00']])
        context = {**CONTEXT, 'closing_balance': '11.000.000,00'}
        first = bca.parse_statement(content, 'csv', context); identity = first['rows'][0]['id']
        fixed = bca.parse_statement(content, 'csv', {**context, 'corrections': {identity: {'direction': 'CR'}}})
        self.assertTrue(fixed['valid']); self.assertEqual(fixed['rows'][0]['raw']['direction'], '?')
        self.assertEqual(fixed['rows'][0]['corrected_fields'], {'direction': 'CR'})
        self.assertEqual(fixed['source_sha256'], first['source_sha256'])
        with self.assertRaises(bca.StatementError):
            bca.parse_statement(content, 'csv', {**context, 'corrections': {identity: {'page': 4}}})

    def test_invalid_rows_stay_visible_and_unmarked_credit_is_an_explicit_format_decision(self):
        cases = [
            ['01/12', '', '1.000.000,00', 'CR', '11.000.000,00'],
            ['01/12', 'Conflicting direction', '1.000.000,00 DB', 'CR', '9.000.000,00'],
            ['01/12', 'Negative amount', '-1.000.000,00', 'DB', '11.000.000,00'],
            ['PEND', 'Pending date', '1.000.000,00', 'CR', '11.000.000,00'],
            ['01/12', 'Incorrect printed balance', '1.000.000,00', 'CR', '12.000.000,00'],
        ]
        for row in cases:
            result = bca.parse_statement(csv_fixture([row]), 'csv', {**CONTEXT, 'closing_balance': '11.000.000,00'})
            self.assertFalse(result['valid']); self.assertTrue(result['rows'][0]['errors'])
        context = {**CONTEXT, 'closing_balance': '11.000.000,00', 'unmarked_amounts_are_credit': True}
        result = bca.parse_statement(csv_fixture([['01/12', 'Unmarked credit', '1.000.000,00', '', '11.000.000,00']]), 'csv', context)
        self.assertTrue(result['valid']); self.assertEqual(result['rows'][0]['direction'], 'CR')

    def test_workbook_and_pdf_security_budgets_and_headers(self):
        import zipfile
        from openpyxl import Workbook
        for suffix in ['xl/vbaProject.bin', 'xl/externalLinks/link1.xml']:
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, 'w') as archive:
                archive.writestr(suffix, b'x')
            with self.assertRaises(bca.StatementError):
                bca.xlsx_rows(stream.getvalue())
        workbook = Workbook(); workbook.create_sheet('Second visible sheet'); stream = io.BytesIO(); workbook.save(stream)
        with self.assertRaises(bca.StatementError):
            bca.xlsx_rows(stream.getvalue())
        with self.assertRaises(bca.StatementError):
            bca.csv_rows(b'\xff\xff\xff')
        with self.assertRaises(bca.StatementError):
            bca.csv_rows(b'Tanggal;Date;Mutasi\n01/12;01/12;1,00\n')
        with self.assertRaises(bca.StatementError):
            bca.pdf_rows(b'not a PDF')
        result = bca.parse_statement(pdf_fixture(), 'pdf', {**CONTEXT, 'summary_corrections': {'SALDO AWAL': '1,00'}})
        self.assertFalse(result['valid']); self.assertEqual(result['printed_summary']['SALDO AWAL'], '10.000.000,00')
        with self.assertRaises(bca.StatementError):
            bca.parse_statement(pdf_fixture(), 'pdf', {**CONTEXT, 'summary_corrections': {'UNKNOWN': '1,00'}})


if __name__ == '__main__':
    unittest.main()
