import {test} from '@e2e-dev/web';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';

test('finance users discover accounting through native app and sidebar menus', async () => {
  const output = execFileSync('python3', [fileURLToPath(new URL('./navigation_hosted.py', import.meta.url))],
    {encoding: 'utf8', timeout: 300000});
  const receipt = JSON.parse(output.trim().split('\n').at(-1)!);
  assert.equal(receipt.passed, true);
  assert.ok(receipt.cases.length >= 14);
});
