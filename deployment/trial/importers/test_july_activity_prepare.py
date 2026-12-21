import copy
import unittest
from july_activity_prepare import SOURCE_SHA, normalize, rounded


def fixture():
    journal = {'operation_id': 'zahir:' + SOURCE_SHA + ':G_JURNAL:7', 'source_header_id': '7',
               'source_group_label': 'PJ', 'date': '2026-07-03T00:00:00', 'subsidiary_references': [],
               'lines': []}
    for ident, account, debit, credit in [('1', 'expense', '10', '0'), ('2', 'payable', '0', '10')]:
        journal['lines'].append({'source_line_id': ident, 'account_code': account, 'currency_id': 'IDR',
                                 'financial': {'DEBIT': debit, 'DEBIT_A': debit, 'KREDIT': credit,
                                               'KREDIT_A': credit, 'NILAIKURS': '1'}})
    pilot = {'source_sha256': SOURCE_SHA, 'month': '2026-07', 'journals': [journal]}
    masters = {'source_sha256': SOURCE_SHA, 'accounts': [{'code': 'expense', 'account_type': ''},
                                                       {'code': 'payable', 'account_type': 'Payable'}],
               'parties': [{'source_id': 'supplier'}]}
    rows = {'KASIN': [], 'KASOUT': [], 'BELI': [{'NOJURNAL': '7', 'NOINDEX': '9',
            'IDPEMESAN': 'supplier', 'POSTED': 'T', 'TUNAI': 'F'}],
            'G_JURNAL': [{'NOINDEX': '7', 'TANGGAL': '2026-07-03T00:00:00',
                         'NOJURNAL': 'source-ref', 'KETERANGAN': 'source description'}],
            'ITEMBELI': [{'INDEXJURNAL': '9', 'NOINDEX': '1', 'KURS': 'IDR', 'JUMLAH': '2',
                         'HARGA': '5', 'KODE': 'expense', 'KODEBARANG': 'item',
                         'IDUNIT': 'unit', 'DESKRIPSI': 'actual source line'}]}
    for field in ['DISCOUNT', 'DISCOUNT2', 'DISCOUNT3', 'DISCOUNT4', 'DISCOUNT5',
                  'PAJAK', 'PAJAK2', 'PAJAK3', 'PAJAK4', 'PAJAK5']:
        rows['ITEMBELI'][0][field] = '0'
    return pilot, masters, rows


class ActivityPreparationTests(unittest.TestCase):
    def test_real_supplier_and_exact_account_effects(self):
        result = normalize(*fixture())
        self.assertEqual(result['counts'], {'PJ': 1})
        op = result['operations'][0]
        self.assertEqual(op['document_party_id'], 'supplier')
        self.assertIsNone(op['lines'][0]['party_id'])
        self.assertEqual(op['lines'][1]['party_id'], 'supplier')
        self.assertEqual(op['items'][0]['quantity'], '2')
        self.assertEqual(op['total'], '10.00')

    def test_mixed_snapshot_and_month_fail(self):
        for field, value in [('source_sha256', 'f' * 64), ('month', '2026-08')]:
            pilot, masters, rows = fixture()
            pilot[field] = value
            with self.assertRaises(ValueError):
                normalize(pilot, masters, rows)

    def test_duplicate_operation_fails_before_output(self):
        pilot, masters, rows = fixture()
        pilot['journals'].append(copy.deepcopy(pilot['journals'][0]))
        with self.assertRaises(ValueError):
            normalize(pilot, masters, rows)

    def test_subsidiary_party_disagreement_rejected(self):
        pilot, masters, rows = fixture()
        pilot['journals'][0]['subsidiary_references'] = [{'party_id': 'another'}]
        result = normalize(pilot, masters, rows)
        self.assertEqual(result['operations'], [])
        self.assertIn('party disagreement', result['rejected'][0]['reason'])

    def test_missing_party_not_invented(self):
        pilot, masters, rows = fixture()
        masters['parties'] = []
        result = normalize(pilot, masters, rows)
        self.assertEqual(result['operations'], [])
        self.assertIn('Unknown actual source party', result['rejected'][0]['reason'])

    def test_tax_and_item_account_mismatch_rejected(self):
        for field, value in [('PAJAK', '10'), ('KODE', 'other-account')]:
            pilot, masters, rows = fixture()
            rows['ITEMBELI'][0][field] = value
            self.assertEqual(normalize(pilot, masters, rows)['operations'], [])

    def test_foreign_and_two_sided_lines_rejected(self):
        for kind in ['currency', 'two-sided']:
            pilot, masters, rows = fixture()
            line = pilot['journals'][0]['lines'][0]
            if kind == 'currency':
                line['currency_id'] = 'USD'
            else:
                line['financial']['KREDIT'] = '1'
            self.assertEqual(normalize(pilot, masters, rows)['operations'], [])

    def test_currency_rounding_preserves_source_without_plug(self):
        pilot, masters, rows = fixture()
        for line in pilot['journals'][0]['lines']:
            field = 'DEBIT' if line['account_code'] == 'expense' else 'KREDIT'
            line['financial'][field] = line['financial'][field + '_A'] = '9.999999999'
        rows['ITEMBELI'][0]['HARGA'] = '4.999999999'
        result = normalize(pilot, masters, rows)
        self.assertEqual(result['rejected'], [])
        self.assertEqual(result['operations'][0]['lines'][0]['exact_source_debit'], '9.999999999')
        self.assertEqual(result['operations'][0]['lines'][0]['debit'], '10.00')
        self.assertEqual(rounded('10.005'), rounded('10.01'))

    def test_general_journal_requires_no_cash_party(self):
        pilot, masters, rows = fixture()
        pilot['journals'][0]['source_group_label'] = 'GJ'
        masters['accounts'][1]['account_type'] = ''
        result = normalize(pilot, masters, rows)
        self.assertEqual(result['operations'][0]['document_kind'], 'journal')
        self.assertTrue(all(line['party_id'] is None for line in result['operations'][0]['lines']))

    def test_unrelated_duplicate_legacy_stubs_are_outside_month(self):
        pilot, masters, rows = fixture()
        rows['BELI'].extend([{'NOJURNAL': '99'}, {'NOJURNAL': '99'}])
        result = normalize(pilot, masters, rows)
        self.assertEqual(result['counts'], {'PJ': 1})
        rows['BELI'].append(copy.deepcopy(rows['BELI'][0]))
        with self.assertRaises(ValueError):
            normalize(pilot, masters, rows)


if __name__ == '__main__':
    unittest.main()
