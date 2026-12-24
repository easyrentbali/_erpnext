"""Accounting entry points preserve explicit preferences and native roles."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

SOURCE = Path(__file__).parents[1] / 'erpnext-app/easyrent_multicompany/navigation.py'


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.frappe = types.SimpleNamespace(session=types.SimpleNamespace(user='finance'),
            get_roles=Mock(return_value=['Accounts User']), get_all=Mock(return_value=[]),
            db=types.SimpleNamespace(set_value=Mock()), clear_cache=Mock(), get_doc=Mock())
        spec = importlib.util.spec_from_file_location('navigation_under_test', SOURCE)
        self.module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'frappe': self.frappe}):
            spec.loader.exec_module(self.module)

    def test_launcher_is_available_only_to_accounting_roles_or_administrator(self):
        for role in ['Accounts User', 'Accounts Manager', 'Auditor']:
            self.frappe.get_roles.return_value = [role]
            self.assertTrue(self.module.has_accounting_access())
        for role in ['Guest', 'Website User', 'Stock User', 'System Manager']:
            self.frappe.get_roles.return_value = [role]
            self.assertFalse(self.module.has_accounting_access())
        self.frappe.session.user = 'Administrator'
        self.assertTrue(self.module.has_accounting_access())

    def test_defaults_do_not_grant_roles_or_overwrite_preferences(self):
        self.frappe.get_all.return_value = [types.SimpleNamespace(name='finance', default_workspace=None, default_app=None),
            types.SimpleNamespace(name='custom', default_workspace='Assets', default_app='erpnext'),
            types.SimpleNamespace(name='stock', default_workspace=None, default_app=None)]
        self.frappe.get_roles.side_effect = lambda name: ['Stock User'] if name == 'stock' else ['Accounts User']
        self.module.setup_defaults()
        self.frappe.db.set_value.assert_called_once_with('User', 'finance',
            {'default_workspace': 'Accounting', 'default_app': 'easyrent_multicompany'}, update_modified=False)
        self.frappe.clear_cache.assert_called_once_with(user='finance')

    def test_each_empty_preference_is_filled_independently(self):
        self.frappe.get_all.return_value = [types.SimpleNamespace(name='Administrator', default_workspace='Build', default_app=None),
            types.SimpleNamespace(name='finance', default_workspace=None, default_app='erpnext')]
        self.module.setup_defaults()
        self.assertEqual(self.frappe.db.set_value.call_args_list[0].args[2], {'default_app': 'easyrent_multicompany'})
        self.assertEqual(self.frappe.db.set_value.call_args_list[1].args[2], {'default_workspace': 'Accounting'})

    def test_sidebar_uses_native_site_layer_without_mutating_app_sidebar(self):
        helper = Mock()
        native = types.SimpleNamespace(add_site_sidebar_item=helper)
        with patch.dict(sys.modules, {'frappe.desk.doctype.custom_sidebar.custom_sidebar': native}):
            self.module.setup_sidebar()
        self.assertTrue(all(call.args[0] == 'Accounts' for call in helper.call_args_list))
        targets = {call.args[1]['link_to'] for call in helper.call_args_list}
        self.assertTrue({'erb-company-accounting', 'Bank Transaction', 'Asset', 'Auto Repeat',
                         'Period Closing Voucher', 'Coretax XML Exporter'} <= targets)
        self.frappe.get_doc.assert_not_called()


if __name__ == '__main__':
    unittest.main()
