"""Empty native link representations must not weaken provenance controls."""
import ast
from pathlib import Path
import unittest
from datetime import date

SOURCE = Path(__file__).resolve().parents[2] / 'image/easyrent_multicompany/easyrent_multicompany/bca_statement.py'
tree = ast.parse(SOURCE.read_text())
node = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'same_source_cell')
scope = {}
exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), 'exec'), scope)
same = scope['same_source_cell']


class SourceCellGuards(unittest.TestCase):
    def test_json_date_matches_database_date_without_accepting_a_changed_day(self):
        self.assertTrue(same('Date', '2026-12-01', date(2026, 12, 1)))
        self.assertFalse(same('Date', '2026-12-02', date(2026, 12, 1)))
        self.assertFalse(same('Date', '', date(2026, 12, 1)))

    def test_empty_text_and_links_preserve_the_same_unassigned_value(self):
        for fieldtype in ['Data', 'Link', 'Small Text', 'Text', 'Long Text', 'Code', 'Select']:
            for current, original in [(None, ''), ('', None), ('', ''), (None, None)]:
                with self.subTest(fieldtype=fieldtype, current=current):
                    self.assertTrue(same(fieldtype, current, original))

    def test_amount_date_provenance_and_nonempty_link_changes_remain_blocked(self):
        for fieldtype, current, original in [('Currency', None, 0), ('Int', '', 0), ('Link', 'new-bank-row', None),
                ('Data', 'source-2', 'source-1'), ('Date', '2026-12-02', '2026-12-01'), ('Small Text', 'changed', ''), ('Data', 0, '')]:
            with self.subTest(fieldtype=fieldtype): self.assertFalse(same(fieldtype, current, original))
        self.assertTrue(same('Currency', 1000000.0, 1000000))
