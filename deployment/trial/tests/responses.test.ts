import {test, expect} from 'bun:test';
import {createOpenAI} from '@ai-sdk/openai';

test('the installed SDK sends bounded synthetic requests to the Responses path', async () => {
  let calls = 0;
  const model = createOpenAI({baseURL: 'https://synthetic.invalid/v1', apiKey: 'synthetic-offline-only',
    fetch: async (url, init) => {
      calls++;
      expect(String(url)).toBe('https://synthetic.invalid/v1/responses');
      const body = JSON.parse(String(init?.body));
      expect(body.model).toBe('gpt-6-luna');
      expect(body.max_output_tokens).toBe(16);
      return new Response(JSON.stringify({id: 'resp_qa', object: 'response', created_at: 1,
        model: 'gpt-6-luna', status: 'completed',
        output: [{type: 'message', id: 'msg_qa', status: 'completed', role: 'assistant',
          content: [{type: 'output_text', text: 'Synthetic QA only', annotations: []}]}],
        usage: {input_tokens: 5, output_tokens: 2, total_tokens: 7,
          input_tokens_details: {cached_tokens: 0}, output_tokens_details: {reasoning_tokens: 0}}}),
        {headers: {'content-type': 'application/json'}});
    }}).responses('gpt-6-luna');
  const result = await model.doGenerate({prompt: [{role: 'user', content: [{type: 'text', text: 'Synthetic validation'}]}],
    maxOutputTokens: 16});
  expect(calls).toBe(1);
  expect(result.content.find(c => c.type === 'text')).toMatchObject({text: 'Synthetic QA only'});
});

test('provider errors remain failures and do not silently change model', async () => {
  let calls = 0;
  const model = createOpenAI({baseURL: 'https://synthetic.invalid/v1', apiKey: 'synthetic-offline-only',
    fetch: async () => { calls++; return new Response(JSON.stringify({error: {message: 'Synthetic denied', type: 'invalid_request_error'}}),
      {status: 403, headers: {'content-type': 'application/json'}}); }}).responses('gpt-6-luna');
  await expect(model.doGenerate({prompt: [{role: 'user', content: [{type: 'text', text: 'Synthetic validation'}]}],
    maxOutputTokens: 16})).rejects.toThrow();
  expect(calls).toBe(1);
});

test('the patched deployed runtime compiles without resolving external packages', async () => {
  const result = await Bun.build({entrypoints: ['/app/apps/api/src/modules/agents/core/runtime/index.ts'],
    target: 'bun', external: ['*']});
  expect(result.success).toBe(true);
  expect(result.outputs[0].size).toBeGreaterThan(0);
});
