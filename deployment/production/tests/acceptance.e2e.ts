import {test} from '@e2e-dev/web';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
test('Zeabur accounting keeps both datasets, native Finance permissions and real source records', async () => {
  const python = process.env.ACCOUNTING_PDF_PYTHON;
  assert.ok(python);
  const out = execFileSync(python, [fileURLToPath(new URL('./hosted.py', import.meta.url))], {encoding:'utf8',timeout:290000});
  const result = JSON.parse(out.trim().split('\n').at(-1)!);
  assert.equal(result.passed,true);
  assert.equal(result.financial_writes,false);
  assert.ok(result.cases.length >= 12);
});
