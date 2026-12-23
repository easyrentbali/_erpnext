"""Maintained Client Script ownership and idempotent installation guards."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock
import unittest

SOURCE = Path(__file__).resolve().parents[2] / 'image/easyrent_multicompany/easyrent_multicompany/bca_install.py'


class FormInstall(unittest.TestCase):
    def fixture(self):
        native = MagicMock()
        native.throw.side_effect = ValueError('Maintained identity differs')
        tree = ast.parse(SOURCE.read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'install_form_script')
        namespace = {'frappe': native, 'Path': Path, '__file__': str(SOURCE)}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), 'exec'), namespace)
        return native, namespace['install_form_script']

    def test_new_script_uses_maintained_source_and_no_permission_override(self):
        native, install = self.fixture(); native.db.exists.return_value = False
        install()
        values = native.get_doc.call_args.args[0]
        self.assertEqual(values['dt'], 'ERB BCA Review')
        self.assertEqual(values['view'], 'Form')
        self.assertIn('Parse / validasi BCA', values['script'])
        native.get_doc.return_value.insert.assert_called_once_with()
        native.clear_cache.assert_called_once_with(doctype='ERB BCA Review')

    def test_unchanged_script_is_not_saved_and_changed_script_is_updated(self):
        native, install = self.fixture(); native.db.exists.return_value = True
        source = (SOURCE.parent / 'public/js/bca_review.js').read_text()
        for changed in (False, True):
            doc = MagicMock(); doc.dt = 'ERB BCA Review'; doc.view = 'Form'
            values = {'dt': doc.dt, 'view': doc.view, 'enabled': 1, 'script': 'old' if changed else source}
            doc.get.side_effect = values.get; native.get_doc.return_value = doc
            install()
            self.assertEqual(doc.save.call_count, int(changed))

    def test_foreign_script_collision_is_never_overwritten(self):
        native, install = self.fixture(); native.db.exists.return_value = True
        doc = MagicMock(); doc.dt = 'Other private workflow'; doc.view = 'Form'
        native.get_doc.return_value = doc
        with self.assertRaises(ValueError): install()
        doc.save.assert_not_called(); doc.update.assert_not_called()
