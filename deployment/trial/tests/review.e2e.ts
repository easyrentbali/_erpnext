import {test} from '@e2e-dev/web';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';

for (const [name,file] of [['native Indonesian labels','label_review_hosted.py'],['native accounting menus','navigation_hosted.py'],['offline intercompany demos','../feature-guides/demo_verify.py']]) {
  test(name, async () => {
    const output=execFileSync('python3',[fileURLToPath(new URL(file,import.meta.url))],{encoding:'utf8',timeout:290000});
    const result=JSON.parse(output.trim().split('\n').at(-1)!);
    assert.equal(result.passed,true);
  });
}
