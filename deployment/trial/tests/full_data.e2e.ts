import {test} from '@e2e-dev/web';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';

test('new GDB databases show real source records and deny Finance raw archives', async () => {
  const python = process.env.ACCOUNTING_PDF_PYTHON;
  assert.ok(python, 'Use the existing private PDF tool environment');
  const output = execFileSync(python, [fileURLToPath(new URL('./full_data_hosted.py', import.meta.url))],
    {encoding: 'utf8', timeout: 290000});
  const result = JSON.parse(output.trim().split('\n').at(-1)!);
  assert.equal(result.passed, true);
  assert.equal(result.financial_writes, false);
  assert.ok(result.cases.length >= 10);
  assert.equal(result.new_database, 'accounting_full_gdb_20261218');
});
