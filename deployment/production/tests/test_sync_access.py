import ast
import copy
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sync_access import target_image, ODOO, ERP


class SyncAccessTests(unittest.TestCase):
    def test_native_programs_parse_without_execution(self):
        ast.parse(ODOO)
        ast.parse(ERP)

    def test_exact_ready_backend_required(self):
        deployment = {'spec': {'template': {'spec': {'containers': [
            {'name': 'backend', 'image': 'pinned'}, {'name': 'frontend', 'image': 'different'}]}}},
            'status': {'readyReplicas': 1}}
        self.assertEqual(target_image('erpnext', deployment, 'pinned'), 'backend')
        for change in ('wrong_image', 'not_ready', 'missing_backend', 'ambiguous_backend'):
            current = copy.deepcopy(deployment)
            if change == 'wrong_image':
                current['spec']['template']['spec']['containers'][0]['image'] = 'changed'
            elif change == 'not_ready':
                current['status']['readyReplicas'] = 0
            elif change == 'missing_backend':
                current['spec']['template']['spec']['containers'].pop(0)
            else:
                current['spec']['template']['spec']['containers'].append({'name': 'backend', 'image': 'pinned'})
            with self.subTest(change=change), self.assertRaises(ValueError):
                target_image('erpnext', current, 'pinned')

    def test_odoo_container_is_not_frontend(self):
        deployment = {'spec': {'template': {'spec': {'containers': [
            {'name': 'odoo', 'image': 'pinned'}, {'name': 'frontend', 'image': 'nginx'}]}}},
            'status': {'readyReplicas': 1}}
        self.assertEqual(target_image('odoo', deployment, 'pinned'), 'odoo')


if __name__ == '__main__':
    unittest.main()
