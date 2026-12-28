/* 一个名字只能在指定组实际执行一次。 */
const GROUP = { render: 1, formula: 1, card: 1, hover: 1, folds: 1, suggest: 2, labels: 2, edit: 2, image: 3, search: 3, lost: 3, ime: 3, add: 4, off: 4, look: 4, review: 5, tabs: 5, crowd: 6, wide: 6, outline: 7, plain: 7, marks: 8, notes: 8, modes: 8, again: 9, orphan: 9, reading: 9, small: 9, back: 10, keep: 10, cards2: 10, plain2: 10, restore: 11, stay: 11, moved: 12, kept: 12, unsure: 12, update: 12, export: 13, exportsafe: 13, columns: 13, print: 13, lookup: 14, lookmany: 14, lookrow: 14, tags: 14, lookplain: 14 };
Object.assign(GROUP, { counts: 15, pin: 15, reviewbar: 15, reviewkeys: 15, reviewask: 15, reviewrows: 15 });      /* 第 15 组：数标签、过标签（在文件最后） */
Object.assign(GROUP, { reviewfrom: 16, reviewback: 16, reviewguard: 16, reviewodd: 16 });      /* 第 16 组：过标签的边角——从哪里开始、回到定过的、别处刚改过、看不见的不定、各种写法的表格 */
Object.assign(GROUP, { imekeys: 3, exportlate: 13, hostileid: 13, tagkept: 14, lookspace: 14, filternew: 15, reviewfit: 16, late: 16, reviewdraft: 16 });      /* 1.3 发布前审查查出来的问题（在文件最后） */
export function register(only, shot, sleep, click, fail) {
const executed = new Set();
const step = async (n, f) => {
  if (!Object.hasOwn(GROUP, n)) { fail(); console.log("未登记场景", n); return; }
  if (only && String(GROUP[n]) !== only) return;
  if (executed.has(n)) { fail(); console.log("重复场景", n); return; }
  executed.add(n); try { await f(); } catch (e) { fail(); console.log('CRASH ' + n + '  ' + (e.message || e)); await shot('crash-' + n); } };
const approveNew = async () => {
  await click('.proposal[data-proposal] > summary');
  await click('.proposal[data-proposal] button.approve');
  await sleep(350);
};
function verify(ok) {
for (const [name, group] of Object.entries(GROUP)) {
  if ((!only || String(group) === only) && !executed.has(name)) { fail(); console.log("漏跑", name); }
}
if (!ok || !executed.size) fail();
}
async function approveLabel(b) {
  const before = b.read();
  await click('#rv .rva button','接受');
  if (before !== b.read() || !await b.ev("!!document.querySelector('#rv .rva details.compare[open]')")) {
    throw Error('第一次点接受应先展示差异并保持正文原样');
  }
  await click('#rv .rva button','看过了，接受');
}
return {step, approveNew, approveLabel, verify};
}
