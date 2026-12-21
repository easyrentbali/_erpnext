import {test} from '@e2e-dev/web';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';

test('native accounting trials preserve names, company scope, reports and planning readback', async () => {
  const output = execFileSync('python3', [fileURLToPath(new URL('./hosted_acceptance.py', import.meta.url)), '--leave-open'],
    {encoding: 'utf8', timeout: 240000});
  const receipt = JSON.parse(output.trim().split('\n').at(-1)!);
  assert.equal(receipt.passed, true, JSON.stringify(receipt.failures));
  assert.equal(receipt.cases, 8);
});
