import { test } from '@e2e-dev/web';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert/strict';

test('isolated Finance BCA imports retain exact rows and reuse the existing receipt without duplicate payments', async () => {
  const python = process.env.ACCOUNTING_PDF_PYTHON;
  assert.ok(python, 'Use the existing private PDF-tool Python environment');
  for (const script of ['bca_hosted.py', 'bca_match_hosted.py']) {
    const result = execFileSync(python, [fileURLToPath(new URL('./' + script, import.meta.url))], {
      encoding: 'utf8', timeout: 290_000,
    });
    assert.match(result, /Isolated ERPNext|ERPNext isolated/);
  }
});
