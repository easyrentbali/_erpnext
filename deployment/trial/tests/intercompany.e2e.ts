import {test} from '@e2e-dev/web';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';

test('one Finance invoice entry creates a linked draft in the other company', async () => {
  const output = execFileSync('python3', [fileURLToPath(new URL('./intercompany_hosted.py', import.meta.url))],
    {encoding: 'utf8', timeout: 290000});
  const result = JSON.parse(output.trim().split('\n').at(-1)!);
  assert.equal(result.passed, true);
  assert.equal(result.apps.erpnext.passed, true);
  assert.equal(result.apps.odoo.passed, true);
});
