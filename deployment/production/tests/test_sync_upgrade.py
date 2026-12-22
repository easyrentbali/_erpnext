"""Recovery/admission guards for the additive native module upgrade."""
import copy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sync_upgrade import validate_source, upgrade_checkpoint

class UpgradeGuards(unittest.TestCase):
    def test_new_operation_never_reuses_an_old_upgrade_checkpoint(self):
        old = upgrade_checkpoint('odoo', '20261223')
        current = upgrade_checkpoint('odoo', '20261223-review-2')
        self.assertEqual(old.name, 'sync-upgrade-20261223-odoo.private.json')
        self.assertNotEqual(old, current)
        for value in ['../20261223', 'bad/name', 'short', 'upperCASE', '20261223\n']:
            with self.assertRaises(ValueError): upgrade_checkpoint('odoo', value)
    def fixture(self):
        image={'image':'ghcr.io/easyrentbali/odoo@sha256:'+'a'*64}
        backup={'created_at':datetime.now(timezone.utc).isoformat(),'complete':True,'applications_resumed':True,
            'databases':{str(i):{'scratch_restore_verified':True}for i in range(4)},
            'archives':{str(i):{'scratch_restore_verified':True}for i in range(2)}}
        return image,backup
    def test_requires_exact_native_target_and_immutable_digest(self):
        image,backup=self.fixture();self.assertEqual(validate_source('odoo',image,backup),image['image'])
        for app,value in [('erpnext',image['image']),('other',image['image']),('odoo','ghcr.io/easyrentbali/odoo:latest'),('odoo','ghcr.io/easyrentbali/odoo@sha256:wrong')]:
            with self.assertRaises(ValueError):validate_source(app,{'image':value},backup)
    def test_requires_complete_fresh_matched_and_restored_recovery_point(self):
        image,backup=self.fixture()
        for key,value in [('complete',False),('applications_resumed',False),('created_at',(datetime.now(timezone.utc)-timedelta(hours=3)).isoformat())]:
            bad=copy.deepcopy(backup);bad[key]=value
            with self.assertRaises(ValueError):validate_source('odoo',image,bad)
        for part in ['databases','archives']:
            bad=copy.deepcopy(backup);bad[part].pop('0')
            with self.assertRaises(ValueError):validate_source('odoo',image,bad)
            bad=copy.deepcopy(backup);bad[part]['0']['scratch_restore_verified']=False
            with self.assertRaises(ValueError):validate_source('odoo',image,bad)
if __name__=='__main__':unittest.main()
