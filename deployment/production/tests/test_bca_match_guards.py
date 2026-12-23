"""No browser or financial action before exact isolated accepted imports."""
from pathlib import Path
import json
import tempfile
from unittest.mock import patch
import unittest
import bca_match_hosted as matching


class MatchingTargetGuards(unittest.TestCase):
    def test_other_database_site_unpublished_or_unaccepted_imports_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            checkpoint = Path(directory) / 'checkpoint.json'; imports = Path(directory) / 'imports.json'
            good = {'stage': 'published', 'site': matching.bank.SITE, 'database': matching.bank.DATABASE}
            for change, accepted in [({'database': 'accounting_full_gdb_20261218'}, True),
                    ({'site': 'full-gdb-20261218'}, True), ({'stage': 'seeded'}, True), ({}, False)]:
                checkpoint.write_text(json.dumps({**good, **change}))
                imports.write_text(json.dumps({'passed': accepted, 'database': matching.bank.DATABASE}))
                with self.subTest(change=change, accepted=accepted), patch.object(matching.bank, 'CHECKPOINT', checkpoint), patch.object(matching.bank, 'RECEIPT', imports), patch.object(matching.bank, 'call') as browser:
                    with self.assertRaisesRegex(ValueError, 'Exact accepted isolated'):
                        matching.run()
                    browser.assert_not_called()
