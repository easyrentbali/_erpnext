import type {E2EConfig} from 'e2e';
import {web} from '@e2e-dev/web';
const endpoint = new URL(process.env.ACCOUNTING_ERP_CDP!);
if (endpoint.protocol !== 'http:' || endpoint.hostname !== '127.0.0.1' || !endpoint.port || endpoint.pathname !== '/') throw new Error('Use the owned browser loopback CDP endpoint');
export default {
  tests:['acceptance.e2e.ts'],output:'.e2e/accounting-zeabur',workers:1,retries:0,cache:'off',timeout:300000,
  targets:[{name:'accounting-zeabur-browser',engine:web({connect:{cdpEndpoint:()=>endpoint.origin}}),app:{url:'https://erpnext.intra.easyrentbali.com',environment:'production'}}]
} satisfies E2EConfig;
