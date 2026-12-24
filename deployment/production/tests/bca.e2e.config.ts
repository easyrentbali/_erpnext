import type { E2EConfig } from 'e2e';
import { web } from '@e2e-dev/web';

export default {
  tests: ['bca.acceptance.e2e.ts'], output: '.e2e/bca-qa-20261223', workers: 1,
  retries: 0, cache: 'off', timeout: 600_000,
  targets: [{ name: 'erpnext-isolated-bca', engine: web(),
    app: { url: 'https://bca-qa-erpnext.intra.easyrentbali.com' } }],
} satisfies E2EConfig;
