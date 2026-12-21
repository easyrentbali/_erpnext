import type {E2EConfig} from 'e2e';
import {web} from '@e2e-dev/web';

const endpoint = new URL(process.env.ACCOUNTING_ERP_CDP!);
if (endpoint.protocol !== 'http:' || endpoint.hostname !== '127.0.0.1' || !endpoint.port || endpoint.pathname !== '/') {
  throw new Error('The task-owned agent-browser loopback CDP endpoint is required');
}
export default {
  tests: [process.env.ACCOUNTING_FULL_DATA_ONLY === '1' ? 'full_data.e2e.ts' :
    process.env.ACCOUNTING_REVIEW_ONLY === '1' ? 'review.e2e.ts' :
    process.env.ACCOUNTING_LANGUAGE_ONLY === '1' ? 'language.e2e.ts' :
    process.env.ACCOUNTING_INTERCOMPANY_ONLY === '1' ? 'intercompany.e2e.ts' :
    process.env.ACCOUNTING_FOCUS_ONLY === '1' ? 'focus.e2e.ts' :
    process.env.ACCOUNTING_NAVIGATION_ONLY === '1' ? 'navigation.e2e.ts' : 'acceptance.e2e.ts'],
  output: '.e2e/accounting-trials',
  workers: 1, retries: 0, cache: 'off', timeout: 300000,
  targets: [{name: 'accounting-trial-browser', engine: web({connect: {cdpEndpoint: () => endpoint.origin}}),
    app: {url: 'https://erpnext-trial.easyrentbali.com', environment: 'staging'}}],
} satisfies E2EConfig;
