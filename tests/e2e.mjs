/* node tests/e2e.mjs 组(1-16，不写就全跑) [截图文件夹] —— 真浏览器走一遍所有动作。十六组互不依赖，tests/run.sh 同时跑 */
import { boot, sleep } from './browser.mjs';
import { register } from './scenarios.mjs';
import { helpers } from './e2e-helpers.mjs';
import { reading } from './e2e-reading.mjs';
import { editing } from './e2e-editing.mjs';
import { exports } from './e2e-exports.mjs';
import { lookups } from './e2e-lookups.mjs';
import { labels } from './e2e-labels.mjs';
import { regressions } from './e2e-regressions.mjs';

const only = process.argv[2] || '';
const b = await boot({ shots: process.argv[3] });
let ok = 0, bad = 0;
function check(name, passed, details = '') {
  if (passed) ok++;
  else bad++;
  if (!passed || process.env.V) {
    const reason = typeof details === 'string' ? details : JSON.stringify(details);
    console.log((passed ? 'ok   ' : 'FAIL ') + name + (details === '' ? '' : '  → ' + reason));
  }
}

try {
  const { step, approveNew, approveLabel, verify } = register(only, b.shot, sleep, b.click, () => bad++);
  const context = { b, step, check, approveNew, approveLabel, ...helpers(b) };
  for (const run of [reading, editing, exports, lookups, labels, regressions]) {
    await run(context);
  }
  verify(ok);
  console.log(`${only ? '第 ' + only + ' 组：' : ''}${ok} 项通过，${bad} 项不对`);
  if (bad) process.exitCode = 1;
} finally {
  await b.end();
}
