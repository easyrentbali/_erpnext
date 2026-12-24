import {test} from '@e2e-dev/web';
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';

test('Indonesian is the native default and users can choose English', async () => {
  const output=execFileSync('python3',[fileURLToPath(new URL('./language_hosted.py',import.meta.url))],
    {encoding:'utf8',timeout:290000});
  const result=JSON.parse(output.trim().split('\n').at(-1)!);
  assert.equal(result.passed,true);
  assert.ok(result.cases.length>=8);
  assert.equal(result.financial_writes,false);
});
