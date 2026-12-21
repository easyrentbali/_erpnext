"""Unpublished images must remain usable when their mutable build tag moves."""
import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('pin_images',Path(__file__).resolve().parents[1]/'pin_images.py')
pin=importlib.util.module_from_spec(spec);spec.loader.exec_module(pin)

class ImagePinTests(unittest.TestCase):
    def test_local_build_uses_content_id_instead_of_unpublished_registry_alias(self):
        self.assertEqual(pin.immutable_reference({'Id':'sha256:old','RepoTags':['accounting-erpnext:trial'],
            'RepoDigests':['accounting-erpnext@sha256:old']}),'sha256:old')
        self.assertEqual(pin.immutable_reference({'Id':'sha256:new','RepoTags':[],
            'RepoDigests':['accounting-odoo@sha256:new']}),'sha256:new')

    def test_published_upstream_keeps_pullable_digest_and_untagged_falls_back_to_id(self):
        self.assertEqual(pin.immutable_reference({'Id':'sha256:config','RepoDigests':['postgres@sha256:manifest']}),'postgres@sha256:manifest')
        self.assertEqual(pin.immutable_reference({'Id':'sha256:orphan'}),'sha256:orphan')

if __name__=='__main__':unittest.main()
