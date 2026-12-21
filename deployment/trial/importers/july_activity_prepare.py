"""Prepare July activity only from one verified Zahir snapshot; perform no native writes."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
import os
from pathlib import Path
import tempfile

from financial_pilot_export import scalar

SOURCE_SHA = '7891b475853bfba86dad22e4f4d45fe2707e5301de8a9d6e0febe50bd90c966a'
CENT = Decimal('0.01')
RELATIONS = {'KASIN', 'KASOUT', 'BELI', 'ITEMBELI', 'G_JURNAL'}
CONTROL_TYPES = {'Receivable', 'Payable'}


def rounded(value):
    value = Decimal(str(value))
    if not value.is_finite():
        raise ValueError('Nonfinite amount')
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def load_source(source):
    manifest = json.loads((source / 'manifest.json').read_text())
    if manifest['source_sha256'] != SOURCE_SHA or manifest['field_errors']:
        raise ValueError('Require reviewed GDB snapshot without field errors')
    checksum, rows = hashlib.sha256(), defaultdict(list)
    with (source / 'records.jsonl').open('rb') as stream:
        for line in stream:
            checksum.update(line)
            row = json.loads(line)
            if row['source_relation'] in RELATIONS:
                payload = {key: scalar(row['payload'], key) for key in row['payload']}
                payload['source_key'] = row['source_key']
                rows[row['source_relation']].append(payload)
    if checksum.hexdigest() != manifest['records_sha256']:
        raise ValueError('Source records checksum mismatch')
    return rows, checksum.hexdigest()


def unique_index(rows, field):
    result = {}
    for row in rows:
        key = row[field]
        if key is None:
            continue
        if key in result:
            raise ValueError('Duplicate source identity: ' + field)
        result[key] = row
    return result


def journal_lines(journal, accounts, party_id):
    lines = []
    for line in journal['lines']:
        account = accounts[line['account_code']]
        money = line['financial']
        if line['currency_id'] != 'IDR' or Decimal(money['NILAIKURS']) != 1:
            raise ValueError('Unsupported currency or rate')
        debit, credit = Decimal(money['DEBIT']), Decimal(money['KREDIT'])
        if min(debit, credit) < 0 or debit and credit or not debit and not credit:
            raise ValueError('Require one positive financial side')
        if Decimal(money['DEBIT_A']) != debit or Decimal(money['KREDIT_A']) != credit:
            raise ValueError('Base and account amounts disagree')
        control = account['account_type'] in CONTROL_TYPES
        if control and not party_id:
            raise ValueError('Missing source control party')
        lines.append({'source_line_id': line['source_line_id'],
                      'account_code': line['account_code'],
                      'party_id': party_id if control else None,
                      'party_type': account['account_type'] if control else None,
                      'debit': str(rounded(debit)), 'credit': str(rounded(credit)),
                      'exact_source_debit': str(debit), 'exact_source_credit': str(credit)})
    if sum(Decimal(x['debit']) - Decimal(x['credit']) for x in lines) != 0:
        raise ValueError('Currency-rounded native journal does not balance')
    return lines


def bill_items(rows, lines):
    expected, actual = defaultdict(Decimal), defaultdict(Decimal)
    for line in lines:
        if line['party_type'] != 'Payable':
            expected[line['account_code']] += Decimal(line['debit']) - Decimal(line['credit'])
    items = []
    for row in rows:
        if row['KURS'] != 'IDR':
            raise ValueError('Unsupported item currency')
        for name in ['DISCOUNT', 'DISCOUNT2', 'DISCOUNT3', 'DISCOUNT4', 'DISCOUNT5',
                     'PAJAK', 'PAJAK2', 'PAJAK3', 'PAJAK4', 'PAJAK5']:
            if Decimal(row[name] or '0') != 0:
                raise ValueError('Unmapped item discount/tax')
        qty, rate = Decimal(row['JUMLAH']), Decimal(row['HARGA'])
        if qty <= 0 or rate < 0 or not qty.is_finite() or not rate.is_finite():
            raise ValueError('Invalid purchase item quantity/rate')
        amount = rounded(qty * rate)
        actual[row['KODE']] += amount
        items.append({'source_item_line_id': row['NOINDEX'], 'source_item_id': row['KODEBARANG'],
                      'source_unit_id': row['IDUNIT'], 'account_code': row['KODE'],
                      'description': row['DESKRIPSI'], 'quantity': str(qty),
                      'rate': str(rate), 'amount': str(amount)})
    if not items or dict(actual) != dict(expected):
        raise ValueError('Purchase item totals differ from currency-rounded source accounts')
    return items


def normalize(pilot, masters, source_rows, month='2026-07'):
    if pilot['source_sha256'] != SOURCE_SHA or masters['source_sha256'] != SOURCE_SHA:
        raise ValueError('Mixed source snapshot')
    if pilot['month'] != month:
        raise ValueError('Require July 2026')
    accounts = unique_index(masters['accounts'], 'code')
    parties = unique_index(masters['parties'], 'source_id')
    selected_headers = {row['source_header_id'] for row in pilot['journals']}
    indices = {name: unique_index([row for row in source_rows[name]
                                  if row['NOJURNAL'] in selected_headers], 'NOJURNAL')
               for name in ['KASIN', 'KASOUT', 'BELI']}
    headers = unique_index(source_rows['G_JURNAL'], 'NOINDEX')
    items = defaultdict(list)
    for row in source_rows['ITEMBELI']:
        items[row['INDEXJURNAL']].append(row)
    operations, rejected, seen = [], [], set()
    for journal in pilot['journals']:
        group = journal['source_group_label']
        if group == 'SJ':
            continue
        operation_id = journal['operation_id']
        expected_id = 'zahir:' + SOURCE_SHA + ':G_JURNAL:' + journal['source_header_id']
        if operation_id != expected_id or operation_id in seen:
            raise ValueError('Invalid or duplicate operation identity')
        seen.add(operation_id)
        try:
            if group not in {'PJ', 'CR', 'CD', 'GJ'} or (month is not None and not journal['date'].startswith(month+'-')):
                raise ValueError('Unsupported group/date')
            header = headers[journal['source_header_id']]
            if not str(header['TANGGAL']).startswith(journal['date'][:10]):
                raise ValueError('Header date mismatch')
            relation, field = {'PJ': ('BELI', 'IDPEMESAN'), 'CR': ('KASIN', 'IDPEMBAYAR'),
                               'CD': ('KASOUT', 'IDPENERIMA'), 'GJ': (None, None)}[group]
            document = indices[relation][journal['source_header_id']] if relation else None
            party_id = document[field] if document else None
            if party_id is not None and party_id not in parties:
                raise ValueError('Unknown actual source party')
            reference_parties = {r['party_id'] for r in journal['subsidiary_references'] if r['party_id']}
            if reference_parties - {party_id}:
                raise ValueError('Subsidiary/cash party disagreement')
            lines = journal_lines(journal, accounts, party_id)
            operation = {'operation_id': operation_id, 'source_header_id': journal['source_header_id'],
                         'date': journal['date'][:10], 'source_group': group,
                         'document_kind': 'purchase_bill' if group == 'PJ' else 'journal',
                         'source_number': header['NOJURNAL'], 'description': header['KETERANGAN'],
                         'source_document_id': document['NOINDEX'] if document else None,
                         'source_document_relation': relation, 'document_party_id': party_id,
                         'lines': lines, 'subsidiary_references': journal['subsidiary_references']}
            if group == 'PJ':
                if document['POSTED'] != 'T' or document['TUNAI'] != 'F':
                    raise ValueError('Unsupported purchase state')
                if any(l['party_type'] == 'Receivable' for l in lines):
                    raise ValueError('Unexpected purchase receivable')
                payables = [l for l in lines if l['party_type'] == 'Payable']
                if len(payables) != 1 or Decimal(payables[0]['debit']) != 0:
                    raise ValueError('Unsupported purchase payable lines')
                operation['items'] = bill_items(items[document['NOINDEX']], lines)
                operation['payable_account_code'] = payables[0]['account_code']
                operation['total'] = payables[0]['credit']
            operations.append(operation)
        except (KeyError, ValueError) as error:
            rejected.append({'operation_id': operation_id, 'source_header_id': journal['source_header_id'],
                             'reason': str(error)})
    return {'schema_version': 1, 'source_sha256': SOURCE_SHA, 'month': '2026-07',
            'scope': 'Monthly activity only; no historical openings or fabricated balancing entries',
            'native_currency': 'IDR', 'currency_precision': 2,
            'rounding_policy': 'ROUND_HALF_UP at IDR native currency cent precision; exact source debit/credit retained',
            'settlement_policy': 'Source subsidiary references retained. Journals do not claim native invoice allocation or opening balances.',
            'operations': operations, 'rejected': rejected,
            'counts': dict(Counter(x['source_group'] for x in operations))}


def write_private(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name + '.')
    try:
        with os.fdopen(descriptor, 'w') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(payload, stream, ensure_ascii=False)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    parser.add_argument('--pilot', required=True, type=Path)
    parser.add_argument('--masters', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    source_rows, records_sha = load_source(args.source)
    result = normalize(json.loads(args.pilot.read_text()), json.loads(args.masters.read_text()), source_rows)
    result['records_sha256'] = records_sha
    write_private(args.output, result)
    print(json.dumps({'counts': result['counts'], 'rejected': len(result['rejected']),
                      'output_sha256': hashlib.sha256(args.output.read_bytes()).hexdigest()}))
