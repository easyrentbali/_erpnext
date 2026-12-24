"""Bound admission to active pods on each exact accounting node."""
from pathlib import Path
import sys
import unittest
from urllib.parse import parse_qs, urlsplit
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from admission import active_node_pods

class AdmissionScope(unittest.TestCase):
    def test_field_selector_preserves_all_active_node_reservations(self):
        class Cluster:
            def list(self, path):
                parsed = urlsplit(path)
                assert parsed.path == '/api/v1/pods'
                fields = parse_qs(parsed.query)['fieldSelector'][0].split(',')
                assert set(fields) == {'spec.nodeName=hostdzire-worker-3', 'status.phase!=Failed', 'status.phase!=Succeeded'}
                return [{'metadata': {'namespace': 'unrelated'}, 'status': {'phase': 'Pending'}}]
        self.assertEqual(active_node_pods(Cluster(), 'hostdzire-worker-3')[0]['metadata']['namespace'], 'unrelated')
