import {test} from '@e2e-dev/web';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';

test('native ERP choices, keyboard and sidebar remain usable', async () => {
  const output = execFileSync('python3', [fileURLToPath(new URL('./focus_hosted.py', import.meta.url))],
    {encoding: 'utf8', timeout: 290000});
  const receipt = JSON.parse(output.trim().split('\n').at(-1)!);
  assert.equal(receipt.passed, true);
  assert.equal(receipt.financial_documents_saved, 0);
  assert.ok(receipt.cases.length >= 9);
});
