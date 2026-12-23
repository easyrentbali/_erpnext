"""Native permission delegation rejects other targets and broader rights."""
import ast
from pathlib import Path
from unittest.mock import MagicMock, patch
import sys
import unittest

SOURCE = Path(__file__).resolve().parents[1] / 'bca_finance_access.py'


class FinanceAccess(unittest.TestCase):
    def fixture(self):
        native = MagicMock()
        native.local.site = 'bca-qa-20261223-hosted'
        native.conf.db_name = 'accounting_bca_qa_20261223'
        native.conf.pause_scheduler = native.conf.mute_emails = 1
        native.session.user = 'Administrator'
        native.get_roles.return_value = ['Accounts User', 'Accounts Manager']
        native.db.exists.return_value = False
        native.db.get_value.side_effect = lambda dt, *args, **kwargs: 1 if dt == 'User' else None
        native.get_meta.return_value.permissions = []
        native.has_permission.return_value = True
        tree = ast.parse(SOURCE.read_text()); tree.body = [n for n in tree.body if not isinstance(n, ast.Import)]
        scope = {'frappe': native, '__file__': str(SOURCE)}
        exec(compile(tree, str(SOURCE), 'exec'), scope)
        return native, scope['grant_finance_importer']

    def test_wrong_target_caller_scheduler_and_mail_cannot_change_permissions(self):
        for obj, key, value in [('local', 'site', 'original-trial'), ('conf', 'db_name', 'live-other'),
                                ('session', 'user', 'finance'), ('conf', 'pause_scheduler', 0), ('conf', 'mute_emails', 0)]:
            native, grant = self.fixture(); setattr(getattr(native, obj), key, value)
            with self.subTest(key=key), self.assertRaises(ValueError): grant('finance')
            native.get_doc.assert_not_called()

    def test_only_enabled_existing_finance_managers_can_be_delegated(self):
        for user, roles, enabled in [('Guest', ['Accounts Manager'], 1), ('Administrator', ['Accounts Manager'], 1),
                ('finance', ['Accounts User'], 1), ('bot', ['Accounts Manager', 'ERB Sync Bot'], 1),
                ('admin', ['Accounts Manager', 'System Manager'], 1), ('disabled', ['Accounts Manager'], 0)]:
            native, grant = self.fixture(); native.get_roles.return_value = roles
            native.db.get_value.return_value = enabled; native.db.get_value.side_effect = None
            with self.subTest(user=user), self.assertRaises(ValueError): grant(user)
            native.get_doc.assert_not_called()

    def test_minimal_role_install_and_idempotent_membership(self):
        for assigned in (False, True):
            native, grant = self.fixture()
            if assigned: native.get_roles.return_value += ['ERB Bank Statement Importer']
            permissions = MagicMock()
            with patch.dict(sys.modules, {'frappe.permissions': permissions}):
                result = grant('finance')
            self.assertEqual(result['rights'], ['read', 'write', 'create'])
            self.assertFalse(result['system_manager_granted'])
            calls = permissions.update_permission_property.call_args_list
            self.assertEqual({call.args[3] for call in calls if call.args[4] and call.args[0] == 'Bank Statement Import'}, {'read', 'write', 'create'})
            self.assertEqual({call.args[3] for call in calls if call.args[4] and call.args[0] == 'Bank Reconciliation Tool'}, {'read', 'write'})
            self.assertTrue({'email', 'print', 'export', 'delete', 'share'}.issubset({call.args[3] for call in calls if not call.args[4]}))
            self.assertEqual(native.get_doc.return_value.append.call_count, 0 if assigned else 1)
            native.set_user.assert_any_call('Administrator')

    def test_existing_broad_rights_or_missing_native_bank_rights_fail(self):
        for broad in (True, False):
            native, grant = self.fixture()
            if broad:
                native.db.get_value.side_effect = lambda dt, *a, **kw: 1 if dt == 'User' else {'name': 'existing', 'delete': 1}
            else: native.has_permission.side_effect = lambda dt, right: dt != 'Bank Transaction'
            with patch.dict(sys.modules, {'frappe.permissions': MagicMock()}), self.assertRaises(ValueError): grant('finance')
            if not broad: native.set_user.assert_any_call('Administrator')

    def test_existing_minimal_grant_is_preserved_and_importer_permission_is_checked(self):
        native, grant = self.fixture(); native.db.exists.return_value = True
        native.db.get_value.side_effect = lambda dt, *a, **kw: 1 if dt == 'User' else {'name': 'minimal', 'read': 1}
        native.has_permission.return_value = False
        permissions = MagicMock()
        with patch.dict(sys.modules, {'frappe.permissions': permissions}), self.assertRaisesRegex(ValueError, 'importer permission'):
            grant('finance')
        permissions.add_permission.assert_not_called()
        native.set_user.assert_any_call('Administrator')

    def test_unrelated_native_permission_mutation_is_rejected_before_assignment(self):
        native, grant = self.fixture()
        row = MagicMock(); row.role = 'System Manager'; row.permlevel = row.if_owner = 0
        row.get.return_value = 1
        native.get_meta.side_effect = [MagicMock(permissions=[row]), MagicMock(permissions=[])]
        with patch.dict(sys.modules, {'frappe.permissions': MagicMock()}), self.assertRaisesRegex(ValueError, 'Unrelated'):
            grant('finance')
        native.get_doc.return_value.append.assert_not_called()
