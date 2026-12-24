"""MIT-licensed Easy Rent BCA normalization. No bank access, credentials or posting.

All OCR rows require explicit human confirmation, even when recognition confidence is high.
"""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import csv
import hashlib
import io
import json
import re
import subprocess
import tempfile
import zipfile

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 2000
MAX_PAGES = 20
HEADERS = {'tanggal': 'date', 'date': 'date', 'keterangan': 'description', 'description': 'description',
    'mutasi': 'amount', 'amount': 'amount', 'debit': 'debit', 'debet': 'debit', 'withdrawal': 'debit',
    'credit': 'credit', 'kredit': 'credit', 'deposit': 'credit', 'saldo': 'balance', 'balance': 'balance',
    'db/cr': 'direction', 'direction': 'direction', 'referensi': 'reference', 'reference': 'reference'}


class StatementError(ValueError):
    pass


def money(value, locale):
    if locale not in ('id-ID', 'en-US'):
        raise StatementError('Choose the statement number format explicitly')
    if value is None or str(value).strip() in ('', '-'):
        return None
    raw = str(value).strip().replace('\u00a0', '').replace('Rp', '').strip()
    if isinstance(value, (int, float, Decimal)):
        raw = str(value)
    elif locale == 'id-ID':
        if not re.fullmatch(r'-?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d{1,2})?', raw):
            raise StatementError('Invalid Indonesian amount')
        raw = raw.replace('.', '').replace(',', '.')
    else:
        if not re.fullmatch(r'-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?', raw):
            raise StatementError('Invalid English-format amount')
        raw = raw.replace(',', '')
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise StatementError('Invalid statement amount') from None
    if not value.is_finite() or value * 100 != (value * 100).to_integral_value() or abs(value) > Decimal('90071992547409.91'):
        raise StatementError('Amount precision/size requires review')
    return int(value * 100)


def statement_date(value, start, end):
    if isinstance(value, datetime):
        result = value.date()
    elif isinstance(value, date):
        result = value
    else:
        raw = str(value or '').strip()
        if re.fullmatch(r'\d{1,2}/\d{1,2}', raw):
            day, month = map(int, raw.split('/'))
            candidates = []
            for year in range(start.year, end.year + 1):
                try:
                    candidate = date(year, month, day)
                except ValueError:
                    continue
                if start <= candidate <= end:
                    candidates.append(candidate)
            if len(candidates) != 1:
                raise StatementError('Yearless date is ambiguous or outside the selected period')
            result = candidates[0]
        elif re.fullmatch(r'\d{1,2}/\d{1,2}/\d{4}', raw):
            day, month, year = map(int, raw.split('/')); result = date(year, month, day)
        else:
            try:
                result = date.fromisoformat(raw)
            except ValueError:
                raise StatementError('Invalid statement date') from None
    if not start <= result <= end:
        raise StatementError('Statement date falls outside the selected period')
    return result.isoformat()


def _table_rows(values, page=1, locations=None):
    columns = None
    rows = []
    for index, values_row in enumerate(values, 1):
        source_rows = locations[index - 1] if locations else [index]
        if index > MAX_ROWS + 100:
            raise StatementError('Statement row budget exceeded')
        normalized = [HEADERS.get(str(value or '').strip().lower()) for value in values_row]
        if 'date' in normalized and ('amount' in normalized or 'debit' in normalized or 'credit' in normalized):
            if len([column for column in normalized if column]) != len(set(column for column in normalized if column)):
                raise StatementError('Ambiguous duplicate mapped columns')
            columns = normalized
            continue
        if not columns:
            continue
        if not any(value not in ('', None) for value in values_row):
            continue
        record = {column: values_row[i] if i < len(values_row) else None for i, column in enumerate(columns) if column}
        text = ' '.join(str(value or '') for value in values_row)
        if re.search(r'\b(SALDO AWAL|SALDO AKHIR|MUTASI CR|MUTASI DB|CATATAN)\b', text, re.I) and not record.get('date'):
            continue
        if not record.get('date') and rows and record.get('description') and all(not record.get(key) for key in ('amount', 'debit', 'credit', 'balance')):
            rows[-1]['description'] = str(rows[-1].get('description') or '') + '\n' + str(record['description'])
            rows[-1]['source_rows'].extend(source_rows)
            continue
        rows.append({**record, 'page': page, 'source_rows': source_rows, 'ocr': False})
    return rows


def csv_rows(content):
    try:
        text = content.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise StatementError('Use UTF-8 CSV; review the source encoding') from None
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=',;\t')
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    values = []; locations = []; previous_line = 0
    for row in reader:
        values.append(row); locations.append(list(range(previous_line + 1, reader.line_num + 1))); previous_line = reader.line_num
        if len(values) > MAX_ROWS + 100:
            raise StatementError('CSV row budget exceeded')
    return _table_rows(values, locations=locations), text


def xlsx_rows(content):
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            members = archive.infolist()
            if len(members) > 300 or sum(member.file_size for member in members) > 30 * 1024 * 1024:
                raise StatementError('Expanded workbook budget exceeded')
            if any('vbaproject' in member.filename.lower() or 'externallink' in member.filename.lower() for member in members):
                raise StatementError('Macros and external workbook links are not supported')
    except zipfile.BadZipFile:
        raise StatementError('Invalid XLSX workbook') from None
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(content), read_only=True, data_only=False, keep_links=False)
    try:
        visible = [sheet for sheet in book if sheet.sheet_state == 'visible']
        if len(visible) != 1:
            raise StatementError('Select a workbook containing one visible statement sheet')
        sheet = visible[0]
        if sheet.max_row > MAX_ROWS + 100 or sheet.max_column > 30:
            raise StatementError('Workbook dimensions exceed the reviewed budget')
        values = []
        for row in sheet.iter_rows():
            if any(cell.data_type == 'f' for cell in row):
                raise StatementError('Formula cells require conversion to verified statement values')
            values.append([cell.value for cell in row])
        return _table_rows(values), '\n'.join(' '.join(str(value or '') for value in row) for row in values)
    finally:
        book.close()


def text_rows(text, page=1, ocr=False, confidence=None):
    records = []
    # Directions come only from a direction column/printed marker or explicitly reviewed unmarked-credit policy.
    # Never derive them from the transfer description.
    numeric = r'-?[\d.,]+(?:\s*(?:DB|CR))?'
    for index, line in enumerate(text.splitlines(), 1):
        if re.match(r'^\s*\d{1,2}/\d{1,2}(?:/\d{4})?\b', line):
            match = re.match(r'^\s*(\d{1,2}/\d{1,2}(?:/\d{4})?)\s+(.+?)\s+(' + numeric + r')(?:\s{2,}|\t|\s+)(-?[\d.,]+)\s*$', line)
            if not match:
                records.append({'date': line.split()[0], 'description': line, 'amount': None, 'page': page, 'source_rows': [index], 'ocr': ocr, 'ocr_confidence': confidence})
                continue
            raw_date, description, amount, balance = match.groups()
            # CBG is a distinct printed branch column, not part of the amount or identity.
            description = re.sub(r'\s+\d{4}\s*$', '', description)
            records.append({'date': raw_date, 'description': description, 'amount': amount, 'balance': balance,
                'page': page, 'source_rows': [index], 'ocr': ocr, 'ocr_confidence': confidence})
        elif records and line.strip() and not re.search(r'SALDO AWAL|SALDO AKHIR|MUTASI CR|MUTASI DB|CATATAN|TANGGAL|HALAMAN|REKENING|PERIODE', line, re.I):
            records[-1]['description'] += '\n' + line.strip(); records[-1]['source_rows'].append(index)
    return records


def pdf_rows(content):
    import pdfplumber
    rows = []; texts = []
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            if not 0 < len(pdf.pages) <= MAX_PAGES:
                raise StatementError('PDF page budget exceeded')
            for page_number, page in enumerate(pdf.pages, 1):
                if page.width * page.height > 2000000:
                    raise StatementError('PDF page geometry exceeds the reviewed budget')
                text = page.extract_text(layout=True) or ''
                if len(text.strip()) < 20:
                    text, confidence = ocr_page(content, page_number - 1)
                    rows.extend(text_rows(text, page_number, True, confidence))
                else:
                    tables = page.extract_tables()
                    parsed = [row for table in tables for row in _table_rows(table, page_number)]
                    rows.extend(parsed or text_rows(text, page_number))
                texts.append(text)
                if len(rows) > MAX_ROWS:
                    raise StatementError('Statement row budget exceeded')
    except StatementError:
        raise
    except Exception:
        raise StatementError('PDF could not be read. Supply an unlocked text PDF or review a printed scan.') from None
    return rows, '\n'.join(texts)


def ocr_page(content, page_index):
    import pypdfium2
    with tempfile.TemporaryDirectory(prefix='erb-bca-ocr-') as directory:
        document = pypdfium2.PdfDocument(content)
        try:
            page = document[page_index]
            if page.get_width() * page.get_height() * 9 > 20000000:
                raise StatementError('OCR pixel budget exceeded')
            image = page.render(scale=3).to_pil()
            file = Path(directory) / 'page.png'; image.save(file); file.chmod(0o600)
            result = subprocess.run(['tesseract', str(file), 'stdout', '-l', 'eng', '--psm', '6', 'tsv'],
                capture_output=True, timeout=20, check=True)
            if len(result.stdout) > 2 * 1024 * 1024:
                raise StatementError('OCR response budget exceeded')
            lines = {}; confidences = []
            for word in csv.DictReader(io.StringIO(result.stdout.decode()), delimiter='\t'):
                if not word.get('text', '').strip():
                    continue
                key = (word['block_num'], word['par_num'], word['line_num'])
                lines.setdefault(key, []).append(word['text']); confidences.append(float(word['conf']))
            return '\n'.join(' '.join(words) for words in lines.values()), min(confidences, default=0)
        except (subprocess.SubprocessError, OSError):
            raise StatementError('Local OCR is unavailable or exceeded its execution budget') from None
        finally:
            document.close()


def parse_statement(content, format, context):
    if not isinstance(content, bytes) or not content or len(content) > MAX_BYTES:
        raise StatementError('Statement file size must be between1byte and10MiB')
    if format not in ('csv', 'xlsx', 'pdf'):
        raise StatementError('Supported statement formats are CSV, XLSX and PDF')
    start = date.fromisoformat(context['period_start']); end = date.fromisoformat(context['period_end'])
    if start > end or (end - start).days > 366:
        raise StatementError('Select a valid statement period of at most366days')
    if context.get('currency') != 'IDR' or context.get('bank') != 'BCA' or not context.get('company') or not context.get('account'):
        raise StatementError('Select company, BCA account and IDR currency explicitly')
    locale = context.get('number_format'); opening = money(context.get('opening_balance'), locale); closing = money(context.get('closing_balance'), locale)
    if opening is None or closing is None:
        raise StatementError('Opening and closing balances are required')
    rows, source_text = {'csv': csv_rows, 'xlsx': xlsx_rows, 'pdf': pdf_rows}[format](content)
    if not rows or len(rows) > MAX_ROWS:
        raise StatementError('No supported statement rows were found, or the row budget was exceeded')
    source_hash = hashlib.sha256(content).hexdigest(); account_digits = re.sub(r'\D', '', context['account'])
    printed_accounts = re.findall(r'(?:NO\.?\s*REKENING|ACCOUNT(?:\s+NO)?)[\s:]+([\d -]{6,24})', source_text, re.I)
    issues = []
    if len(account_digits) < 6:
        issues.append('Selected bank account identity requires review')
    if printed_accounts and any(re.sub(r'\D', '', account) != account_digits for account in printed_accounts):
        issues.append('Printed statement account differs from the selected bank account')
    if not printed_accounts and not context.get('account_verified_from_source'):
        issues.append('Confirm the account identity against the private source file before importing')
    running = opening; normalized = []; totals = {'credit_minor': 0, 'debit_minor': 0}; last_date = None
    for index, raw in enumerate(rows, 1):
        original = dict(raw)
        row_identity = source_hash + ':' + str(raw['page']) + ':' + str(raw['source_rows'][0])
        corrections = context.get('corrections', {}).get(row_identity, {})
        if not isinstance(corrections, dict) or set(corrections) - {'date', 'description', 'amount', 'direction', 'debit', 'credit', 'balance', 'reference'}:
            raise StatementError('Only statement cells can be corrected; source identity and provenance are immutable')
        raw = {**raw, **corrections}
        errors = []; result = {'id': source_hash + ':' + str(raw['page']) + ':' + str(raw['source_rows'][0]),
            'source_hash': source_hash, 'page': raw['page'], 'source_rows': raw['source_rows'], 'raw': original,
            'corrected_fields': corrections,
            'description': str(raw.get('description') or '').strip(), 'reference': str(raw.get('reference') or '').strip(),
            'ocr': bool(raw.get('ocr')), 'ocr_confidence': raw.get('ocr_confidence'), 'requires_ocr_confirmation': bool(raw.get('ocr'))}
        try:
            result['date'] = statement_date(raw.get('date'), start, end)
            if last_date and result['date'] < last_date:
                raise StatementError('Transactions are not in statement date order')
            last_date = result['date']
            debit = money(raw.get('debit'), locale); credit = money(raw.get('credit'), locale)
            if debit is not None or credit is not None:
                if (debit or 0) < 0 or (credit or 0) < 0 or bool(debit) == bool(credit):
                    raise StatementError('Exactly one positive debit or credit is required')
                amount = credit or debit; direction = 'CR' if credit else 'DB'
            else:
                raw_amount = str(raw.get('amount') or '').strip(); match = re.search(r'\s*(DB|CR)\s*$', raw_amount, re.I)
                explicit = str(raw.get('direction') or '').strip().upper()
                direction = match.group(1).upper() if match else explicit
                if explicit and direction != explicit:
                    raise StatementError('Conflicting statement direction markers')
                if not direction and context.get('unmarked_amounts_are_credit') is True:
                    direction = 'CR'
                if direction not in ('DB', 'CR'):
                    raise StatementError('Printed debit/credit direction requires review')
                amount = money(raw_amount[:match.start()] if match else raw.get('amount'), locale)
                if amount is None or amount <= 0:
                    raise StatementError('A positive statement amount is required')
            if not result['description'] or len(result['description']) > 4000:
                raise StatementError('Transaction description is missing or too long')
            result.update(amount_minor=amount, direction=direction, signed_minor=amount if direction == 'CR' else -amount)
            running += result['signed_minor']; result['running_balance_minor'] = running
            printed = money(raw.get('balance'), locale)
            if printed is not None and printed != running:
                errors.append('Printed running balance differs from the reconstructed statement')
            totals['credit_minor' if direction == 'CR' else 'debit_minor'] += amount
        except (StatementError, ValueError, TypeError) as error:
            errors.append(str(error))
        result['errors'] = errors; result['valid'] = not errors
        normalized.append(result)
    if running != closing:
        issues.append('Opening balance plus credits minus debits does not equal the declared closing balance')
    summary_corrections = context.get('summary_corrections', {})
    if not isinstance(summary_corrections, dict) or set(summary_corrections) - {'SALDO AWAL', 'SALDO AKHIR', 'MUTASI CR', 'MUTASI DB'}:
        raise StatementError('Invalid printed summary corrections')
    printed_summary = {}
    for label, expected in [('SALDO AWAL', opening), ('SALDO AKHIR', closing), ('MUTASI CR', totals['credit_minor']), ('MUTASI DB', totals['debit_minor'])]:
        match = re.search(label + r'\s*[:=]?\s*(-?[\d.,]+)', source_text, re.I)
        if match:
            printed_summary[label] = match.group(1)
        checked = summary_corrections.get(label, match.group(1) if match else None)
        if checked is not None and money(checked, locale) != expected:
            issues.append('Printed ' + label + ' differs from the reviewed values')
    return {'version': '1.0.0', 'bank': 'BCA', 'company': context['company'], 'account': context['account'],
        'currency': 'IDR', 'number_format': locale, 'period_start': start.isoformat(), 'period_end': end.isoformat(),
        'source_sha256': source_hash, 'source_bytes': len(content), 'format': format, 'opening_minor': opening,
        'closing_minor': closing, 'calculated_closing_minor': running, 'totals': totals, 'rows': normalized,
        'printed_summary': printed_summary, 'summary_corrections': summary_corrections,
        'issues': issues, 'valid': not issues and all(row['valid'] for row in normalized),
        'ocr_review_required': any(row['ocr'] for row in normalized)}


def reviewed_selection(statement, selected_ids, confirmed_ocr_ids=()):
    if not statement['valid']:
        raise StatementError('Resolve statement/account/balance errors before selecting rows for import')
    if not selected_ids or len(selected_ids) > MAX_ROWS or len(set(selected_ids)) != len(selected_ids):
        raise StatementError('Select distinct source rows')
    by_id = {row['id']: row for row in statement['rows']}
    selected = []
    for identity in selected_ids:
        row = by_id.get(identity)
        if not row or not row['valid']:
            raise StatementError('Selected statement row is unavailable or invalid')
        if row['ocr'] and identity not in confirmed_ocr_ids:
            raise StatementError('Explicit human confirmation of every selected OCR row is required')
        selected.append(row)
    return selected
