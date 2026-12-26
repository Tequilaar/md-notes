/* node tests/e2e.mjs 组(1-16，不写就全跑) [截图文件夹] —— 真浏览器走一遍所有动作。十六组互不依赖，tests/run.sh 同时跑 */
import { boot, sleep, ROOT } from './browser.mjs'; import fs from 'node:fs'; import { execFileSync, spawn } from 'node:child_process';
const only = process.argv[2] || '', b = await boot({ shots: process.argv[3] }), { ev, click, select, type, key, shot } = b;
let ok = 0, bad = 0;
const check = (n, c, x = '') => { c ? ok++ : bad++; if (!c || process.env.V) console.log((c ? 'ok   ' : 'FAIL ') + n + (x !== '' ? '  → ' + (typeof x === 'string' ? x : JSON.stringify(x)) : '')); };
const GROUP = { render: 1, formula: 1, card: 1, hover: 1, folds: 1, suggest: 2, labels: 2, edit: 2, image: 3, search: 3, lost: 3, ime: 3, add: 4, off: 4, look: 4, review: 5, tabs: 5, crowd: 6, wide: 6, outline: 7, plain: 7, marks: 8, notes: 8, modes: 8, again: 9, orphan: 9, reading: 9, small: 9, back: 10, keep: 10, cards2: 10, plain2: 10, restore: 11, stay: 11, moved: 12, kept: 12, unsure: 12, update: 12, export: 13, exportsafe: 13, columns: 13, print: 13, lookup: 14, lookmany: 14, lookrow: 14, tags: 14, lookplain: 14 };
Object.assign(GROUP, { counts: 15, pin: 15, reviewbar: 15, reviewkeys: 15, reviewask: 15, reviewrows: 15 });      /* 第 15 组：数标签、过标签（在文件最后） */
Object.assign(GROUP, { reviewfrom: 16, reviewback: 16, reviewguard: 16, reviewodd: 16 });      /* 第 16 组：过标签的边角——从哪里开始、回到定过的、别处刚改过、看不见的不定、各种写法的表格 */
Object.assign(GROUP, { imekeys: 3, exportlate: 13, hostileid: 13, tagkept: 14, lookspace: 14, filternew: 15, reviewfit: 16, late: 16, reviewdraft: 16 });      /* 1.3 发布前审查查出来的问题（在文件最后） */
const step = async (n, f) => { if (only && String(GROUP[n]) !== only) return; try { await f(); } catch (e) { bad++; console.log('CRASH ' + n + '  ' + (e.message || e)); await shot('crash-' + n); } };
const editing = async on => { if (await ev(`document.body.classList.contains('editing')`) !== on) await click('.edb'); await sleep(150); };
const CMD = 4, cards = () => ev(`[...document.querySelectorAll('.card')].filter(e=>getComputedStyle(e).visibility!=='hidden'&&e.offsetHeight).length`);
const overlap = `(()=>{const c=[...document.querySelectorAll('.card')].filter(e=>e.offsetHeight&&getComputedStyle(e).visibility!=='hidden').map(e=>e.getBoundingClientRect()).sort((a,b)=>a.top-b.top);for(let i=1;i<c.length;i++)if(c[i].top<c[i-1].bottom-.5)return i;return 0})()`;
const bandH = `[...document.querySelectorAll('#bands i')].map(e=>Math.round(e.getBoundingClientRect().height*10)/10)`;
const text = s => ev(`document.querySelector(${JSON.stringify(s)})?.innerText||''`);
const cli = (a, i) => { try { return b.cli(a, i); } catch (e) { return 'ERR ' + e.stderr; } };
const orig = b.read(), last = async () => (await b.doc()).comments.at(-1);

await step('render', async () => {
  check('公式都画出来了', await ev(`document.querySelectorAll('#doc .katex').length`) >= 12 && await ev(`document.querySelectorAll('#doc .bad').length`) === 0);
  let w = 0; for (let i = 0; i < 200 && !(w > 50); i++) { await sleep(200); w = await ev(`document.querySelector('figure.tikz img')?.naturalWidth`); } check('LaTeX 图画出来了', w > 50, w);
  check('例题一开始是收起的', await ev(`document.querySelector('.exb').hidden`)); check('没有批注时不在旁边生成文件', fs.readdirSync(b.course).length === 1, fs.readdirSync(b.course));
});
await step('formula', async () => {
  const s = await select('[data-k="L-02"] .mb', '∧'); check('能只选公式里的一个 ∧', s === '∧', s);
  await click('#pop button', '批注'); await type('为什么是 ∧'); await key('Enter', CMD);
  const c = await last(); check('批注落在 \\land 上', c && c.anchor.quote === '\\land' && c.pos.st === 'ok', c && c.anchor);
  const t = await select('[data-k="L-02"] .mb', '¬', 'B'); await click('#pop button', '批注'); await type('左边整个'); await key('Enter', CMD);
  check('选公式的一截', (await last()).anchor.quote === '\\neg(A\\Rightarrow B', [t, (await last()).anchor.quote]);
  await select('[data-k="L-02"] li', '第一步', 'x'); await click('#pop button', '批注'); await type('文字加整条公式'); await key('Enter', CMD);
  check('文字和公式一起选', (await last()).anchor.quote === '第一步 $\\neg\\forall x$', (await last()).anchor.quote);
  await select('[data-k="L-02"] blockquote', 'a'); await click('#pop button', '批注'); await type('分数'); await key('Enter', CMD);
  check('分数只能整条选', (await last()).anchor.quote === '$P(x)=\\frac{a+b}{c}$', (await last()).anchor.quote);
  await select('[data-k="L-01"] table', '蕴含'); await click('#pop button', '批注'); await type('表格里'); await key('Enter', CMD);
  await select('[data-k="L-02"] .bd', '「不是所有」', '最外面'); await click('#pop button', '批注'); await type('带 ¬ 的一行'); await key('Enter', CMD);
  await select('[data-k="L-02"] .bd', '步骤', '谓词'); await click('#pop button', '批注'); await type('跨两行'); await key('Enter', CMD);
  await sleep(300); const h = await ev(bandH), plain = h.filter(x => x === Math.min(...h));
  check('底色高低一致（只有分数那行更高）', h.length >= 7 && h.length - plain.length <= 1, h);
  check('卡片不重叠', await ev(overlap) === 0); check('每张卡有一条线', await ev(`document.querySelectorAll('#wires path').length`) === 7, await ev(`document.querySelectorAll('#wires path').length`)); await shot('b1-many', true);
  check('正文一个字没动', b.read() === orig);
});
await step('card', async () => {
  const at = async () => ev(`(()=>{const c=[...document.querySelectorAll('.card')].find(c=>c.innerText.includes('表格里'));const r=c.getBoundingClientRect();return{x:r.left+80,y:r.top+30,on:c.classList.contains('on')}})()`);
  let p = await at(); await b.at(p.x, p.y); await sleep(250); check('点卡片就选中它', (await at()).on); check('线变成蓝色实线', await ev(`document.querySelectorAll('#wires path.on').length`) === 1); check('选中后不重叠', await ev(overlap) === 0);
  await click('.card.on textarea'); await type('懂了'); await b.at(20, 700); await sleep(400);
  check('点别处自动保存回复', (await b.doc()).comments.some(c => c.replies.some(r => r.text === '懂了')));
  const q = await ev(`(()=>{const r=[...document.querySelectorAll('#bands i')][0].getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()`); await b.at(q.x, q.y); check('点正文里的底色，对应的卡片亮起来', await ev(`document.querySelectorAll('.card.on').length`) === 1);
  await select('[data-k="L-01"] .bd', '用这张表'); await click('#pop button', '批注'); await b.at(20, 700); await sleep(300); check('空批注点别处就收走', !(await b.doc()).comments.some(c => c.anchor.quote === '用这张表') && !await ev(`[...document.querySelectorAll('.card')].some(c=>c.innerText.includes('新批注'))`));
  check('写给自己看的批注没有 ✓', await ev(`![...document.querySelectorAll('.card.com button')].some(e=>e.textContent==='✓')`)); { const f = new URL(b.url).searchParams.get('f'), id = (await b.doc()).comments.find(c => c.text === '表格里').id; await b.api('/api/ask', { f, to: id, ask: true }); await sleep(2600); }
  const n = await cards(); await click('.card button', '✓'); await sleep(200); check('✓ 之后收起来', await cards() === n - 1); await click('#toast button', '撤销'); await sleep(250); check('撤销后回来', await cards() === n);
});
await step('hover', async () => {
  await b.at(20, 700); await sleep(200);
  const tops = () => ev(`[...document.querySelectorAll('.card')].map(c=>c.style.top).join()`), t0 = await tops();
  const c = await ev(`(()=>{const c=[...document.querySelectorAll('.card')].find(c=>c.innerText.includes('分数'));const r=c.getBoundingClientRect();return{x:r.left+60,y:r.top+r.height/2,id:[...__mdnote.cards].find(x=>x[1].el===c)[0]}})()`);
  const st = () => ev(`({hot:[...document.querySelectorAll('#wires path.hot')].map(p=>p.dataset.c).join(),band:document.querySelectorAll('#bands i.hot').length,card:document.querySelectorAll('.card.hot').length,last:document.querySelector('#wires').lastElementChild?.dataset.c})`);
  await b.move(c.x, c.y); await sleep(120); let s = await st(); check('停在右边批注上：只有它的线亮，画在最上面', s.hot === c.id && s.band >= 1 && s.card === 1 && s.last === c.id, s); check('别的线变淡', await ev(`[...document.querySelectorAll('#wires path:not(.hot):not(.on)')].every(p=>getComputedStyle(p).opacity<.5)`)); check('悬停不挪动卡片', await tops() === t0); await shot('b10-hover');
  const q = await ev(`(()=>{const r=document.querySelector('#bands i[data-c="${c.id}"]').getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()`);
  await b.move(20, 400); await sleep(80); check('移开就恢复', (await st()).hot === ''); await b.move(q.x, q.y); await sleep(120); s = await st(); check('停在左边正文的底色上：同一条线亮', s.hot === c.id && s.card === 1, s); await b.move(20, 400);
});
await step('folds', async () => {
  await click('[data-k="L-02"] .exh'); check('例题展开，解答仍收起', await ev(`!document.querySelector('.exb').hidden&&document.querySelector('[data-k="L-02e1/解答"] .in').hidden`));
  await click('[data-k="L-02e1/解答"] .fold'); await select('[data-k="L-02e1/解答"] .bd', '∧'); await click('#pop button', '批注'); await type('∃ 配 ∧'); await key('Enter', CMD);
  await click('[data-k="L-02e1/解答"] .fold'); check('收起解答后标出有几条批注', (await text('[data-k="L-02e1/解答"] .cnt')).includes('批注 1'), await text('[data-k="L-02e1/解答"] .hd'));
  await click('[data-k="L-02"] .exh'); check('收起例题后标在例题上', (await text('[data-k="L-02"] .exh')).includes('批注 1'), await text('[data-k="L-02"] .exh'));
  await click('[data-k="L-02"] .exh'); check('再展开时解答还是收起的', await ev(`document.querySelector('[data-k="L-02e1/解答"] .in').hidden`)); await click('[data-k="L-02"] .exh');
});
await step('suggest', async () => {
  const f = b.file, r = cli(['suggest', '--by', 'codex', f, 'L-02', '--why', '原句没说怎么变'], '<<<<<<< 原文\n每个量词都要变。\n=======\n¬ 每跨过一个量词，$\\forall$ 和 $\\exists$ 互换。\n>>>>>>> 改成\n');
  check('AI 提建议', r.includes('已提出'), r); check('提建议不动正文', b.read() === orig); await b.move(30, 500); await sleep(2600);
  check('页面自己出现建议：旧字划掉、新字在旁边', await ev(`document.querySelectorAll('#bands i.cut').length`) === 1 && (await text('#doc ins')).includes('每跨过一个量词'), await text('#doc ins')); await click('#live button', '待我看'); await sleep(400); await shot('b2-suggest');
  await click('.card.sug button', '接受'); await sleep(400); const t = orig.replace('每个量词都要变。', '¬ 每跨过一个量词，$\\forall$ 和 $\\exists$ 互换。'); check('接受后只改了这一句', b.read() === t);
  check('别的批注都还在原处', (await b.doc()).comments.every(c => c.pos.st === 'ok'), (await b.doc()).comments.map(c => c.pos.st)); await click('#live button', '撤销'); await sleep(400); check('撤销后一字不差', b.read() === orig); check('建议又回来了', (await b.doc()).suggestions.length === 1);
  await click('.card.sug button', '退回'); await type('太长了'); await click('.card.sug .act button', '退回'); await sleep(400); check('退回带着原因给 AI', cli(['todo', f]).includes('太长了')); check('退回后正文没动', b.read() === orig);
  cli(['label', '--by', 'claude', f, 'L-01', '必抄', '--row', '否定蕴含', '--why', '常用']); cli(['label', '--by', 'claude', f, 'L-02', '必抄', '--why', '主线']); await b.move(30, 500); await sleep(2600); check('标签建议显示成 可删 → 必抄', (await text('#side')).replace(/\s+/g, ' ').includes('可删 → 必抄') || (await text('#side')).includes('可删\n → 必抄'), (await text('#side')).slice(-300)); await shot('b3-labels', true);
  const q = await ev(`JSON.stringify([document.querySelectorAll('#doc ins').length,[...document.querySelectorAll('.chip.ask')].map(b=>b.closest('tr')?b.closest('tr').innerText.split(/\\s/)[0]:b.closest('.pt').dataset.k)])`); check('标签建议标在对的标签上，不往正文里插字', q === '[0,["否定蕴含","L-02"]]', q);
  const wire = await ev(`(()=>{const s=__mdnote.S.doc.suggestions.find(s=>s.unit==='L-01'),c=__mdnote.cards.get(s.id),b=document.querySelector('tr .chip.ask').getBoundingClientRect(),o=document.querySelector('#doc').offsetParent.getBoundingClientRect();return [Math.round(c.box.x+o.left-b.right),Math.round(c.box.y+o.top-b.bottom)]})()`); check('连线从那一行的标签出发', Math.abs(wire[0]) < 3 && Math.abs(wire[1]) < 3, wire);
  while ((await b.doc()).suggestions.length) { await click('.card.sug button.main'); await sleep(450); }
  check('接受后标签写进文件', b.read().includes('| D(2) | 必抄 |') && b.read().includes('往里推\n标签：必抄\n'));
});
await step('labels', async () => {
  await click('[data-k="L-03"] .chip'); await click('.menu button', '必抄'); await sleep(350); check('点标签直接改', b.read().includes('### L-03 画图的例子\n标签：必抄'));
  await click('[data-k="L-01"] tr:nth-child(2) .chip'); await click('.menu button', '可删'); await sleep(350); check('公式表一行单独改', b.read().includes('F(2) | 可删 |'));
  await click('.seg button', '可删'); check('只看可删：剩一行', await ev(`[...document.querySelectorAll('tr[data-lab]')].filter(e=>e.offsetHeight).length`) === 1); await shot('b4-filter');
  await click('.seg button', '必抄'); check('必抄视图不显示例题', await ev(`[...document.querySelectorAll('.exs')].every(e=>!e.offsetHeight)`)); await click('[data-k="L-03"] .chip'); await click('.menu button', '待定'); await sleep(350); check('筛选时改了标签：先变灰，不突然消失', await ev(`document.querySelector('[data-k="L-03"]').classList.contains('stale')&&document.querySelector('[data-k="L-03"]').offsetHeight>0`)); await click('.seg button', '全部');
});
await step('edit', async () => {
  await b.write(orig); await click('.seg button', '全部'); await sleep(2700); const pend = await ev(`document.querySelectorAll('.card.pend').length`); check('别的程序直接改了文件：先问我', pend === 3, pend); check('页面仍是我认可的版本', (await text('[data-k="L-02"] .hd')).includes('必抄')); await shot('b5-pending', true); await click('#notice button', '改动全部保留'); await sleep(500); check('保留后不再问', (await b.doc()).pending.length === 0 && b.read() === orig);
  await b.write(orig.replace('用这张表', '用下面这张表')); await b.move(30, 500); await sleep(2700); await click('.card.pend button', '恢复原来的'); await sleep(400); check('恢复原来的', b.read() === orig);
  check('编辑关着时没有编辑按钮', await ev(`!document.querySelector('[data-k="L-02"] > .hd .tools .e').offsetParent`)); await editing(true); await click('[data-k="L-02"] > .hd .tools button', '编辑'); check('编辑框里是这一段的原文', await ev(`document.activeElement.value.startsWith('### L-02')&&!document.activeElement.value.includes('L-02e1')`)); await ev(`(()=>{const t=document.activeElement;t.value=t.value.replace('先把','第一步先把');t.dispatchEvent(new Event('input'))})()`); await sleep(500); await shot('b6-edit'); check('下面有预览', (await text('.ed .pv')).includes('第一步先把'));
  await b.go(b.url); await sleep(1200); check('没保存就刷新：字还在', await ev(`document.querySelector('.ed textarea')?.value.includes('第一步先把')`)); await ev(`document.querySelector('.ed textarea').focus()`); await key('Enter', CMD); await sleep(300); check('⌘Enter 保存，只改了这里', b.read() === orig.replace('先把', '第一步先把'), b.read().length - orig.length);
  check('批注跟着走', (await b.doc()).comments.every(c => c.pos.st === 'ok' || c.pos.st === 'changed'), (await b.doc()).comments.map(c => c.pos.st)); await click('#live button', '撤销'); await sleep(300); check('撤销编辑', b.read() === orig);
  await click('[data-k="L-03"] > .hd .tools button', '编辑'); await ev(`(()=>{const t=document.activeElement;t.value=t.value.replace('tikz','tikz\\nx');t.dispatchEvent(new Event('input'))})()`); await b.write(orig.replace('$A_1$', '$A_2$')); await click('.ed button', '保存'); for (let i = 0; i < 40 && !(await text('.ed .msg')); i++) await sleep(150); check('同一段刚被别处改过：不覆盖，两份都给看', b.read().includes('A_2') && !!(await text('.ed .msg')) , await text('.ed')); await click('.ed button', '取消'); await b.write(orig); await sleep(2600);
});
await step('image', async () => {
  await editing(true);
  await select('[data-k="L-02"] .bd', '变量前面'); await b.paste(); let c = await ev(`document.activeElement.value`); check('选中字再贴图：直接开一条带图的批注', /^!\[\]\(images\/IMG-/.test(c), c); await type('我手写的'); await key('Enter', CMD); await sleep(400); check('图存在 MD 旁边', fs.readdirSync(b.course + '/images').length === 1); check('卡片里看得到图', await ev(`[...document.querySelectorAll('.card .tx img')].some(i=>i.naturalWidth>0)`));
  const p = await ev(`(()=>{const e=document.querySelector('[data-k="L-01"] .bd p');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return{x:r.left+300,y:r.top+8}})()`); await b.at(p.x, p.y); await ev('document.activeElement.blur()'); await b.paste(); await sleep(500); check('点一下正文再贴图：放在那一段后面', /用这张表。\n\n!\[\]\(images\/IMG-[\w-]+\.png\)\n\n\| 名称/.test(b.read())); await sleep(300); await shot('b7-image', true); await click('#toast button', '撤销'); await sleep(400); check('撤销贴图', b.read() === orig);
  await click('[data-k="L-02"] .exh'); const q = await ev(`(()=>{const e=document.querySelector('[data-k="L-02e2"] .bd p');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return{x:r.left+300,y:r.top+8}})()`); await b.at(q.x, q.y); await b.paste(); await sleep(500); check('在例题里贴图：进「我的做法」', /写成 FOL。\n\n##### 我的做法\n\n!\[\]\(images\/IMG-[\w-]+\.png\)\n\n##### 解答/.test(b.read()), b.read().slice(-900, -500)); await click('#toast button', '撤销'); await sleep(400);
  await b.go(b.url); await sleep(600); await editing(true); await b.paste(); check('没点过哪里：图先拿着，点一下再放', await ev(`!document.querySelector('#tray').hidden`)); await click('#tray button', '不放了'); check('正文没动', b.read() === orig);
});
await step('search', async () => {
  const find = async q => { await click('#bar input'); await ev(`(()=>{const i=document.querySelector('#bar input');i.value='';})()`); await type(q); return ev(`[...document.querySelectorAll('.menu button')].map(b=>b.innerText.replace(/\\s+/g,' '))`); };
  let r = await find('¬∀x'); check('用符号找公式', r.some(x => x.includes('L-01')), r); check('解答里的内容不提前露出来', r.some(x => x.includes('在解答里')) && !r.some(x => x.includes('S(x)')), r); r = await find('机器人'); await key('Enter'); await sleep(300); check('跳过去并展开', await ev(`!document.querySelector('.exb').hidden`)); r = await find('手写的'); check('批注也能找', r.some(x => x.startsWith('批注')), r); await key('Escape');
  await click('#bar input'); r = await ev(`document.querySelectorAll('.menu button').length`); check('不输入字就是目录', r >= 6, r); await key('Escape');
});
await step('add', async () => {
  await editing(true);
  await click('[data-k="Test Cheat Sheet/L · Logic"] > .hd .tools button', '＋条目'); await type('新条目'); await click('.ed textarea'); await type('内容 $x$'); await click('.ed button', '加进去'); await sleep(500); check('页面里加条目', b.read().includes('### L-04 新条目\n标签：待定\n\n内容 $x$'));
  cli(['example', '--by', 'codex', b.file, 'L-01', '--title', '例'], '题目 $y$\n--- 解答 ---\n答案'); await b.move(30, 500); await sleep(2700); check('AI 加例题：直接进来，标「新」', b.read().includes('#### L-01e1 例\n\n题目 $y$\n\n##### 解答\n\n答案') && (await ev(`!!document.querySelector('[data-k="L-01e1"] .new')`)));
  await click('[data-k="L-01"] > .in .exh'); await b.ev(`document.querySelector('[data-k="L-01e1"]').scrollIntoView({block:'center'})`); await click('[data-k="L-01e1"] > .hd .tools button', '⋯'); await click('.menu button', '删除这一段'); await sleep(400); check('删除连同解答', !b.read().includes('答案')); await click('#toast button', '撤销'); await sleep(400); check('撤销删除', b.read().includes('答案'));
});
await step('lost', async () => {
  const id = (await b.doc()).comments.find(c => c.anchor.quote === '变量前面').id; await click('.card', '我'); await b.write(b.read().replace('不能写在变量前面', '')); await b.move(30, 500); await sleep(2700); await click('.card.pend button', '保留新的'); await sleep(400);
  check('原文删掉了：批注还在，说明找不到', (await text('#side')).includes('重新选位置'), (await b.doc()).comments.find(c => c.id === id).pos); await click('.card button', '重新选位置'); await select('[data-k="L-02"] .bd', '贴着谓词'); await click('#pop button', '连到这里'); await sleep(400); check('重新连上', (await b.doc()).comments.find(c => c.id === id).pos.st === 'ok');
});
await step('ime', async () => {
  await select('[data-k="L-02"] .bd', '拆蕴含'); await click('#pop button', '批注'); await b.send('Input.imeSetComposition', { text: 'zhe li', selectionStart: 6, selectionEnd: 6 }); cli(['add', '--by', 'claude', b.file, 'P', '--title', '边打字边来的'], '正文'); await sleep(2700); check('拼音没打完时页面不动', await ev(`document.activeElement.value`) === 'zhe li'); await b.send('Input.insertText', { text: '这里' }); await sleep(100); check('拼音能正常上屏', await ev(`document.activeElement.value`) === '这里', await ev(`document.activeElement.value`)); await key('Enter', CMD); await sleep(500); check('保存后新内容也来了', b.read().includes('边打字边来的') || (await sleep(2500), b.read().includes('边打字边来的')));
});
await step('off', async () => {
  await select('[data-k="P-01"]', '贝叶斯'); await click('#pop button', '批注'); await type('服务停了也不丢'); cli(['stop']); await sleep(2600); check('服务停了有提示', (await text('#notice')).includes('服务停了')); await key('Enter', CMD); await sleep(300); check('写的字还在', await ev(`[...document.querySelectorAll('.card textarea')].some(t=>t.value==='服务停了也不丢')`)); cli(['open', '--no-browser', b.file]); await sleep(2600); check('恢复后提示消失', !(await text('#notice')).includes('服务停了')); await ev(`[...document.querySelectorAll('.card textarea')].find(t=>t.value==='服务停了也不丢').focus()`); await key('Enter', CMD); await sleep(500); check('旧页面接着能存', (await b.doc()).comments.some(c => c.text === '服务停了也不丢'));
});
await step('look', async () => {
  await select('[data-k="L-02"] .bd', '量词都要变'); await click('#pop button', '批注'); await type('看样子用'); await key('Enter', CMD);
  check('没有找不到位置的字', await ev(`document.querySelectorAll('.nopos').length`) === 0); await b.dark(false); await sleep(300); await shot('b8-light', true); await b.size(820); await sleep(400); check('窄窗口不左右滚动', await ev('document.documentElement.scrollWidth<=innerWidth')); await ev(`__mdnote.reveal('L-02')`); await sleep(200); const q = await ev(`(()=>{const r=[...document.querySelectorAll('#bands i')].map(e=>e.getBoundingClientRect()).find(r=>r.top>80&&r.top<700);return{x:r.left+r.width/2,y:r.top+r.height/2}})()`); await b.at(q.x, q.y); await sleep(200); check('窄窗口：批注在下面', await cards() === 1); await shot('b9-narrow'); await b.size(390, 800); await sleep(300); check('手机宽度不左右滚动', await ev('document.documentElement.scrollWidth<=innerWidth'), await ev('document.documentElement.scrollWidth')); await b.size(1240);
  const e = b.errs.filter(x => !/409|ERR_CONNECTION_(REFUSED|RESET)|422/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));      // 这一组故意停过服务：正在路上的请求报的是 RESET，停了以后的报 REFUSED
});
/* 2026-12-24 四位审查者找到的页面问题 */
const band0 = id => ev(`(()=>{const r=[...document.querySelectorAll('#bands i')].filter(i=>!${JSON.stringify(id || '')}||i.dataset.c===${JSON.stringify(id || '')}).map(e=>e.getBoundingClientRect());return r.map(r=>[Math.round(r.left),Math.round(r.right),Math.round(r.top)])})()`);
const open = () => ev(`[...document.querySelectorAll('.card textarea')].map(t=>t.value)`);
await step('review', async () => {
  const body = orig.replace('用这张表。', () => '用这张表。\n\n$$\nU(s)=R(s)+\\gamma\\max_a\\sum_{s\'}P(s\'\\mid s,a)U(s\')\n$$\n\n看 [这个链接](https://example.com/a) 的字。');
  await b.write(body); await sleep(2600); await click('#notice button', '改动全部保留'); await sleep(400);
  await select('[data-k="L-01"] .mb', '∑'); await click('#pop button', '批注'); await type('求和'); await key('Enter', CMD); let c = await last(); check('单独成行的公式：选 ∑ 就是 \\sum', c.anchor.quote === '\\sum', c.anchor);
  cli(['suggest', '--by', 'codex', b.file, 'L-02', '--why', '补充'], '<<<<<<< 原文\n不能写在变量前面。\n=======\n不能写在变量前面。这里再多写一些字，看看底色会不会跑过来，还有很多很多别的字。\n>>>>>>> 改成'); await b.move(30, 500); await sleep(2600);
  await select('[data-k="L-02"] .bd', '不是所有'); await click('#pop button', '批注'); await type('只标这四个字'); await key('Enter', CMD); c = await last(); let r = await band0(c.id); check('有建议时，批注的底色只在自己的字上', r.length === 1 && r[0][1] - r[0][0] < 80, r);
  cli(['suggest', '--by', 'codex', b.file, 'L-02', '--why', '换符号'], '<<<<<<< 原文\nA\\land\\neg\n=======\nA\\,\\lor\\,\\neg\n>>>>>>> 改成'); await b.move(30, 500); await sleep(2600); check('公式里改一小截：卡片上画整条公式', await ev(`[...document.querySelectorAll('.card.sug')].some(c=>c.innerText.includes('换符号')&&c.querySelectorAll('.katex').length===2&&!c.innerText.includes('\\\\'))`), await text('.card.sug'));
  cli(['suggest', '--by', 'codex', b.file, 'L-02', '--why', '说明标签'], '<<<<<<< 原文\n步骤：先翻量词\n=======\n只抄「标签：必抄」的。步骤：先翻量词\n>>>>>>> 改成'); cli(['suggest', '--by', 'codex', b.file, 'L-03', '--delete', '--why', '用不上']);
  cli(['reply', '--by', 'codex', b.file, c.id], '画一下：\n\n```tikz\n\\draw (0,0)--(1,1);\n```'); await b.move(30, 500); await sleep(2600);
  check('正文里提到「标签：」不当成改标签', await ev(`[...document.querySelectorAll('.card.sug')].some(c=>c.innerText.includes('建议修改：说明标签'))`)); check('删除建议写明删什么', (await text('#side')).includes('建议删掉整段「L-03」'));
  let w = 0; for (let i = 0; i < 40 && !(w > 5); i++) { await sleep(200); w = await ev(`document.querySelector('.card figure.tikz img')?.naturalWidth`); } check('卡片里的图画得出来', w > 5, w); await shot('b11-review', true);
  await click('.card.sug button', '退回'); await type('为什么'); await click('.card.sug .act button', '退回'); await sleep(400); const s = (cli(['todo', b.file]).match(/被退回的建议 (s-\S+?)（/) || [])[1]; cli(['reply', '--by', 'codex', b.file, s], '因为讲义这样写'); await b.move(30, 500); await sleep(2600); check('退回后 AI 的回答看得到', (await text('#side')).includes('因为讲义这样写')); await click('.card button', '知道了'); await sleep(400); check('点知道了就收走', !(await text('#side')).includes('因为讲义这样写'));
  const g = await ev(`(()=>{const e=document.querySelector('#doc figure.tikz img');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()`); await b.at(g.x, g.y); await sleep(250); check('点图片，批注按钮留着', await ev(`!document.querySelector('#pop').hidden`)); await click('#pop button', '批注'); await type('这张图'); await key('Enter', CMD); check('批注连着整张图', (await last()).anchor.quote.startsWith('```tikz'));
  check('从链接的字开始也能选', (await select('[data-k="L-01"] .bd', '个链接', '的字')).startsWith('个链接')); await click('#pop button', '批注'); await type('链接'); await key('Enter', CMD); check('选到的就是这几个字', (await last()).anchor.view === '个链接 的字', (await last()).anchor);
});
await step('tabs', async () => {
  await b.write(orig); await sleep(300); await b.go(b.url); await sleep(600); if (await ev(`!!document.querySelector('#notice button')`)) { await click('#notice button', '改动全部保留'); await sleep(300); }
  await select('[data-k="L-02"] .bd', '每个量词'); await click('#pop button', '批注'); await type('甲窗口写了很久'); await sleep(1300);
  await b.api('/api/drafts', { f: new URL(b.url).searchParams.get('f'), set: { 'new:c-20261224-aaaaaa': { t: Date.now() + 5, v: { unit: 'L-02', text: '乙窗口随手一条', at: Date.now() } } } }); await b.go(b.url); await sleep(700); let o = await open(); check('两个窗口的草稿都在', o.includes('甲窗口写了很久') && o.includes('乙窗口随手一条'), o);
  while (await ev(`!!document.querySelector('.card.new')`)) { await ev(`[...document.querySelectorAll('.card.new textarea')][0].focus()`); await click('.card.new button', '放弃'); await sleep(200); }
  await select('[data-k="L-02"] .bd', '往里推'); await click('#pop button', '批注'); await type('正文里的往里推'); await sleep(1200); await b.write(orig.replace('再往里推。', '再向内。')); await b.go(b.url); await sleep(600); await click('.card.pend button', '保留新的'); await sleep(400); check('原来的字没了：草稿不跳到标题里同样的字上', (await text('.card.new')).includes('重新选位置'), await text('.card.new')); await ev(`document.querySelector('.card.new textarea').focus()`); await click('.card.new button', '放弃'); await b.write(orig); await b.move(30, 500); await sleep(2700); await click('.card.pend button', '保留新的'); await sleep(300);
  await select('[data-k="L-02"] .bd', '最外面'); await click('#pop button', '批注'); await type('选中这条再贴图'); await key('Enter', CMD); const q = (await band0((await last()).id))[0]; await b.at((q[0] + q[1]) / 2, q[2] + 8); await b.paste(); check('选中一条批注再贴图：进它的回复框，不进正文', b.read() === orig && (await open()).some(x => x.startsWith('![](images/')), await open()); await b.at(20, 700); await sleep(500);
  await ev(`__mdnote.S.move=null`); const ps = await ev(`(()=>{const e=document.querySelector('[data-k="L-02"] .bd p'),w=document.createTreeWalker(e,4).nextNode(),r=document.createRange();r.setStart(w,0);r.setEnd(w,1);const q=r.getBoundingClientRect(),d=document.querySelector('#doc').getBoundingClientRect();return{a:{x:q.left+1,y:q.top+8},b:{x:d.right+60,y:q.top+8}}})()`); await b.drag(ps.a, ps.b); await sleep(100); const n = await ev(`getSelection().toString().length`); check('拖过纸的右边：只选到这一行末尾，按钮还在', n > 20 && n < 60 && await ev(`!document.querySelector('#pop').hidden`), n);
  check('控制台没有报错', b.errs.filter(x => !/409|422|ERR_/.test(x)).length === 0, b.errs.slice(0, 3));
});
await step('crowd', async () => {
  const f = new URL(b.url).searchParams.get('f'), p = (await b.doc()).parts.find(p => p.key === 'L-01'), i = p.raw.indexOf('看到「不是所有」'); for (let n = 0; n < 15; n++) await b.api('/api/comment', { f, unit: 'L-01', text: `第 ${n} 条批注，写得稍微长一点，好让卡片高一些`, start: i + n % 12, end: i + n % 12 + 2, base: p.hash, ask: true }); await b.go(b.url); await sleep(500);
  await select('[data-k="L-01"] .bd', '用这张表'); await click('#pop button', '批注'); await sleep(250); const y = await ev(`(()=>{const a=document.querySelector('.card.new').getBoundingClientRect(),d=[...document.querySelectorAll('#bands i.on')][0].getBoundingClientRect();return[a.top,d.top,innerHeight]})()`); check('批注很多时，新批注框仍对着选中的字', Math.abs(y[0] - y[1]) < 40, y); await shot('b12-crowd');
  const id = (await b.doc()).comments[2].id; await ev(`document.querySelector('.card.new textarea').focus()`); const at = await ev(`(()=>{const c=[...__mdnote.cards].filter(x=>x[1].box&&x[1].el!==document.querySelector('.card.new')).map(x=>x[1]).filter(c=>{const r=c.el.getBoundingClientRect();return r.top>70&&r.bottom<innerHeight}).at(-1);const e=[...c.el.querySelectorAll('button')].find(e=>e.textContent==='✓').getBoundingClientRect();return{x:e.left+e.width/2,y:e.top+e.height/2,id:c.id}})()`);
  await b.move(at.x, at.y); await b.send('Input.dispatchMouseEvent', { type: 'mousePressed', x: at.x, y: at.y, button: 'left', buttons: 1, clickCount: 1 }); await sleep(100); await b.send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: at.x, y: at.y, button: 'left', buttons: 0, clickCount: 1 }); await sleep(500); check('空批注开着时，点别的卡片的 ✓ 一次就行', (await b.doc()).comments.find(c => c.id === at.id).status === 'resolved', [id, at]);
  await b.size(900); await sleep(400); const z = await ev(`(()=>{const e=document.elementFromPoint(300,700);return e?.id||e?.className||e?.tagName})()`); check('窗口变窄后正文没有被盖住', z !== 'side', z); check('窄窗口仍能选字', (await select('[data-k="L-02"] .bd', '每个量词')) === '每个量词' && await ev(`!document.querySelector('#pop').hidden`)); await b.size(1240);
});
await step('wide', async () => {
  const long = 'P(A_1,A_2,A_3)=' + Array.from({ length: 14 }, (_, i) => `P(B_{${i}}\\mid C_{${i}})`).join('+') + '+zzz'; const t = orig.replace('看到「不是所有」「没有一个」，用这张表。', () => `$$\n${long}\n$$\n\n第二段 $$x+y$$ 后面还有字。\n\n第三段。`); await b.write(t); await b.go(b.url); await sleep(700); if (await ev(`!!document.querySelector('#notice button')`)) { await click('#notice button', '改动全部保留'); await sleep(300); }
  const f = new URL(b.url).searchParams.get('f'), p = (await b.doc()).parts.find(p => p.key === 'L-01'), i = p.raw.indexOf('zzz'); const id = (await b.api('/api/comment', { f, unit: 'L-01', text: '最后的 z', start: i, end: i + 1, base: p.hash })).id; await b.move(30, 500); await sleep(2600); check('AI 那边加的批注自己出来', (await band0(id)).length === 0 && await cards() > 0); const paper = await ev(`document.querySelector('#doc').getBoundingClientRect().right`); check('滚到框外的字：底色不画到纸外面', (await band0(id)).every(r => r[1] <= paper), await band0(id)); check('线停在公式框边上', await ev(`!!document.querySelector('#wires path[data-c="${id}"]')`));
  await ev(`document.querySelector('[data-k="L-01"] .mb').scrollLeft=9999`); await sleep(300); const r = await band0(id), z = await ev(`(()=>{const w=document.createTreeWalker(document.querySelector('[data-k="L-01"] .mb'),4);let t,l;while(t=w.nextNode())if(t.data.includes('z')&&!l)l=t;const r=document.createRange();r.setStart(l,0);r.setEnd(l,1);const q=r.getBoundingClientRect();return[q.left,q.right]})()`); check('左右滚动后，底色跟着字走', r.length === 1 && Math.abs(r[0][0] - z[0]) < 4, [r, z]);
  await editing(true); const q = await ev(`(()=>{const p=[...document.querySelectorAll('[data-k="L-01"] .bd p')].find(p=>p.textContent.includes('后面还有字')),w=document.createTreeWalker(p,4);let t;while(t=w.nextNode())if(t.data.includes('后面'))break;const r=document.createRange();r.setStart(t,2);r.setEnd(t,3);const q=r.getBoundingClientRect();return{x:q.left+2,y:q.top+6}})()`); await b.at(q.x, q.y); await b.paste(); await sleep(400); check('点行内 $$ 后面的字再贴图：放在这一段后面', /后面还有字。\n\n!\[\]\(images\/IMG-[\w-]+\.png\)\n\n第三段/.test(b.read()), b.read().slice(b.read().indexOf('第二段') - 60, b.read().indexOf('第三段') + 5));
});
/* 五级的 cheat sheet、左侧目录、标记、编辑开关、写给自己看的批注（2026-12-25） */
const deep = () => fs.readFileSync(new URL('./sample5.md', import.meta.url), 'utf8');
const load5 = async (n, t = deep()) => { b.file = `${b.course}/五级 ${n}.md`; fs.writeFileSync(b.file, t); b.url = cli(['open', '--no-browser', b.file]).trim(); await b.go(b.url); await sleep(300); };      /* 每一步用自己的文件 */
const row = t => ev(`(()=>{const e=[...document.querySelectorAll('#toc button')].find(e=>e.textContent.replace(/\\s+/g,'').includes(${JSON.stringify(t.replace(/\s+/g, ''))}));return e&&{on:e.classList.contains('on'),seen:!!e.offsetParent}})()`);
await step('outline', async () => {
  await b.size(1400); await load5('outline');
  const rows = await ev(`[...document.querySelectorAll('#toc button')].filter(e=>e.offsetParent).map(e=>e.innerText.replace(/\\s+/g,' ').trim())`); check('目录列出模块和题型', ['Test Sheet', 'A 智能体', 'A1 选 agent 类型', 'D 逻辑', 'D4 小论域展开', 'D5 英文句子写成 FOL', 'E 概率', 'E1 联合表'].every(x => rows.includes(x)) && rows.length === 8, rows);
  await click('#toc button', 'D5'); await sleep(300); const y = await ev(`document.querySelector('#doc [data-k$="D5 · 英文句子写成 FOL"]').getBoundingClientRect().top`); check('点一下就跳过去，标题停在上面', y > 48 && y < 100, y); check('现在这一节亮着，展开它下面的条目', (await row('D5')).on && (await row('量词的否定')).seen && !(await row('边缘化')).seen); await shot('c1-toc');
  await click('#toc button', '机器人'); await sleep(300); check('点题目：跳过去并展开，解答还收着', await ev(`!document.querySelector('[data-k="D5-e2"] > .in').hidden&&document.querySelector('[data-k="D5-e2/解答"] > .in').hidden`)); check('别的题目还收着', await ev(`document.querySelector('[data-k="D5-e1"] > .in').hidden`)); check('「解答方法」没有被当成解答收起来', await ev(`!document.querySelector('[data-k$="/解答方法"] > .in').hidden`));
  await ev(`scrollTo(0,0)`); await sleep(300); check('滚回去，目录跟着变', (await row('Test Sheet')).on); await click('#doc a', 'D5-01'); await sleep(300); check('正文里的链接跳到条目', (await row('量词的否定')).on); await ev(`scrollTo(0,0)`); await sleep(200); await click('#doc a', 'D5'); await sleep(300); check('正文里的链接跳到题型', (await row('D5')).on);
  await click('.seg button', '必抄'); await sleep(200); check('只看必抄：空的模块在正文和目录里都不显示', await ev(`!document.querySelector('[data-k$="A · 智能体"]').offsetHeight`) && !(await row('A 智能体')).seen && (await row('D5')).seen); check('只看必抄：不显示题目', await ev(`!document.querySelector('[data-k="D5-e1"]').offsetHeight`)); await click('.seg button', '可删'); await sleep(200); check('只看可删：剩一行', await ev(`[...document.querySelectorAll('tr[data-lab]')].filter(e=>e.offsetHeight).length`) === 1); await click('.seg button', '全部');
  await click('.tocb'); check('目录能收起', await ev(`!document.querySelector('#toc').offsetParent`)); await b.go(b.url); await sleep(300); check('收起后刷新，还是收起的', await ev(`!document.querySelector('#toc').offsetParent`)); await click('.tocb');
  await b.size(1100); await sleep(300); check('放不下三栏时，目录先不占地方', await ev(`!document.querySelector('#toc').offsetParent`)); await click('.tocb'); await sleep(150); await click('#toc button', 'E1'); await sleep(300); check('窄一点：点目录跳过去，目录自己收起', await ev(`!document.querySelector('#toc').offsetParent`) && await ev(`Math.abs(document.querySelector('#doc [data-k$="E1 · 联合表"]').getBoundingClientRect().top)<innerHeight`)); await click('.tocb'); await sleep(100); await b.at(700, 500); check('点别处，目录收起', await ev(`!document.querySelector('#toc').offsetParent`));
  for (const w of [1181, 1100, 961, 800, 390]) { await b.size(w); await sleep(250); check(`${w} 宽不左右滚动`, await ev('document.documentElement.scrollWidth<=innerWidth'), await ev('document.documentElement.scrollWidth')); } await b.size(1400);
});
await step('marks', async () => {
  await load5('marks'); await select('[data-k="D5-02"] .bd', '先定外层'); check('选中后只有批注和标记', (await ev(`[...document.querySelectorAll('#pop button')].map(e=>e.textContent).join()`)) === '批注,标记'); await click('#pop button', '标记'); await sleep(500);
  const band = () => ev(`[...document.querySelectorAll('#bands i.key')].length`); check('标记上了色，没有卡片', await band() === 1 && await cards() === 0); check('标记不改正文', b.read() === deep()); await shot('c2-mark');
  await select('[data-k="D5-02"] .bd', '外层是', '还是'); await click('#pop button', '标记'); await sleep(600); const m = (await b.doc()).comments; check('和旧标记碰到：连成一个', m.length === 1 && m[0].anchor.quote === '先定外层是 ∀ 还是', m.map(x => x.anchor.quote));
  await select('[data-k="D5-01"] table', 'P(x)'.slice(0, 1)); await click('#pop button', '标记'); await sleep(500); check('公式里的一个符号也能标', await band() === 2, await band()); await b.go(b.url); await sleep(300); check('刷新后还在', await band() === 2);
  await ev(`document.querySelector('#bands i.key').scrollIntoView({block:'center'})`); await sleep(200); const q = await ev(`(()=>{const r=document.querySelector('#bands i.key').getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()`); await b.at(q.x, q.y); await sleep(150); check('点标记：可以去掉', (await ev(`[...document.querySelectorAll('#pop button')].map(e=>e.textContent).join()`)) === '批注,去掉标记'); await click('#pop button', '去掉标记'); await sleep(500); check('去掉了', await band() === 1);
  check('标记不算待看', !(await text('#live')).includes('待我看')); check('AI 看得到标了什么', cli(['show', b.file, 'D5-02']).includes('重点') || cli(['show', b.file, 'D5-01']).includes('重点'));
});
await step('modes', async () => {
  await load5('modes'); check('编辑一开始关着', await ev(`!document.body.classList.contains('editing')`)); const t = '[data-k="D5-02"]';
  const at = () => ev(`(()=>{document.querySelector('${t}').scrollIntoView({block:'center'});const w=document.createTreeWalker(document.querySelector('${t} .bd'),4).nextNode(),r=document.createRange();r.setStart(w,1);r.setEnd(w,2);const q=r.getBoundingClientRect();return{x:q.left+q.width/2,y:q.top+q.height/2}})()`); const dbl = async () => { const p = await at(); await b.move(p.x, p.y); for (const n of [1, 2]) { await b.send('Input.dispatchMouseEvent', { type: 'mousePressed', ...p, button: 'left', buttons: 1, clickCount: n }); await b.send('Input.dispatchMouseEvent', { type: 'mouseReleased', ...p, button: 'left', buttons: 0, clickCount: n }); } await sleep(300); };
  await dbl(); check('关着时双击不会进编辑', !await ev(`!!document.querySelector('.ed')`)); await b.at(20, 700); await b.paste(); await sleep(300); check('关着时贴图不写进正文', b.read() === deep() && (await text('#tray')).includes('编辑关着'), await text('#tray')); await click('#tray button', '不放了');
  await click('.edb'); await sleep(200); check('打开后按钮写着「编辑中」', (await text('.edb')) === '编辑中'); await dbl(); check('双击哪里就改哪里', await ev(`document.activeElement.tagName==='TEXTAREA'&&document.activeElement.value.startsWith('##### D5-02')`)); await ev(`(()=>{const t=document.activeElement;t.value=t.value.replace('先定','第一步先定');t.dispatchEvent(new Event('input'))})()`); await shot('c3-edit');
  await click('.edb'); await sleep(200); check('有没保存的字：不关，提醒我', await ev(`document.body.classList.contains('editing')&&!!document.querySelector('.ed')`) && (await text('#toast')).includes('没保存')); await ev(`document.querySelector('.ed textarea').focus()`); await key('Enter', CMD); await sleep(300); check('保存进去了', b.read() === deep().replace('先定', '第一步先定'));
  await click('[data-k$="D5 · 英文句子写成 FOL/易错"] .tools button'.replace('/易错', '/知识点'), '＋条目'); await type('我加的'); await click('.ed textarea'); await type('内容'); await click('.ed button', '加进去'); await sleep(500); check('在「知识点」里加条目', /##### D5-03 我加的\n标签：待定\n\n内容\n\n#### 解答方法/.test(b.read())); await click('[data-k$="D5 · 英文句子写成 FOL/题目"] > .hd .tools button', '＋例题'); await type('我的题'); await click('.ed textarea'); await type('题目'); await click('.ed button', '加进去'); await sleep(500); check('在「题目」里加题', /##### D5-e3 我的题\n\n题目\n\n## E/.test(b.read()));
  await click('.edb'); await sleep(200); check('关掉后编辑按钮都不见了', await ev(`[...document.querySelectorAll('.tools .e')].every(e=>!e.offsetParent)`)); await click('[data-k="D5-02"] .chip'); await click('.menu button', '必抄'); await sleep(350); check('关着也能改标签', b.read().includes('D5-02 写成 FOL\n标签：必抄'));
});
await step('notes', async () => {
  await load5('notes'); await select('[data-k="D5-02"] .bd', '里层'); await click('#pop button', '批注'); await type('提醒自己'); await key('Enter', CMD); await sleep(300); let c = await last(); check('默认是写给自己看的', c.status === 'note' && !(await text('#side')).includes('✓')); check('AI 那边不算要回答', /0 条批注等回答/.test(cli(['todo', b.file])) && cli(['todo', b.file]).includes('写给自己看的'));
  await click('.card.on button', '问 AI'); await sleep(400); c = await last(); check('改成问 AI', c.status === 'open' && (await text('#side')).includes('✓')); check('AI 那边列出来了', cli(['todo', b.file]).includes('1 条批注等回答')); await click('.card.com button', '⋯'); await click('.menu button', '只给自己看'); await sleep(400); check('再改回来', (await last()).status === 'note');
  await select('[data-k="D5-01"] .bd', '用这张表'); await click('#pop button', '批注'); await type('为什么'); await click('.card.new button', '问 AI'); await sleep(400); check('写的时候直接问 AI', (await last()).status === 'open' && (await last()).text === '为什么'); cli(['reply', '--by', 'codex', b.file, (await last()).id], '因为'); await b.move(30, 500); await sleep(2600); check('回答后算等我看', (await text('#live')).includes('待我看 1')); await shot('c4-notes');
});
await step('plain', async () => {
  const t = '# 笔记\n\n' + Array.from({ length: 9 }, (_, i) => `## 第 ${i} 节\n\n${'正文。'.repeat(120)}\n\n### 小节 ${i}.1\n\n字\n\n### 小节 ${i}.2\n\n${'字。'.repeat(200)}\n`).join('\n'); const f = b.course + '/普通笔记.md'; fs.writeFileSync(f, t); const u = cli(['open', '--no-browser', f]).trim(); await b.go(u); await sleep(400);
  const rows = await ev(`[...document.querySelectorAll('#toc button')].filter(e=>e.offsetParent).map(e=>e.innerText.trim())`); check('普通 MD 也有目录', rows[0] === '笔记' && rows.includes('第 8 节') && rows.includes('小节 8.2'), rows.slice(0, 6)); await click('#toc button', '小节 6.2'); await sleep(300); check('跳到小节', (await row('小节 6.2')).on && await ev(`scrollY>1000`)); fs.writeFileSync(f, '只有一段，没有标题。\n'); await b.go(u); await sleep(300); check('没有标题就没有目录', await ev(`!document.querySelector('#toc').offsetParent`)); fs.unlinkSync(f);
  const e = b.errs.filter(x => !/409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
/* 交叉审查查出来的问题（2026-12-25） */
const input = (sel, v) => ev(`(()=>{const t=document.querySelector(${JSON.stringify(sel)});t.value=${JSON.stringify(v)};t.dispatchEvent(new Event('input'))})()`);
await step('again', async () => {
  await b.size(1400); await load5('again'); await click('#bar .name'); await click('.menu button', '回到首页'); await sleep(300); await click('.home li button', '五级 again'); await sleep(500); check('从首页再打开，目录还在', await ev(`!!document.querySelector('#toc').offsetParent&&document.querySelectorAll('#toc button').length>8`));
  await editing(true); await ev(`document.querySelector('[data-k="D5-e1/解答"]').scrollIntoView({block:'center'})`); check('解答一开始收着', await ev(`document.querySelector('[data-k="D5-e1"] > .in').hidden`)); await b.move(400, 300); await click('[data-k="D5-e1"] > .hd .tools button', '编辑'); await sleep(300); check('收着的题目点编辑：展开并出现编辑框', await ev(`(t=>!!t&&t.offsetHeight>50&&document.activeElement===t)(document.querySelector('[data-k="D5-e1"] .ed textarea'))`)); check('编辑框不做拼写检查', await ev(`document.querySelector('.ed textarea').spellcheck===false`)); await click('.ed button', '取消'); await editing(false);
  await click('[data-k="D5-e2"] > .hd h5'); await sleep(200); check('点题目的标题就展开', await ev(`!document.querySelector('[data-k="D5-e2"] > .in').hidden`)); await click('[data-k="D5-e2/解答"] > .hd h6'); await sleep(200); check('点「解答」两个字就展开', await ev(`!document.querySelector('[data-k="D5-e2/解答"] > .in').hidden`)); await click('[data-k="D5-e2"] > .hd h5'); await sleep(200); check('再点一下收起', await ev(`document.querySelector('[data-k="D5-e2"] > .in').hidden`)); await click('[data-k="D5-02"] > .hd h5'); await sleep(200); check('点普通条目的标题不收起', await ev(`!document.querySelector('[data-k="D5-02"] > .in').hidden`));
  await select('[data-k="D5-02"] .bd', '先定外层'); await click('#pop button', '批注'); await sleep(200); check('新批注的框是正常颜色', await ev(`(e=>getComputedStyle(e).whiteSpace==='normal'&&getComputedStyle(e).color===getComputedStyle(document.body).color)(document.querySelector('.card.new'))`)); await b.at(20, 700);
  await click('#bar input'); await sleep(200); check('查找框空着时列出全部题型', await ev(`[...document.querySelectorAll('.menu button')].map(e=>e.textContent).join('|')`).then(x => x.includes('E1 · 联合表') && !x.includes('D5-02')), await ev(`[...document.querySelectorAll('.menu button')].map(e=>e.textContent).join('|')`)); await ev(`document.querySelector('#bar input').blur()`); await sleep(200); check('离开查找框，单子收起', !await ev(`!!document.querySelector('.menu')`));
  await select('[data-k="D5-02"] .bd', '再写里层'); await click('#pop button', '标记'); await sleep(500); const q = await ev(`(()=>{const r=document.querySelector('#bands i.key').getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()`); await b.at(q.x, q.y); await click('#pop button', '去掉标记'); await sleep(500); await click('#toast button', '撤销'); await sleep(600); check('去掉标记能撤销', (await b.doc()).comments.filter(c => c.mark && c.anchor.quote === '再写里层').length === 1);
});
await step('orphan', async () => {
  await load5('orphan'); await editing(true); await b.move(400, 300); await click('[data-k="D5-02"] > .hd .tools button', '编辑'); await input('[data-k="D5-02"] .ed textarea', '##### D5-02 写成 FOL\n标签：待定\n\n我写了一半的字'); await sleep(1300); await editing(true);
  await b.api('/api/mode', { f: new URL(b.url).searchParams.get('f'), strict: false }); b.write(deep().replace('##### D5-02 写成 FOL', '##### D5-07 改了编号'));
  await b.go(b.url); await sleep(500); const n = await text('#notice'); check('那一段不在了：写了一半的字列在上面', n.includes('我写了一半的字'), n); check('不会因此打开编辑', !await ev(`document.body.classList.contains('editing')`)); await editing(true); await editing(false); check('编辑照样能关', !await ev(`document.body.classList.contains('editing')`)); check('关掉编辑后字还在', (await text('#notice')).includes('我写了一半的字')); await click('#notice button', '丢掉'); await sleep(200); check('点丢掉才丢掉', !(await text('#notice')).includes('我写了一半')); await click('#toast button', '找回来'); await sleep(200); check('还能找回来', (await text('#notice')).includes('我写了一半的字'));
  await load5('fence'); await editing(true); await b.move(400, 300); await click('[data-k$="D5 · 英文句子写成 FOL/知识点"] > .hd .tools button', '＋条目'); await type('坏的'); await click('.ed textarea'); await type('~~~~\n没有配对'); await click('.ed button', '加进去'); await sleep(500); check('没配对的代码块：当场说，字还在表单里', await ev(`!!document.querySelector('.ed .msg').textContent&&document.querySelector('.ed textarea').value.includes('没有配对')`), await text('.ed .msg')); await click('.ed button', '取消'); await editing(false);
});
await step('reading', async () => {
  const long = '\n\n' + Array.from({ length: 6 }, (_, i) => `第 ${i} 段。` + '很长的一段话。'.repeat(70)).join('\n\n'); await b.size(1400); await load5('reading', deep().replace('只看现在的感知。', '只看现在的感知。' + long).replace('再写里层。', '再写里层。' + long).replace('忘了除以总和。', '忘了除以总和。' + long));
  const tap = (q, t) => ev(`[...document.querySelectorAll('${q}')].find(e=>e.textContent.startsWith('${t}')).click()`);      /* 点顶栏：驱动里的 click 会先滚动页面 */
  const y = k => ev(`Math.round(document.querySelector('[data-k="${k}"]').getBoundingClientRect().top)`);
  await ev(`(()=>{const e=document.querySelector('[data-k="D5-02"]');scrollTo(0,e.getBoundingClientRect().top+scrollY+300)})()`); await sleep(300); const y0 = await y('D5-02'); await b.go(b.url); await sleep(500); const y1 = await y('D5-02'); check('刷新后停在原来的地方', Math.abs(y0 - y1) < 4, [y0, y1]);
  await click('#bar .tocb'); await click('#bar .tocb'); await ev(`(()=>{const e=document.querySelector('[data-k="D5-02"]');scrollTo(0,e.getBoundingClientRect().top+scrollY-200)})()`); await sleep(200); const a = await y('D5-02'); await tap('.seg button', '待定'); await sleep(300); check('按标签看：正在读的条目不跑掉', Math.abs(await y('D5-02') - a) < 4, [a, await y('D5-02')]); await tap('.seg button', '全部'); await sleep(300); check('回到全部也不跑掉', Math.abs(await y('D5-02') - a) < 4, [a, await y('D5-02')]);
  await ev(`(()=>{const e=document.querySelector('[data-k="E1-02"]');scrollTo(0,e.getBoundingClientRect().top+scrollY+500)})()`); await sleep(200); await tap('#bar button', '更多'); await tap('.menu button', '全部收起'); await sleep(300); const t = await ev(`(()=>{const e=[...document.querySelectorAll('#doc .pt')].filter(e=>e.dataset.k.includes('E1 ·')&&e.offsetHeight)[0].getBoundingClientRect();return[e.top,innerHeight]})()`); check('全部收起：还看得到这个题型', t[0] > 40 && t[0] < t[1], t); await tap('#bar button', '更多'); await tap('.menu button', '全部展开'); await sleep(300);
  await ev(`scrollTo(0,0)`); await sleep(200); await ev(`scrollTo(0,40)`); await sleep(100); const s0 = await ev('scrollY'); await click('#doc a', 'D5-01'); await sleep(400); const s1 = await ev('scrollY'); check('点链接跳过去', s1 > s0 + 500, [s0, s1]); await ev('history.back()'); await sleep(400); check('后退回到点链接的地方', Math.abs(await ev('scrollY') - s0) < 4, [s0, await ev('scrollY')]); await ev('history.forward()'); await sleep(400); check('前进又回到条目', Math.abs(await ev('scrollY') - s1) < 4, [s1, await ev('scrollY')]);
  await ev(`__mdnote.reveal('D5-e2')`); await sleep(400); check('查找跳过去：目录亮的是那一条', (await row('机器人')).on);
});
await step('small', async () => {
  await b.size(800, 700); await load5('small'); await ev(`(()=>{const e=document.querySelector('[data-k="D5-02"] .bd');scrollTo(0,e.getBoundingClientRect().top+scrollY-innerHeight+90)})()`); await sleep(200); await select('[data-k="D5-02"] .bd', '先定外层'); await click('#pop button', '批注'); await sleep(400); const r = await ev(`(()=>{const c=document.querySelector('.card.new').getBoundingClientRect(),b=document.querySelector('#bands i.on').getBoundingClientRect();return[b.bottom,c.top,b.top,document.querySelector('#bar').offsetHeight]})()`); check('窄窗口：批注框不盖住选中的那句', r[0] < r[1] && r[2] > r[3], r); await b.at(20, 60); await b.size(1240);
  const e = b.errs.filter(x => !/400|409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
/* 第二次复查查出来的问题（2026-12-25） */
const fid = () => new URL(b.url).searchParams.get('f'), press = (q, t) => ev(`(e=>{if(!e)throw new Error('没有 ${t}');e.click()})([...document.querySelectorAll(${JSON.stringify(q)})].filter(e=>e.offsetParent).find(e=>e.textContent.trim().startsWith(${JSON.stringify(t)})))`);
const del = async k => { await b.move(400, 300); await click(`[data-k="${k}"] > .hd .tools button`, '⋯'); await click('.menu button', '删除这一段'); await sleep(350); };
await step('back', async () => {
  await b.size(1400); await load5('back'); await editing(true); const t0 = b.read();
  await del('D5-02'); await del('E1-02'); check('只留最近一条「撤销」', await ev(`document.querySelectorAll('#toast [data-u]').length`) === 1); cli(['add', '--by', 'codex', b.file, 'A1', '--to', '知识点', '--title', 'AI 加的'], '内容'); await b.move(30, 500); await sleep(2700);
  check('AI 加了东西，还能撤销', (await text('#live')).includes('撤销「删除」'), await text('#live')); await press('#live button', '撤销'); await sleep(400); check('先撤销后删的', b.read().includes('E1-02 分母') && !b.read().includes('D5-02 写成') && b.read().includes('AI 加的')); await b.at(20, 700); await key('z', CMD, 'KeyZ'); await sleep(400); check('⌘Z 再撤销前一次', b.read().includes('D5-02 写成 FOL') && b.read().includes('AI 加的')); check('AI 加的以外，一字不差', b.read().replace(/##### A1-02 AI 加的\n标签：待定\n\n内容\n\n/, '') === t0);
  await b.move(400, 300); await click('[data-k$="A1 · 选 agent 类型"] > .hd .tools button', '＋'); await click('.menu button', '加易错'); await sleep(200); await type('常见的错'); await click('.ed textarea'); await type('别忘了'); await click('.ed button', '加进去'); await sleep(500); check('题型还没有「易错」，也能直接加', /#### 易错\n\n##### A1-03 常见的错\n标签：待定\n\n别忘了/.test(b.read())); check('加完告诉我编号', (await text('#toast')).includes('A1-03')); await click('#toast button', '撤销'); await sleep(400); check('加错了能撤销', !b.read().includes('常见的错') && !b.read().includes('#### 易错\n\n##### A1'));
  await click('[data-k$="A1 · 选 agent 类型"] > .hd .tools button', '＋'); await click('.menu button', '加知识点'); await type('写了一半'); await click('.ed button', '取消'); await sleep(150); await click('#toast button', '找回来'); await sleep(200); check('加条目点了取消，能找回来', await ev(`document.querySelector('[data-form] input').value==='写了一半'`)); await click('.ed button', '取消');
  const u = b.url, f1 = b.file; await del('D5-02'); await load5('back2'); check('换了文件，旧的「撤销」不留着', await ev(`document.querySelectorAll('#toast button').length`) === 0); b.url = u; b.file = f1;
});
await step('keep', async () => {
  await load5('keep'); await select('[data-k="D5-02"] .bd', '先定外层'); await click('#pop button', '批注'); await type('原来的话'); await key('Enter', CMD); await sleep(300); await click('.card.com button', '⋯'); await click('.menu button', '修改'); await sleep(200); await ev(`(t=>{t.value='后来又写了一大段';t.dispatchEvent(new Event('input'))})(document.activeElement)`); await key('Escape'); await sleep(200); await click('#toast button', '找回来'); await sleep(200); check('改批注按了 Esc，能找回来', await ev(`document.querySelector('.card textarea').value==='后来又写了一大段'`)); await click('.card button', '取消');
  await sleep(150); await click('.card.com button', '⋯'); await click('.menu button', '删除'); await sleep(300); check('批注删掉了', (await b.doc()).comments.length === 0); await ev(`[...document.querySelectorAll('#toast div')].find(e=>e.textContent.includes('批注删掉了')).querySelector('button').click()`); await sleep(400); check('删错了能找回来', (await b.doc()).comments[0]?.text === '原来的话');
  await editing(true); await b.move(400, 300); await click('[data-k="D5-02"] > .hd .tools button', '编辑'); await sleep(200); await click('.edb'); await sleep(200); check('打开编辑框没改过字：编辑能关上', !await ev(`document.body.classList.contains('editing')||!!document.querySelector('.ed')`));
  await editing(true); await b.move(400, 300); await click('[data-k="D5-02"] > .hd .tools button', '编辑'); await del('D5-02'); check('没改过字就删掉：不说有字没保存', !(await text('#notice')).includes('没保存'), await text('#notice')); await click('#live button', '撤销'); await sleep(400);
  await ev(`__mdnote.S.folds['D5-e1']=false;__mdnote.S.folds['D5-e1/解答']=false;__mdnote.draw()`); await b.move(400, 300); await click('[data-k="D5-e1/解答"] > .hd .tools button', '编辑'); await input('[data-k="D5-e1/解答"] .ed textarea', '###### 解答\n\n改了'); await click('[data-k="D5-e1/解答"] > .hd h6'); await sleep(150); check('写到一半收起来了', !await ev(`document.querySelector('.ed textarea').offsetHeight`)); await click('.edb'); await sleep(300); check('关编辑时：把没存的那一处展开给我看', await ev(`document.querySelector('.ed textarea').offsetHeight>0`)); await click('.ed button', '取消'); await editing(false);
  await select('[data-k="D5-02"] .bd', '再写里层'); await click('#pop button', '批注'); await type('在解答旁'); await key('Enter', CMD);
});
await step('cards2', async () => {
  await load5('cards2'); const f = fid(), p = (await b.doc()).parts.find(p => p.key === 'D5-e1/解答'); await b.api('/api/comment', { f, unit: p.key, text: '解答里的', start: p.raw.indexOf('$'), end: p.raw.length - 2, base: p.hash }); await b.go(b.url); await ev(`__mdnote.S.folds['D5-e1']=false;__mdnote.draw()`); await sleep(200); await click('[data-k="D5-e1/解答"] > .hd .cnt'); await sleep(200); check('点「批注 1」：展开', await ev(`!document.querySelector('[data-k="D5-e1/解答"] > .in').hidden`));
  cli(['suggest', '--by', 'codex', b.file, 'D5-02', '--why', '更清楚'], '<<<<<<< 原文\n先定外层\n=======\n先看外层\n>>>>>>> 改成\n'); cli(['label', '--by', 'claude', b.file, 'D5-01', '可删', '--row', '否定 ∀', '--why', 'x']); await b.move(30, 500); await sleep(2700); check('一行没写标签：建议上写它跟着条目', (await text('#side')).includes('必抄（跟着条目）'), await text('#side'));
  for (let i = 0; i < 4 && !await ev(`!!document.querySelector('.card.sug.on')?.innerText.includes('先看外层')`); i++) { await press('#live button', '待我看'); await sleep(250); } await click('.card.sug.on button', '退回'); await sleep(200); check('选中的建议点「退回」：出来写原因的框', await ev(`!!document.querySelector('.card.sug.on textarea')`)); await type('不用'); await click('.card.sug.on button', '退回'); await sleep(400); check('退回成功', /退回/.test(cli(['todo', b.file])) && !b.read().includes('先看外层'));
  for (const n of [1, 2, 3]) await b.api('/api/comment', { f, unit: 'D5-02', text: `找不到位置的 ${n}` }); const long = '\n\n' + Array.from({ length: 5 }, (_, i) => `第 ${i} 段。` + '很长的一段话。'.repeat(70)).join('\n\n'); await b.api('/api/mode', { f, strict: false }); b.write(b.read().replace(/##### D5-02 [\s\S]*?(?=#### 题目\n\n##### D5)/, '').replace('只看现在的感知。', '只看现在的感知。' + long)); await b.go(b.url); await sleep(400); await click('[data-k="E1-02"] .tools button', '批注'); await type('很下面的一条'); await key('Enter', CMD); await sleep(300); await ev('scrollTo(0,0)'); await sleep(300); const r = await ev(`[...document.querySelectorAll('.card')].filter(e=>e.innerText.includes('找不到位置的')).map(e=>Math.round(e.getBoundingClientRect().top))`); check('选中很下面的批注时，最上面的卡片没被推出去', r.length === 3 && r.every(y => y > 40), r);
  await click('#bar input'); await type('A*'); await sleep(200); check('查 A* 不会找到所有的 a', (await text('.menu')).includes('没有找到'), await text('.menu')); await key('Escape');
  await b.size(800, 700); await b.go(b.url); await b.api('/api/comment', { f, unit: 'E1-01', text: '说整段的' }); await b.go(b.url); await click('[data-k="E1-01"] > .hd .cnt'); await sleep(250); check('窄窗口：点标题旁的「批注 1」能打开', (await text('.card.on')).includes('说整段的')); await b.size(1240);
});
await step('plain2', async () => {
  const mk = (n, t) => { const f = `${b.course}/${n}.md`; fs.writeFileSync(f, t); return [f, cli(['open', '--no-browser', f]).trim()]; }, para = n => Array.from({ length: n }, (_, i) => `第 ${i} 段。` + '一些字。'.repeat(40)).join('\n\n');
  const [f, u] = mk('没有标题', para(50)), [g, v] = mk('有标题', '# 笔记\n\n' + Array.from({ length: 12 }, (_, i) => `## 第 ${i} 节\n\n### 小节\n\n${para(4)}`).join('\n\n')); b.url = u; b.file = f; await b.go(u); await ev('scrollTo(0,2500)'); await sleep(200); await b.go(u); check('没有标题的文件，刷新后也停在原处', Math.abs(await ev('scrollY') - 2500) < 5, await ev('scrollY'));
  await b.go(v); await ev('scrollTo(0,0)'); await click('#bar .name'); await click('.menu button', '没有标题'); await sleep(500); check('从菜单换回去，也停在原处', Math.abs(await ev('scrollY') - 2500) < 5, await ev('scrollY')); await ev('history.back()'); await sleep(600); check('后退到停在最上面的文件：还在最上面', await ev('scrollY') < 5, await ev('scrollY'));
  await ev('scrollTo(0,300)'); await sleep(150); await b.go('about:blank'); await b.go(v + '#笔记/第 7 节'); await sleep(300); const y = await ev(`document.querySelector('[data-k="笔记/第 7 节"]').getBoundingClientRect().top`); check('带着标题的地址：直接到那个标题', y > 30 && y < 600, y);
  b.url = v; b.file = g; await b.go(v); await editing(true); await ev(`document.querySelector('[data-k="笔记/第 3 节/小节"]').scrollIntoView({block:'center'})`); await b.move(400, 300); await click('[data-k="笔记/第 3 节/小节"] > .hd .tools button', '编辑'); await ev(`(t=>{t.value+='我正在写的';t.dispatchEvent(new Event('input'))})(document.querySelector('.ed textarea'))`); await click('[data-k="笔记/第 3 节"] > .hd .tools button', '编辑'); await sleep(200); await input('[data-k="笔记/第 3 节"] > .in > .bd textarea', '## 第三节'); await click('[data-k="笔记/第 3 节"] > .in > .bd .ed button', '保存'); await sleep(500); check('上级标题改了名，下面没写完的字还在编辑框里', await ev(`document.querySelector('[data-k="笔记/第三节/小节"] .ed textarea')?.value.includes('我正在写的')`) && !(await text('#notice')).includes('没保存'), await text('#notice')); fs.unlinkSync(f); fs.unlinkSync(g);
  const e = b.errs.filter(x => !/400|409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
/* 第三次复查查出来的问题（2026-12-25） */
const more = () => deep().trimEnd() + '\n\n## F · 决策\n' + Array.from({ length: 14 }, (_, i) => `\n### F${i + 1} · 型 ${i + 1}\n\n#### 知识点\n\n##### F${i + 1}-01 条目 ${i + 1}\n标签：待定\n\n${('很长的一段话。'.repeat(60) + '\n\n').repeat(4)}`).join('');
const put = (q, v) => ev(`(t=>{if(!t)throw new Error('没有 ${q.replace(/['"\\]/g, '')}');t.focus();t.value=${JSON.stringify(v)};t.dispatchEvent(new Event('input',{bubbles:true}))})(document.querySelector(${JSON.stringify(q)}))`), val = q => ev(`document.querySelector(${JSON.stringify(q)})?.value`), toastBtn = (a, t) => ev(`(e=>{if(!e)throw new Error('没有提示 ${a}');[...e.querySelectorAll('button')].find(x=>x.textContent==='${t}').click()})([...document.querySelectorAll('#toast > div')].reverse().find(e=>e.textContent.includes('${a}')))`);
await step('restore', async () => {
  await b.size(1240, 900); await load5('restore', more()); await editing(true); const A1 = '[data-k$="A1 · 选 agent 类型"] > .hd .tools button', plus = async t => { await b.move(400, 300); await click(A1, '＋'); await click('.menu button', t); await sleep(150); };
  await plus('加知识点'); await put('[data-form] input', '标题一'); await put('[data-form] textarea', '很长的内容一'); await click('.ed button', '取消'); await plus('加知识点'); await toastBtn('已放弃', '找回来'); await sleep(150); check('表单又打开了再点「找回来」：字回到框里', await val('[data-form] input') === '标题一' && await val('[data-form] textarea') === '很长的内容一', [await val('[data-form] input'), await val('[data-form] textarea')]);
  await click('.ed button', '取消'); await plus('加知识点'); await put('[data-form] input', '新写的'); await toastBtn('已放弃', '找回来'); await sleep(150); check('框里新写的也留着退路', await val('[data-form] input') === '标题一'); await toastBtn('换成了', '换回来'); await sleep(150); check('换回来', await val('[data-form] input') === '新写的'); await click('.ed button', '取消');
  await b.move(400, 300); await click('[data-k="D5-02"] > .hd .tools button', '编辑'); const raw = await val('.ed textarea'); await put('.ed textarea', raw + '改动甲'); await click('.ed button', '取消'); await sleep(100); await b.move(400, 300); await click('[data-k="D5-02"] > .hd .tools button', '编辑'); await sleep(100); await toastBtn('已放弃修改', '找回来'); await sleep(150); check('正文编辑框也一样', (await val('.ed textarea')) === raw + '改动甲'); await click('.ed button', '取消'); await editing(false);
  await select('[data-k="D5-02"] .bd', '先定外层'); await click('#pop button', '批注'); await type('原来的话'); await key('Enter', CMD); await sleep(300); const change = async () => { await click('.card.com button', '⋯'); await click('.menu button', '修改'); await sleep(150); }; await change(); await put('.card textarea', '改过的话'); await key('Escape'); await sleep(150); await change(); await toastBtn('已放弃修改', '找回来'); await sleep(150); check('改批注的框也一样', await val('.card textarea') === '改过的话'); await click('.card button', '取消');
  cli(['suggest', '--by', 'codex', b.file, 'D5-02', '--why', '更清楚'], '<<<<<<< 原文\n再写里层\n=======\n再看里层\n>>>>>>> 改成\n'); await b.go(b.url); await sleep(300); const B = () => ev(`[...document.querySelectorAll('.card.sug .act button')].map(e=>e.textContent).join()`), back = () => ev(`[...document.querySelectorAll('.card.sug button')].find(e=>e.textContent==='退回').click()`);
  await back(); await sleep(150); await click('.card.sug button', '取消'); await sleep(150); await back(); await sleep(150); check('退回 → 取消 → 再点退回：框还会出来', await ev(`!!document.querySelector('.card.sug textarea')`), await B()); await put('.card.sug textarea', '理由写了一半'); await key('Escape'); await sleep(150); check('按 Esc 收起来', !await ev(`!!document.querySelector('.card.sug .re.in textarea[data-d^="b:"]')`)); await toastBtn('已放弃', '找回来'); await sleep(200); check('写了一半的理由找得回来', await val('.card.sug textarea') === '理由写了一半', await val('.card.sug textarea')); await click('.card.sug button', '取消');
  await editing(true); await plus('加知识点'); await put('[data-form] input', '表单里的题名'); await put('[data-form] textarea', '表单里的正文'); const f = fid(), k = (await b.doc()).parts.find(p => p.title.startsWith('A1 ·')); await b.api('/api/save', { f, unit: k.key, base: k.hash, text: k.raw.replace('选 agent 类型', '挑 agent 类型') }); await ev(`document.activeElement.blur();__mdnote.refresh()`); await sleep(400); check('题型改了名，下面没写完的表单还开着', await val('[data-form] textarea') === '表单里的正文' && !(await text('#notice')).includes('没保存'), await text('#notice')); await click('.ed button', '取消');
});
await step('stay', async () => {
  await load5('stay', more()); const y = k => ev(`Math.round(document.querySelector('[data-k="${k}"]').getBoundingClientRect().top)`), to = async (k, v = 200) => { await ev(`scrollBy(0,document.querySelector('[data-k="${k}"]').getBoundingClientRect().top-${v})`); await sleep(200); };
  await editing(true); await ev('scrollTo(0,0)'); await b.api('/api/delete', { f: fid(), unit: 'D5-01' }); await b.go(b.url); await to('F8-01'); await press('#live button', '撤销'); await sleep(500); check('撤销上面很远的改动，正在读的地方不动', Math.abs(await y('F8-01') - 200) < 5, await y('F8-01')); await editing(false);
  await to('F8-01'); await ev(`(async()=>{const m=[...document.querySelectorAll('button')].find(b=>b.textContent==='更多');m.click()})()`); await click('.menu button', '全部收起'); await sleep(300); await ev(`[...document.querySelectorAll('button')].find(b=>b.textContent==='更多').click()`); await click('.menu button', '全部展开'); await sleep(400); check('全部收起再全部展开，回到原来读的地方', Math.abs(await y('F8-01') - 200) < 5, await y('F8-01'));
  await b.api('/api/comment', { f: fid(), unit: 'F13-01', text: '很下面的' }); cli(['suggest', '--by', 'codex', b.file, 'F13-01', '--why', 'x'], '<<<<<<< 原文\n##### F13-01 条目 13\n=======\n##### F13-01 条目十三\n>>>>>>> 改成\n'); await b.go(b.url); await sleep(300); await ev('scrollTo(0,0)'); await b.move(30, 500); await sleep(4200); cli(['add', '--by', 'claude', b.file, 'A1', '--to', '知识点', '--title', 'AI 加的'], '内容'); await press('#live button', '待我看'); await sleep(4500); const t = await ev(`(c=>c?Math.round(c.getBoundingClientRect().top):null)(document.querySelector('.card.sug.on'))`); check('正跳过去的时候 AI 加了东西：照样跳到', t > 40 && t < 860, t);
  await b.size(800, 700); await sleep(200); await ev(`__mdnote.S.held=true;__mdnote.S.doc.undo='接受建议';__mdnote.draw()`); await sleep(200); const w = await ev(`[document.documentElement.scrollWidth,innerWidth]`); check('窄一点的窗口，顶栏不超出去', w[0] <= w[1], w); await b.size(1240);
  const e = b.errs.filter(x => !/400|409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
await step('moved', async () => {                           /* 文件搬了家：先问，不悄悄从头开始；版本号看得到 */
  await load5('moved'); await b.api('/api/comment', { f: fid(), unit: 'D5-02', text: '搬家以前写的' }); await b.api('/api/label', { f: fid(), unit: 'D5-02', value: '必抄' }); await sleep(200);
  const old = b.file, oid = fid(), docs = b.tmp + '/data/docs/', acc = fs.readFileSync(docs + oid + '/accepted.md', 'utf8'), nf = b.tmp + '/下学期/改了名.md'; fs.mkdirSync(b.tmp + '/下学期');
  fs.renameSync(old, nf); fs.renameSync(old.replace(/\.md$/, '.批注.jsonl'), nf.replace(/\.md$/, '.批注.jsonl')); fs.writeFileSync(nf, fs.readFileSync(nf, 'utf8').replace('先定外层', '先定最外层'));
  const id = (await b.api('/api/open', { path: nf })).id; b.file = nf; b.url = b.url.replace(/f=[0-9a-f]+/, 'f=' + id); await b.go(b.url); await sleep(400);
  const n = await text('#notice'); check('最上面说了本机没有以前的记录，也说了像是从哪里搬来的', n.includes('本机没有这份文件以前的记录') && n.includes('五级 moved.md'), n); check('批注照样显示', (await text('#side')).includes('搬家以前写的'));
  check('还没决定：本机什么都没记', !fs.existsSync(docs + id + '/accepted.md') && fs.existsSync(docs + oid + '/accepted.md')); const r = await b.api('/api/label', { f: id, unit: 'D5-02', value: '可删' }); check('还没决定：改不了正文', r.ok === false && r.code === 'loose' && b.read().includes('D5-02 写成 FOL\n标签：必抄'), r); await shot('m1-moved');
  await click('#notice button', '接上原来的记录'); await sleep(700); const d = await b.doc();
  check('接上以后提示没了', !(await text('#notice')).includes('本机没有这份文件以前的记录') && !d.notes.length, await text('#notice')); check('以前认可的版本接过来了，旧的文件夹换了名字，没有删东西', fs.readFileSync(docs + id + '/accepted.md', 'utf8') === acc && !fs.existsSync(docs + oid));
  check('搬家以后在别处改的那一句，照样要问', d.pending.length === 1 && (await text('#notice')).includes('在工具外被直接改过'), d.pending); check('批注还在原处', d.comments.some(c => c.text === '搬家以前写的'));
  await ev(`[...document.querySelectorAll('button')].find(b=>b.textContent==='更多').click()`); await sleep(150); const v = (await b.api('/api/ping')).version; check('「更多」里看得到版本号', (await text('.menu .ver')) === 'MD 批注 ' + v && /^\d+\.\d+/.test(v), await text('.menu .ver')); await shot('m2-version'); await key('Escape');
  const e = b.errs.filter(x => !/400|409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
await step('kept', async () => {                            /* 搬家以前有没保存的字；接上记录以前，在新位置的同一个地方又写了别的：两份都留着，看得见 */
  await load5('kept'); const old = b.file, oid = fid(), nf = b.tmp + '/搬走/五级 kept 2.md', ed = '[data-k="D5-02"] .ed textarea', head = '##### D5-02 写成 FOL\n标签：待定\n\n'; fs.mkdirSync(b.tmp + '/搬走');
  await editing(true); await b.move(400, 300); await click('[data-k="D5-02"] > .hd .tools button', '编辑'); await input(ed, head + '搬家以前没写完的字'); await sleep(1400);
  fs.renameSync(old, nf); const id = (await b.api('/api/open', { path: nf })).id; b.file = nf; b.url = b.url.replace(/f=[0-9a-f]+/, 'f=' + id); await b.go(b.url); await sleep(400);
  check('还没接上：旧记录里没保存的字，这一页看不到', (await text('#notice')).includes('本机没有这份文件以前的记录') && !await ev(`!!document.querySelector('.ed')`), await text('#notice'));
  await editing(true); await b.move(400, 300); await click('[data-k="D5-02"] > .hd .tools button', '编辑'); await input(ed, head + '新位置上写的字');      /* 不等它自己存：点「接上」之前页面要先把它送到服务器 */
  await click('#notice button', '接上原来的记录'); await sleep(900); let n = await text('#notice');
  check('接上以后：后写的还在原处', (await ev(`document.querySelector(${JSON.stringify(ed)})?.value`) || '').includes('新位置上写的字')); check('先写的列在最上面，没有丢', n.includes('搬家以前没写完的字') && n.includes('后写的还在原处') && !n.includes('本机没有这份文件以前的记录'), n); await shot('m4-kept');
  let dr = (await b.doc()).drafts, ks = Object.keys(dr).filter(k => k.startsWith('old:')); check('服务器上两份都在', dr['p:D5-02'].v.text.includes('新位置上写的字') && ks.length === 1 && dr[ks[0]].v.text.includes('搬家以前没写完的字'), Object.keys(dr));
  await b.go(b.url); await sleep(600); n = await text('#notice'); check('刷新以后两份都还在', n.includes('搬家以前没写完的字') && (await ev(`document.querySelector(${JSON.stringify(ed)})?.value`) || '').includes('新位置上写的字'), n);
  await click('#notice button', '丢掉'); await sleep(1400); check('点了丢掉才丢掉', !(await text('#notice')).includes('搬家以前没写完的字') && !Object.entries((await b.doc()).drafts).some(([k, x]) => k.startsWith('old:') && x.v));
  /* 旧记录里有、这一页没有的：接上以后直接拿过来（另一份文件，用命令行接，页面开着） */
  await load5('kept3'); const o3 = b.file, n3 = b.tmp + '/搬走/五级 kept 4.md'; await editing(true); await b.move(400, 300); await click('[data-k="D5-02"] > .hd .tools button', '编辑'); await input(ed, head + '只有旧记录里有的字'); await sleep(1400);
  fs.renameSync(o3, n3); const i3 = (await b.api('/api/open', { path: n3 })).id; b.file = n3; b.url = b.url.replace(/f=[0-9a-f]+/, 'f=' + i3); await b.go(b.url); await sleep(400); check('还没接上：编辑关着，没有那些字', !await ev(`document.body.classList.contains('editing')`) && !await ev(`!!document.querySelector('.ed')`));
  const out = cli(['moved', o3, n3]); let v = ''; for (let i = 0; i < 30 && !v.includes('只有旧记录里有的字'); i++) { await sleep(300); v = await ev(`document.querySelector(${JSON.stringify(ed)})?.value||''`); }
  check('命令行接上以后，开着的页面自己把以前没保存的字拿回来', out.includes('接上了') && v.includes('只有旧记录里有的字') && !(await text('#notice')).includes('本机没有这份文件以前的记录'), [out, v, await text('#notice')]);
  await ev(`document.querySelector(${JSON.stringify(ed)}).focus()`); await key('Enter', CMD); await sleep(400); check('拿回来的字照常能保存', b.read().includes('只有旧记录里有的字'));
  const e = b.errs.filter(x => !/400|409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
await step('unsure', async () => {                          /* 搬到别的文件夹、名字没变，可是内容改得差不多全换了：拿不准，只提醒，不给「接上」的按钮，也不悄悄当成新文件 */
  await load5('unsure'); const old = b.file, oid = fid(), docs = b.tmp + '/data/docs/', nf = b.tmp + '/另一处/' + old.split('/').at(-1); fs.mkdirSync(b.tmp + '/另一处');
  await b.api('/api/label', { f: oid, unit: 'D5-02', value: '必抄' }); fs.renameSync(old, nf); fs.writeFileSync(nf, '---\nformat: cheatsheet-v1\n---\n\n# 改得面目全非\n\n## M · 别的\n\n### M-01 条目\n标签：待定\n\n内容全换了。\n');
  const id = (await b.api('/api/open', { path: nf })).id; b.file = nf; b.url = b.url.replace(/f=[0-9a-f]+/, 'f=' + id); await b.go(b.url); await sleep(400); const n = await text('#notice');
  check('说了有个同名的文件找不到了、拿不准，也说了用哪条命令', n.includes('本机没有这份文件以前的记录') && n.includes('拿不准') && n.includes('mdnote moved --changed') && n.includes('五级 unsure.md'), n);
  check('拿不准的不给「接上」的按钮', !await ev(`[...document.querySelectorAll('#notice button')].some(b=>b.textContent.includes('接上'))`) && await ev(`[...document.querySelectorAll('#notice button')].some(b=>b.textContent.includes('就从现在这一版开始'))`)); await shot('m5-unsure');
  check('没决定：改过的内容没有悄悄算成认可的版本', !fs.existsSync(docs + id + '/accepted.md') && fs.existsSync(docs + oid + '/accepted.md'));
  const out = cli(['moved', old, nf]); check('不加 --changed 命令也拒绝，并说出两边的标题', out.startsWith('ERR') && out.includes('对不上') && out.includes('改得面目全非') && out.includes('--changed'), out);
  await click('#notice button', '就从现在这一版开始'); await sleep(500); check('点了从现在开始：提示没了，旧记录还留着', !(await text('#notice')).includes('本机没有这份文件以前的记录') && fs.existsSync(docs + id + '/accepted.md') && fs.existsSync(docs + oid + '/accepted.md'));
  const e = b.errs.filter(x => !/400|409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
await step('update', async () => {                          /* 工具换了一份（install.sh 做的事）：还开着的旧页面先说服务停了，新的起来以后提醒刷新。版本号没变、只是重装了一次也要提醒 */
  await load5('update'); const v = (await b.api('/api/ping')).version, rel = v + '+e2e.1', copy = b.tmp + '/lib/releases/' + rel; check('从源码文件夹运行时没有安装编号', (await b.api('/api/ping')).release === '' && await ev(`document.querySelector('meta[name=mdnote-release]').content`) === '');
  fs.cpSync(ROOT, copy, { recursive: true, filter: s => !/\/(\.git|build\.noindex|__pycache__|node_modules)(\/|$)/.test(s) });      /* 和 install.sh 装出来的一样：放在 releases/<版本>+<记号>/ 里，内容一个字没改 */
  cli(['stop']); let n = ''; for (let i = 0; i < 30 && !n.includes('本机的服务停了'); i++) { await sleep(300); n = await text('#notice'); } check('服务停了，页面说了，没有白屏', n.includes('本机的服务停了') && await ev(`document.querySelectorAll('#doc .pt').length`) > 5, n);
  spawn('python3', [copy + '/mdnote.py', 'serve', '--port', String(b.port)], { env: b.env, stdio: 'ignore' });      /* 结束时 b.end 里的 mdnote stop 会停掉它 */
  let up = {}; for (let i = 0; i < 60 && up.release !== rel; i++) { await sleep(200); try { up = await b.api('/api/ping'); } catch { /* 还没起来 */ } } check('另一份的服务起来了，版本号一样，安装编号不一样', up.release === rel && up.version === v, up);
  n = ''; for (let i = 0; i < 40 && !n.includes('工具换过版本了'); i++) { await sleep(300); n = await text('#notice'); } check('旧页面提醒刷新，不再说服务停了', n.includes('工具换过版本了') && !n.includes('本机的服务停了'), n); await shot('m3-stale');
  await click('#notice button', '刷新'); await sleep(1500); check('刷新以后是新那一份的页面，提醒没了', await ev(`document.querySelector('meta[name=mdnote-release]').content`) === rel && !(await text('#notice')).includes('工具换过版本了') && await ev(`document.querySelectorAll('#doc .pt').length`) > 5, await text('#notice'));
});

/* ---- 导出：一个自己就能看的 .html。打开它不该报错，也不该去任何地方取东西 ---- */
const exDir = () => b.tmp + '/data/exports', exFile = n => fs.readFileSync(exDir() + '/' + n, 'utf8');
const load3 = async n => { b.file = `${b.course}/三级 ${n}.md`; fs.writeFileSync(b.file, fs.readFileSync(new URL('./sample.md', import.meta.url))); b.url = cli(['open', '--no-browser', b.file]).trim(); await b.go(b.url); await sleep(300); };
const openFile = async f => { await b.send('Network.enable'); b.errs.length = 0; b.reqs.length = 0; await b.go('file://' + f); await sleep(300); };
const quiet = f => b.reqs.every(u => u === 'file://' + encodeURI(f) || u === 'file://' + f || u.startsWith('data:'));
/* PDF：有几页、纸多大（pt）。Chrome 做的 PDF 里每一页有一行 /Type /Page 和一个 /MediaBox */
const pdfPages = buf => (buf.toString('latin1').match(/\/Type \/Page(?!s)/g) || []).length, pdfPaper = buf => (/\/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]/.exec(buf.toString('latin1')) || []).slice(1).map(x => Math.round(+x));
/* 打印的样子下：哪些表格、公式、代码、图伸出了自己那一栏（里面东西的右边过了它自己的右边），或者伸出了纸 */
const OVER = `(()=>{const out=[];for(const e of document.querySelectorAll('#doc .mb, #doc .tw, #doc pre, #doc img, #doc figure')){const box=e.getBoundingClientRect();let r=box.right;for(const x of e.querySelectorAll('.katex-base, table, svg, code'))r=Math.max(r,x.getBoundingClientRect().right);if(r>box.right+1.5||box.right>document.documentElement.clientWidth+1.5)out.push([e.className,Math.round(box.left),Math.round(box.right),Math.round(r)])}return out})()`;
/* 页面上按标签看时显示的标题和表格行；导出的文件里的标题和表格行。两边应该一样 */
const shownOnPage = `(()=>{const vis=e=>!e.closest('.off')&&!e.closest('.exs[hidden]');return{heads:[...document.querySelectorAll('#doc .pt > .hd > :is(h1,h2,h3,h4,h5,h6)')].filter(vis).map(e=>e.textContent),rows:[...document.querySelectorAll('#doc tr[data-lab]')].filter(vis).map(r=>[...r.cells].filter(c=>!c.classList.contains('lc')).map(c=>c.textContent).join('|'))}})()`;
const shownInFile = h => ev(`(()=>{const d=new DOMParser().parseFromString(${JSON.stringify(h)},'text/html');return{heads:[...d.querySelectorAll('#doc .pt > .hd > :is(h1,h2,h3,h4,h5,h6)')].map(e=>e.textContent),rows:[...d.querySelectorAll('#doc tbody tr')].filter(r=>r.querySelector('td.lc')).map(r=>[...r.cells].filter(c=>!c.classList.contains('lc')).map(c=>c.textContent).join('|'))}})()`);
const sameAsPage = async what => {
  for (const l of ['必抄', '待定', '可删']) {
    await click('#live .seg button', l); await sleep(250);
    const page = await ev(shownOnPage), j = await b.api('/api/export', { f: fid(), only: l, solutions: 'show' }), file = await shownInFile(exFile(j.name));
    check(`${what}：只导出「${l}」，留下的标题和页面上按标签看的一样`, page.heads.length > 1 && JSON.stringify(page.heads) === JSON.stringify(file.heads), [page.heads, file.heads]);
    check(`${what}：只导出「${l}」，带标签的表格里留下的行也一样`, JSON.stringify(page.rows) === JSON.stringify(file.rows), [page.rows, file.rows]);
  }
  await click('#live .seg button', '全部'); await sleep(200);
};
await step('export', async () => {
  await b.size(1240); await load3('导出'); const before = b.read(), beside = fs.readdirSync(b.course), raw = (await b.doc()).parts.find(p => p.key === 'L-02').raw, at = (a, z) => { const s = raw.indexOf(a); return [s, z ? raw.indexOf(z, s) + z.length : s + a.length]; };
  for (const [a, z] of [['L-02 把'], ['每个量词都要变'], ['是不是', '，不能'], ['A\\land\\neg B'], ['$x_1^2$'], ['\\forall']]) { const [s, e] = at(a, z); await b.api('/api/comment', { f: fid(), unit: 'L-02', text: '', mark: true, start: s, end: e }); }
  await b.go(b.url); await sleep(500);
  const pageMarks = await ev(`__mdnote.S.hl.map(m=>__mdnote.ranges(m.unit,m.s,m.e).map(r=>r.toString().replace(/\\u200b/g,'')).join(''))`);
  check('页面上六处标记都找得到字', pageMarks.length === 6 && pageMarks.every(t => t.length > 0), pageMarks);
  /* 页面：更多 › 导出… */
  await click('#live .seg button', '待定'); await sleep(200); await click('#bar button', '更多'); await click('.menu button', '导出…'); await sleep(200);
  check('导出的小表单：条目、解答、打印、例题、标记、PDF', await ev(`(()=>{const m=document.querySelector('.menu.form');return !!m&&m.getAttribute('role')==='dialog'&&m.querySelectorAll('.seg').length===3&&m.querySelectorAll('input[type=checkbox]').length===3&&m.textContent.includes('批注不在里面')})()`), await text('.menu.form'));
  check('条目先跟着现在按哪个标签看', await ev(`document.querySelector('.menu.form .seg button.on').textContent`) === '待定'); await shot('n1-export-form');
  check('打印可以选一到四栏（和命令行的 --columns 一样）', await ev(`[...document.querySelectorAll('.menu.form .seg')][2].textContent`) === '一栏两栏三栏四栏', await ev(`[...document.querySelectorAll('.menu.form .seg')].map(e=>e.textContent)`));
  await click('.menu.form .seg button', '全部'); await click('.menu.form label', '把我做的标记画成底色'); await click('.menu.form .seg button', '两栏');
  check('点了以后选上了', await ev(`[...document.querySelectorAll('.menu.form .seg button.on')].map(e=>e.textContent).join()+document.querySelectorAll('.menu.form input:checked').length`) === '全部,收着,两栏2');
  await click('.menu.form button', '导出'); let t = ''; for (let i = 0; i < 100 && !t.includes('已导出'); i++) { await sleep(200); t = await text('#toast'); }
  const name = (/已导出：(.+\.html)/.exec(t) || [])[1]; check('页面说导出了，给了文件名', !!name && fs.existsSync(exDir() + '/' + name), t); check('表单收起来了', await ev(`!document.querySelector('.menu')`)); await shot('n2-exported');
  const katexPx = await ev(`getComputedStyle(document.querySelector('#doc .katex')).fontSize`);
  await b.send('Network.enable'); b.reqs.length = 0;
  await click('#toast button', '在访达里显示'); await sleep(400); check('「在访达里显示」不报错', !/出错|只能|没有这个/.test(await text('#toast')), await text('#toast'));
  check('点「在访达里显示」：真的去问了服务（测试里服务不真的打开访达）', b.reqs.filter(u => u.endsWith('/api/export/reveal')).length === 1, b.reqs);
  const rv = await b.api('/api/export/reveal', { name }); check('测试里不真的打开访达；指的是导出文件夹里的那个文件', rv.ok && rv.dry === true && rv.path === fs.realpathSync(exDir()) + '/' + name, rv);
  check('导出文件夹以外的不给显示', (await b.api('/api/export/reveal', { name: '../token' })).ok === false && (await b.api('/api/export/reveal', { name: b.file })).ok === false);
  check('导出不改 MD', b.read() === before); await click('#live .seg button', '全部');
  /* 打开导出的文件 */
  const file = exDir() + '/' + name; await openFile(file);
  check('打开导出的文件：控制台没有报错', b.errs.length === 0, b.errs); check('打开导出的文件：没有向任何地方取东西', b.reqs.length > 0 && quiet(file), b.reqs.filter(u => !u.startsWith('data:')));
  check('文件里没有脚本，也没有带事件的标签', await ev(`document.scripts.length===0&&[...document.querySelectorAll('*')].every(e=>[...e.attributes].every(a=>!/^on/i.test(a.name)))`));
  check('标题、目录、标签、公式、表格都在', await ev(`!!document.querySelector('#doc h1')&&document.querySelectorAll('nav.toc a').length>=4&&document.querySelectorAll('span.chip').length>=5&&document.querySelectorAll('.katex').length>=12&&document.querySelectorAll('#doc table').length===1&&document.querySelectorAll('.bad').length===0`));
  check('最上面一行写着文件、时间、版本，和「不含批注」', /^三级 导出\.md · \d{4}-\d\d-\d\d \d\d:\d\d 导出 · MD 批注 \d+\.\d+ · .*打印时分 2 栏 · 带着我做的标记，不含批注$/.test(await text('.stamp')), await text('.stamp'));
  check('公式和页面上一样大', await ev(`getComputedStyle(document.querySelector('#doc .katex')).fontSize`) === katexPx && parseFloat(katexPx) > 12, [katexPx, await ev(`getComputedStyle(document.querySelector('#doc .katex')).fontSize`)]);
  check('公式的字体在文件里，用上了', await ev(`document.fonts.ready.then(()=>[...document.fonts].every(f=>f.status!=='error')&&document.fonts.check('1em KaTeX_Main')&&document.fonts.check('italic 1em KaTeX_Math')&&getComputedStyle(document.querySelector('.katex .mathnormal')).fontFamily.startsWith('KaTeX_Math'))`));
  check('LaTeX 图直接画在文件里', await ev(`(()=>{const s=document.querySelector('figure.tikz svg');return !!s&&s.getBoundingClientRect().width>50&&s.querySelectorAll('path,use').length>3})()`));
  const fileMarks = await ev(`[...document.querySelectorAll('.hl')].filter(e=>!e.parentElement.closest('.hl')).map(e=>e.textContent.replace(/\\u200b/g,'')).join('')`);
  check('标记画在和页面上相同的字上', fileMarks === pageMarks.join(''), [fileMarks, pageMarks]);
  check('标记有底色', await ev(`getComputedStyle(document.querySelector('mark.hl')).backgroundColor`) !== 'rgba(0, 0, 0, 0)'); await shot('n3-file');
  check('解答收着，不用脚本也点得开', await ev(`(()=>{const d=[...document.querySelectorAll('details.pt')];return d.length===2&&d.every(x=>!x.open&&!x.querySelector('.in').checkVisibility()&&x.querySelector('summary').checkVisibility())})()`));
  await click('details.pt > summary'); await sleep(200); check('点一下标题：展开了', await ev(`document.querySelector('details.pt').open&&document.querySelector('details.pt .in').checkVisibility()&&document.querySelector('details.pt .katex').getBoundingClientRect().height>5`));
  await ev('scrollTo(0,0)'); await click('nav.toc a', 'P'); await sleep(300); check('点目录：跳到那一节', await ev(`(()=>{const e=document.querySelector(location.hash||'html'),r=e.getBoundingClientRect();return /^#sec-\\d+$/.test(location.hash)&&e.querySelector('h2').textContent==='P · Probability'&&scrollY>100&&r.top>=-2&&r.top<innerHeight-40})()`), await ev('[location.hash,scrollY]'));
  await b.size(375, 800); await sleep(300); check('手机上：整页不用左右滑', await ev(`document.documentElement.scrollWidth<=innerWidth&&document.body.scrollWidth<=innerWidth`), await ev(`[document.documentElement.scrollWidth,innerWidth]`));
  check('手机上：两边留得窄一点，表格的格子紧一点（导出自己的手机样式起作用了）', await ev(`(()=>{const w=getComputedStyle(document.querySelector('.wrap')),c=getComputedStyle(document.querySelector('#doc td'));return [w.paddingLeft,w.paddingRight,c.paddingLeft,getComputedStyle(document.querySelector('#doc h1')).fontSize].join()})()`) === '15px,15px,8px,21px', await ev(`(()=>{const w=getComputedStyle(document.querySelector('.wrap')),c=getComputedStyle(document.querySelector('#doc td'));return [w.paddingLeft,w.paddingRight,c.paddingLeft,getComputedStyle(document.querySelector('#doc h1')).fontSize].join()})()`));
  check('手机上：字没有缩小，标题没有被切掉', await ev(`parseFloat(getComputedStyle(document.querySelector('#doc p')).fontSize)>=15&&document.querySelector('#doc h1').getBoundingClientRect().right<=innerWidth`)); await shot('n4-phone', true);
  await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(200);
  check('打印：分两栏，行和图不拆到两页', await ev(`getComputedStyle(document.querySelector('#doc > div')).columnCount==='2'&&getComputedStyle(document.querySelector('#doc tr')).breakInside==='avoid'&&getComputedStyle(document.querySelector('figure.tikz')).breakInside==='avoid'&&getComputedStyle(document.body).backgroundColor==='rgb(255, 255, 255)'`));
  await b.send('Emulation.setEmulatedMedia', { media: '' }); await b.size(1240);
  check('打开和点来点去之后：还是没有报错，没有取过东西', b.errs.length === 0 && quiet(file), [b.errs, b.reqs.filter(u => !u.startsWith('data:'))]);
  /* PDF：后台的 Chrome，不出窗口 */
  const out = b.tmp + '/out.html', said = cli(['export', b.file, '-o', out, '--pdf', '--columns', '2']);
  check('mdnote export --pdf：多一份 PDF，解答在里面是展开的', fs.existsSync(out) && fs.readFileSync(b.tmp + '/out.pdf').subarray(0, 5).toString() === '%PDF-' && said.includes('PDF：' + b.tmp + '/out.pdf') && said.includes('PDF 里的解答是展开的'), said);
  check('PDF 的纸是 A4', pdfPaper(fs.readFileSync(b.tmp + '/out.pdf')).join('x') === '595x842', pdfPaper(fs.readFileSync(b.tmp + '/out.pdf')));
  check('导出的 HTML 自己不定纸张（谁印谁选）', !/@page\s*\{[^}]*size/.test(fs.readFileSync(out, 'utf8')));
  /* 这个驱动打开磁盘上的文件时，网络是关着的；回到页面又开了 */
  fs.writeFileSync(b.tmp + '/blank.html', '<!DOCTYPE html><meta charset="utf-8"><title>空的</title><p>空的</p>'); await openFile(b.tmp + '/blank.html');
  check('测试里打开磁盘上的文件时出不了网（想出去的那一下记得下来）', await ev(`fetch('http://127.0.0.1:${b.port}/api/ping',{mode:'no-cors'}).then(()=>'通',()=>'不通')`) === '不通' && b.reqs.some(u => u.endsWith('/api/ping')), b.reqs);
  check('MD 旁边没有多出文件（只多了批注记录，那是做标记时写的）', fs.readdirSync(b.course).filter(n => !beside.includes(n)).join() === '三级 导出.批注.jsonl', fs.readdirSync(b.course));
  /* 和页面上按标签看对得上：三级的和五级的小抄 */
  await b.go(b.url); await sleep(400); check('回到页面：网络又通了', (await ev(`fetch('/api/ping').then(r=>r.ok,()=>false)`)) === true); await sameAsPage('三级');
  await load5('导出'); await sameAsPage('五级');
  const j = await b.api('/api/export', { f: fid(), examples: false }); await openFile(exDir() + '/' + j.name);
  check('五级的小抄：不要例题，「题目」那一栏也不留；文内链接指得到', await ev(`!document.body.textContent.includes('D5-e1')&&![...document.querySelectorAll('h4')].some(h=>h.textContent==='题目')&&document.querySelector('#doc .deep')!==null&&[...document.querySelectorAll('#doc a[href^="#"]')].every(a=>document.querySelector(a.getAttribute('href')))&&document.querySelectorAll('#doc a[href^="#"]').length===2`));
  check('五级的小抄：没有报错，没有取过东西', b.errs.length === 0 && quiet(exDir() + '/' + j.name), b.errs);
});
await step('exportsafe', async () => {                      /* 坏样本：每一段都想运行点什么或者去外面取点什么 */
  const dir = b.course, png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGP4z8AARAwQCgAf7gP9i18U1AAAAABJRU5ErkJggg==', 'base64');
  fs.writeFileSync(dir + '/hostile.md', fs.readFileSync(new URL('./hostile.md', import.meta.url))); fs.writeFileSync(dir + '/ok.png', png); fs.writeFileSync(dir + '/fake.png', '<script>alert(1)</script>');
  fs.writeFileSync(dir + '/bad.svg', '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20" onload="window.pwned=2"><script>window.pwned=3</script><rect width="40" height="20" fill="#0a0"/><image href="https://evil.example/i.png" width="9" height="9"/><foreignObject width="9" height="9"><iframe xmlns="http://www.w3.org/1999/xhtml" src="https://evil.example/f"></iframe></foreignObject></svg>');
  const out = b.tmp + '/hostile.html', said = cli(['export', dir + '/hostile.md', '-o', out, '--solutions', 'show']); check('坏样本也导得出来', fs.existsSync(out) && said.startsWith('已导出：'), said);
  await openFile(out); await sleep(700);
  check('坏样本：控制台没有报错（没有东西被浏览器拦下，因为根本没写进去）', b.errs.length === 0, b.errs); check('坏样本：没有向任何地方取东西', b.reqs.length > 0 && quiet(out), b.reqs.filter(u => !u.startsWith('data:')));
  check('坏样本：什么都没有运行', await ev(`window.pwned===undefined&&document.scripts.length===0&&location.href.startsWith('file:')`));
  check('坏样本：没有带事件的标签，没有能取东西、能提交的标签', await ev(`[...document.querySelectorAll('*')].every(e=>[...e.attributes].every(a=>!/^on/i.test(a.name)))&&!document.querySelector('iframe,object,embed,form,input,button,link,base,video,audio,foreignObject,meta[http-equiv=refresh],[srcset],[style*="url("],[style*="fixed"]')`));
  check('坏样本：链接只剩网址、邮箱和文内的', await ev(`[...document.querySelectorAll('a[href]')].every(a=>/^(#sec-\\d+|https:\\/\\/example\\.org\\/|mailto:a@example\\.org$)/.test(a.getAttribute('href')))&&document.querySelectorAll('a[href]').length>=10`), await ev(`[...document.querySelectorAll('#doc a[href]')].map(a=>a.getAttribute('href'))`));
  check('坏样本：图片只剩放在文件里的三张，都画得出来（过了清单的 SVG 也是）', await ev(`(()=>{const i=[...document.images];return i.length===3&&i.every(x=>x.src.startsWith('data:image/')&&x.complete&&x.naturalWidth>0)})()`), await ev(`[...document.images].map(x=>[x.src.slice(0,30),x.naturalWidth])`));
  check('坏样本：没配对的标签只管得到自己那一条，后面的条目还在原位', await ev(`(()=>{const find=t=>[...document.querySelectorAll('#doc section.pt')].filter(s=>s.querySelector(':scope > .hd')?.textContent.includes(t)).pop();const m=find('N · 后面的'),n=find('N-01 后面的一条'),bad=find('M-03 没配对的标签');return !!m&&!!n&&!!bad&&n.parentElement.parentElement.parentElement===m&&m.parentElement.parentElement.parentElement===document.querySelector('#doc > div > section')&&!n.closest('details')&&!bad.contains(n)&&document.querySelector('.wrap').contains(n)&&n.getBoundingClientRect().height>20})()`));
  check('坏样本：写了的字都还看得见', await ev(`['window.pwned = 1','盖住整页的一层','[脚本](javascript:alert(20))','网上的图片，没有加载','图片没有放进来：/etc/passwd'].every(t=>document.body.innerText.includes(t))`)); await shot('n5-hostile', true);
});
await step('columns', async () => {                         /* 分栏打印：一栏里放不下的表格和公式不能压到旁边那一栏上、也不能伸到纸外面 */
  const src = b.course + '/wide.md'; fs.writeFileSync(src, fs.readFileSync(new URL('./wide.md', import.meta.url)));
  await b.size(695, 980);                                    /* A4 去掉页边，正文大约这么宽 */
  for (const n of [1, 2, 3, 4]) {
    const out = `${b.tmp}/wide${n}.html`; cli(['export', src, '-o', out, '--columns', String(n), '--solutions', 'show']);
    await openFile(out); await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(300);
    const st = await ev(`({cols:getComputedStyle(document.querySelector('#doc > div')).columnCount,n:document.querySelectorAll('#doc .mb, #doc .tw').length,wide:document.querySelectorAll('#doc .wide').length,span:[...document.querySelectorAll('#doc .wide')].every(e=>getComputedStyle(e).columnSpan==='all'&&e.getBoundingClientRect().width>document.querySelector('#doc').getBoundingClientRect().width-2),plain:[...document.querySelectorAll('#doc .mb:not(.wide), #doc .tw:not(.wide)')].every(e=>getComputedStyle(e).columnSpan==='none')})`), over = await ev(OVER);
    check(`分 ${n} 栏打印：表格、公式、代码都没有伸出自己那一栏`, st.n === 8 && st.cols === (n > 1 ? String(n) : 'auto') && over.length === 0, [st, over]);
    if (n === 1) { await b.send('Emulation.setEmulatedMedia', { media: '' }); continue; }
    check(`分 ${n} 栏打印：一栏放不下的几块横跨所有的栏，放得下的留在栏里`, st.wide === [0, 0, 4, 5, 5][n] && st.span && st.plain, st);
    check(`分 ${n} 栏打印：折得开的长公式留在栏里，折成了几行`, await ev(`(()=>{const m=document.querySelector('#doc .mb:not(.wide)'),tops=new Set([...m.querySelectorAll('.katex-html > .katex-base')].map(e=>Math.round(e.getBoundingClientRect().top)));return m.textContent.includes('以及')&&tops.size>1})()`));
    await shot('n7-columns-' + n, true);
    await ev(`document.querySelectorAll('#doc .wide').forEach(e=>e.classList.remove('wide'))`); await sleep(250);
    check(`分 ${n} 栏打印：不横跨的话确实放不下（这个量法量得出来）`, (await ev(OVER)).length >= 2, await ev(OVER));
    await b.send('Emulation.setEmulatedMedia', { media: '' });
  }
  /* 真的印成 PDF 看一眼：三栏，一页 A4，没有多出一页 */
  const said = cli(['export', src, '-o', b.tmp + '/wide-p.html', '--columns', '3', '--solutions', 'show', '--pdf']), pdf = fs.existsSync(b.tmp + '/wide-p.pdf') ? fs.readFileSync(b.tmp + '/wide-p.pdf') : Buffer.alloc(0);
  check('三栏的 PDF：A4，一页', pdfPaper(pdf).join('x') === '595x842' && pdfPages(pdf) === 1, [said, pdfPaper(pdf), pdfPages(pdf)]);
  await b.size(1240);
});
await step('print', async () => {                           /* 打印现在看到的这一页：只印正文；按标签看着时，印的是筛出来的，收起的都展开 */
  await b.size(1240); await load3('打印'); const shown = q => ev(`[...document.querySelectorAll(${JSON.stringify(q)})].map(e=>getComputedStyle(e).display!=='none'&&e.getClientRects().length>0)`);
  await click('#live .seg button', '待定'); await sleep(200); check('屏幕上：例题先收着', (await shown('[data-k="L-02"] .exb')).join() === 'false' && (await shown('[data-k="L-02e1"] > .in')).join() === 'false');
  await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(250);
  check('打印：顶栏、目录、批注栏、小按钮都不印', (await shown('#bar,#toc,#side,#bands,.tools,.fold,#toast')).every(x => !x));
  check('打印：筛掉的条目不印', (await shown('[data-k="L-01"],[data-k="L-03"],[data-k="P-01"]')).every(x => !x) && (await shown('[data-k="L-02"]')).join() === 'true');
  check('打印：筛出来的条目里，收着的例题和解答都展开', (await shown('[data-k="L-02"] .exb,[data-k="L-02e1"] > .in,[data-k="L-02e1/解答"] > .in,[data-k="L-02e2/解答"] > .in')).every(x => x), await shown('[data-k="L-02"] .exb,[data-k="L-02e1"] > .in,[data-k="L-02e1/解答"] > .in'));
  check('打印：白底黑字，正文占满纸宽', await ev(`getComputedStyle(document.body).backgroundColor==='rgb(255, 255, 255)'&&document.querySelector('#doc').getBoundingClientRect().width>innerWidth-60`), await ev(`[getComputedStyle(document.body).backgroundColor,document.querySelector('#doc').getBoundingClientRect().width,innerWidth]`));
  check('打印：表格的一行、图、单独成行的公式不拆到两页，标题不落在页尾', await ev(`['tr','figure','.mb'].every(q=>getComputedStyle(document.querySelector('#doc '+q)).breakInside==='avoid')&&getComputedStyle(document.querySelector('#doc .hd')).breakAfter==='avoid'`)); await shot('n6-print', true);
  await b.send('Emulation.setEmulatedMedia', { media: '' }); await click('#live .seg button', '必抄'); await sleep(200); await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(250);
  check('打印只看必抄：表格里筛掉的行不印，例题不印', (await shown('[data-k="L-01"] tr[data-lab]')).join() === 'true,true,false' && (await shown('.exs')).every(x => !x) && (await shown('[data-k="L-02"]')).join() === 'false', await shown('[data-k="L-01"] tr[data-lab]'));
  /* 内容不满一页时只印一页：以前 body 至少占一屏，纸上多出一张白纸 */
  const one = Buffer.from((await b.send('Page.printToPDF', { printBackground: true, preferCSSPageSize: true, paperWidth: 8.27, paperHeight: 11.69 })).result.data, 'base64');
  check('打印只看必抄（内容不满一页）：只有一页，没有多印一张白纸', pdfPages(one) === 1, pdfPages(one));
  check('打印：单独成行的长公式可以折行，不伸到纸外面', await ev(`getComputedStyle(document.querySelector('#doc .katex-display > .katex')).whiteSpace`) === 'normal');
  await b.send('Emulation.setEmulatedMedia', { media: '' }); check('屏幕上：长公式还是在自己那一格里左右滑，不折行', await ev(`getComputedStyle(document.querySelector('#doc .katex-display > .katex')).whiteSpace`) === 'nowrap');
  await click('#live .seg button', '全部'); await sleep(200);
  check('回到屏幕：还是原来的样子', (await shown('#bar')).join() === 'true' && (await shown('[data-k="L-02"] .exb')).join() === 'false');
});
/* ---- 「查过」和批注上的快捷标签（第 14 组）：点一下记一次、数字、撤销、表格的一行、卡片上的标签 ---- */
const log = () => { const f = b.file.replace(/\.md$/, '.批注.jsonl'); return fs.existsSync(f) ? fs.readFileSync(f, 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l)) : []; };
const today = (() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; })();
const lk = k => ev(`(()=>{const e=document.querySelector('[data-k="${k}"] > .hd > .lk');return e&&{t:e.textContent,o:getComputedStyle(e).opacity,has:e.classList.contains('has'),tip:e.title}})()`);
const rect = `e=>{const r=e.getBoundingClientRect();return[r.left+scrollX,r.top+scrollY,r.width,r.height].map(x=>Math.round(x*100)/100)}`;
const hdGeo = k => ev(`(()=>{const R=${rect},p=document.querySelector('[data-k="${k}"]'),hd=p.querySelector(':scope > .hd');return JSON.stringify({hd:R(hd),title:R(hd.querySelector('h1,h2,h3,h4,h5,h6')),chip:R(hd.querySelector('.chip')),lk:R(hd.querySelector('.lk')),tools:R(hd.querySelector('.tools')),body:R(p.querySelector('.bd')),first:R(p.querySelector('.bd > *'))})})()`);
const heights = sel => ev(`JSON.stringify([...document.querySelectorAll(${JSON.stringify(sel)})].filter(e=>e.offsetParent).map(e=>Math.round(e.getBoundingClientRect().height*100)/100))`);
const without = async f => { await ev(`document.head.append(Object.assign(document.createElement('style'),{id:'nolk',textContent:'.lk{display:none!important}'}))`); const r = await f(); await ev(`document.getElementById('nolk').remove()`); return r; };
const toastText = () => text('#toast');
await step('lookup', async () => {
  await load3('查过'); await editing(false); const src = b.read();
  const where = await ev(`JSON.stringify([...document.querySelectorAll('.pt')].filter(e=>e.querySelector(':scope > .hd > .lk')).map(e=>e.dataset.k))`); check('每个条目的标题那一行有一个「查过」，例题和别的标题没有', where === '["L-01","L-02","L-03","P-01"]', where);
  check('它排在「批注」那几个按钮的左边', await ev(`document.querySelector('[data-k="L-02"] > .hd > .lk').nextElementSibling.classList.contains('tools')`));
  await b.move(20, 700); await sleep(150); let s = await lk('L-02'); check('没查过的时候看不见', s.t === '查过' && s.o === '0' && !s.has, s);
  const g0 = await hdGeo('L-02'), h0 = await heights('.pt > .hd'), h1 = await without(() => heights('.pt > .hd')); check('有没有这个按钮，每个标题那一行都一样高', h0 === h1 && JSON.parse(h0).length > 5, [h0, h1]);
  const p = await ev(`(()=>{const r=document.querySelector('[data-k="L-02"] > .hd h3').getBoundingClientRect();return{x:r.left+10,y:r.top+r.height/2}})()`); await b.move(p.x, p.y); await sleep(150); s = await lk('L-02'); check('鼠标移到标题上才出现', s.o === '1', s);
  check('「编辑」关着', await ev(`!document.body.classList.contains('editing')`));
  await click('[data-k="L-02"] > .hd > .lk'); await sleep(300); s = await lk('L-02'); check('点一下记一次，变成「查过 1」', s.t === '查过 1' && s.has, s);
  check('没有弹出标签的菜单', await ev(`!document.querySelector('.menu')`));
  check('提示里说记下了，带一个撤销', (await toastText()).includes('记下了：L-02 查过一次') && (await toastText()).includes('撤销'), await toastText());
  check('鼠标悬停时说是哪一天', s.tip.includes('查过 1 次') && s.tip.includes(today), s.tip);
  check('正文一个字没动', b.read() === src); let l = log(); check('批注文件里多了一行 look', l.length === 1 && l[0].t === 'look' && l[0].unit === 'L-02' && l[0].by === 'user' && !('row' in l[0]), l);
  await b.move(20, 700); await sleep(150); s = await lk('L-02'); check('记过以后一直看得见', s.o === '1', s);
  const g1 = await hdGeo('L-02'); check('数字出现以后：标题、标签、正文都没有挪动，这一行没有变高', g0 === g1, [g0, g1]);
  check('别的条目没有跟着变', (await lk('L-01')).t === '查过' && (await lk('L-03')).t === '查过');
  await sleep(2100); const q = await ev(`(()=>{const e=document.querySelector('[data-k="L-02"] > .hd > .lk');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()`);
  await b.at(q.x, q.y); await b.at(q.x, q.y); await sleep(300); s = await lk('L-02'); check('两秒之内连点两下只算一次', s.t === '查过 2' && log().filter(e => e.t === 'look').length === 2, [s.t, log().length]);
  check('只留最近一条的撤销', await ev(`document.querySelectorAll('#toast [data-lk]').length`) === 1);
  await sleep(2100); await b.at(q.x, q.y); await sleep(300); s = await lk('L-02'); check('过了两秒再点，又是一次', s.t === '查过 3', s.t); await shot('f2-lookup'); check('同一天几次，悬停时写在日期后面', s.tip.includes(today + '（3 次）'), s.tip);
  await click('#toast [data-lk] button', '撤销'); await sleep(350); s = await lk('L-02'); l = log(); check('点撤销：少一次', s.t === '查过 2' && (await toastText()).includes('这一次不算了'), [s.t, await toastText()]);
  check('撤销是追加一条 lookoff，原来的三条都还在', l.filter(e => e.t === 'look').length === 3 && l.filter(e => e.t === 'lookoff').length === 1 && l.at(-1).to === l.filter(e => e.t === 'look').at(-1).id, l.map(e => e.t));
  const g2 = await hdGeo('L-02'); check('数字变来变去，位置和大小都不变', g2 === g1, [g1, g2]);
  await b.go(b.url); await sleep(300); s = await lk('L-02'); check('刷新以后还在', s.t === '查过 2' && s.has, s);
  await editing(true); await click('[data-k="L-03"] > .hd > .lk'); await sleep(300); check('「编辑」开着也一样能点', (await lk('L-03')).t === '查过 1'); await editing(false);
  await click('[data-k="L-02"] > .hd .chip'); check('旁边的标签照旧能点开', await ev(`!!document.querySelector('.menu')`)); await b.key('Escape'); await ev(`document.querySelector('.menu')?.remove()`);
  const out = cli(['lookups', b.file]); check('命令行里看得到：编号和标题，几次、几天、最近哪天', out.includes(`L-02 把 ¬ 往里推  查过 2 次，分在 1 天，最近一次 ${today}`) && out.includes('L-03 画图的例子  查过 1 次'), out);
  const j = JSON.parse(cli(['lookups', b.file, '--json'])); check('--json', j.items.length === 2 && j.items[0].unit === 'L-02' && j.items[0].title === '把 ¬ 往里推' && j.items[0].count === 2 && j.items[0].days === 1 && j.items[0].last === today && j.lost.length === 0, j);
  check('show 这一段也说', cli(['show', b.file, 'L-02']).includes('L-02 把 ¬ 往里推  查过 2 次'));
  /* ⌘Z 撤的是最近做的那一件事。先改过一次标签，再点错一次「查过」：⌘Z 只把这一次「查过」去掉，不去动标签 */
  await click('[data-k="L-03"] > .hd .chip'); await click('.menu button', '必抄'); await sleep(350); const lab = b.read(); check('先改一次标签（正文变了，有得撤销）', lab !== src && lab.includes('### L-03 画图的例子\n标签：必抄') && !!(await b.doc()).undo);
  await sleep(1800); await click('[data-k="L-03"] > .hd > .lk'); await sleep(300); check('再点一次「查过」', (await lk('L-03')).t === '查过 2' && (await toastText()).includes('记下了：L-03 查过一次'));
  let n = log().filter(e => e.t === 'lookoff').length; await b.at(20, 700); await key('z', CMD, 'KeyZ'); await sleep(350);
  check('⌘Z：去掉的是刚才那一次「查过」', (await lk('L-03')).t === '查过 1' && log().filter(e => e.t === 'lookoff').length === n + 1 && (await toastText()).includes('这一次不算了'), [(await lk('L-03')).t, await toastText()]);
  check('⌘Z：更早改的标签没有被撤掉，正文没动', b.read() === lab && (await text('[data-k="L-03"] > .hd .chip')) === '必抄');
  await key('z', CMD, 'KeyZ'); await sleep(400); check('再按一次 ⌘Z：这才轮到改标签', b.read() === src && (await toastText()).includes('撤销了「改标签」'), await toastText());
  /* 反过来：先点「查过」，再改标签。⌘Z 先撤后做的改标签；「查过」的提示还在，再按一次才撤它 */
  await sleep(1200); await click('[data-k="L-03"] > .hd > .lk'); await sleep(300); await click('[data-k="L-03"] > .hd .chip'); await click('.menu button', '必抄'); await sleep(350); n = log().filter(e => e.t === 'lookoff').length;
  await b.at(20, 700); await key('z', CMD, 'KeyZ'); await sleep(400); check('先「查过」后改标签，⌘Z 撤的是改标签', b.read() === src && (await lk('L-03')).t === '查过 2' && log().filter(e => e.t === 'lookoff').length === n, [(await lk('L-03')).t, b.read() === src]);
  await key('z', CMD, 'KeyZ'); await sleep(350); check('再按一次，撤的是那一次「查过」', (await lk('L-03')).t === '查过 1' && log().filter(e => e.t === 'lookoff').length === n + 1 && b.read() === src, (await lk('L-03')).t);
  await ev(`document.querySelectorAll('#toast > *').forEach(e=>e.drop())`); await key('z', CMD, 'KeyZ'); await sleep(300); check('提示不在了、也没有改过正文：⌘Z 什么都不做', (await lk('L-03')).t === '查过 1' && b.read() === src && log().filter(e => e.t === 'lookoff').length === n + 1);
  /* 选字的时候拖到了「查过」上：批注只带选中的字，不把按钮上的字和整行算进去 */
  const sp = await ev(`(()=>{const h=document.querySelector('[data-k="L-02"] > .hd h3');h.scrollIntoView({block:'center'});const w=document.createTreeWalker(h,4);let t;while((t=w.nextNode())&&!t.data.includes('往里推'));const r=document.createRange(),i=t.data.indexOf('往里推');r.setStart(t,i);r.setEnd(t,i+1);const a=r.getBoundingClientRect(),k=document.querySelector('[data-k="L-02"] > .hd > .lk').getBoundingClientRect();return{a:{x:a.left+.5,y:a.top+a.height/2},b:{x:k.left+k.width/2,y:k.top+k.height/2}}})()`);
  await b.drag(sp.a, sp.b); await sleep(200); const picked = await ev(`getSelection().toString().replace(/\u200b/g,'')`); await click('#pop button', '批注'); await type('拖到按钮上了'); await key('Enter', CMD); await sleep(350); const c = await last();
  check('从标题拖到「查过」上再批注：只带选中的字', c && c.text === '拖到按钮上了' && c.unit === 'L-02' && c.pos.st === 'ok' && c.anchor.quote === '往里推' && !c.anchor.quote.includes('查过'), [picked, c && c.anchor]);
  check('拖过去不算点了一次「查过」', (await lk('L-02')).t === '查过 2', (await lk('L-02')).t);
  const rp = await ev(`(()=>{const r=document.querySelector('[data-k="L-01"] tbody tr:nth-child(1)');r.scrollIntoView({block:'center'});const c=r.cells[2].getBoundingClientRect(),l=r.querySelector('.lk').getBoundingClientRect();return{a:{x:c.left+12,y:c.top+c.height/2},b:{x:l.right-3,y:l.top+l.height/2}}})()`);
  await b.at(20, 700); await b.drag(rp.a, rp.b); await sleep(200); await click('#pop button', '批注'); await type('从格子拖到按钮上'); await key('Enter', CMD); await sleep(350); const c2 = await last();
  check('表格里从一格拖到这一行的「查过」上再批注：只带那一格的字，不是整行', c2 && c2.text === '从格子拖到按钮上' && c2.anchor.quote === 'F(1)' && c2.pos.st === 'ok', c2 && c2.anchor);
  const words = await ev(`document.body.innerText+[...document.querySelectorAll('[title]')].map(e=>e.title).join()`); check('页面上只说查过几次，不说人学得怎么样', !/掌握|学会|熟练|得分|连续/.test(words));
  const e = b.errs.filter(x => !/409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
const seed = (rows, f = b.file) => fs.appendFileSync(f.replace(/\.md$/, '.批注.jsonl'), rows.map((r, i) => JSON.stringify({ id: `l-seed-${Date.now()}-${i}`, by: 'user', t: 'look', ...r })).join('\n') + '\n');      /* 直接往这一步自己的批注文件里放记录：两秒之内只算一次，点不出一百多次来 */
await step('lookmany', async () => {                        /* 数字到了三位、分在很多天：位置还是不动，悬停提示不会越来越长；打印时不印 */
  await load3('查过很多'); await editing(false); await b.move(20, 700); const g0 = await hdGeo('L-02'), t0 = await ev(`(()=>{const R=${rect},t=document.querySelector('[data-k="L-01"] table');return JSON.stringify([R(t),...[...t.rows].map(R),...[...t.rows[1].cells].map(R)])})()`);
  const day = i => new Date(Date.UTC(2026, 0, 1 + i, 12)).toISOString();
  seed([...Array(517)].map((_, i) => ({ at: day(i % 12), unit: 'L-02', title: '把 ¬ 往里推' })).concat([...Array(104)].map((_, i) => ({ at: day(i % 3), unit: 'L-01', title: '量词的否定', row: '否定 ∀' }))));
  await b.go(b.url); await sleep(400); await editing(false); await b.move(20, 700); await sleep(150); const s = await lk('L-02');
  check('查过五百多次：显示「查过 517」', s.t === '查过 517' && s.has, s);
  const g1 = await hdGeo('L-02'); check('数字到了三位：标题、标签、正文、按钮都没有挪动，按钮没有被撑宽', g0 === g1, [g0, g1]);
  const t1 = await ev(`(()=>{const R=${rect},t=document.querySelector('[data-k="L-01"] table');return JSON.stringify([R(t),...[...t.rows].map(R),...[...t.rows[1].cells].map(R)])})()`), r = await ev(`document.querySelector('[data-k="L-01"] tbody tr:nth-child(1) .lc .lk').textContent`);
  check('表格里的一行也到了三位：每一格都没有挪动', r === '查过 104' && t0 === t1, [r, t0, t1]);
  const fit = await ev(`JSON.stringify([...document.querySelectorAll('.lk')].map(e=>{const c=e.cloneNode();c.textContent='查过 999';c.classList.add('has');e.before(c);const w=[c.getBoundingClientRect().width,e.getBoundingClientRect().width,c.scrollWidth-c.clientWidth];c.remove();return w}).filter(w=>Math.abs(w[0]-w[1])>.01||w[2]>0))`); check('留的位置放得下「查过 999」', fit === '[]', fit);
  check('分在十二天：悬停提示只列最近十天，前面说还有几天', s.tip.includes('查过 517 次：更早的还有 2 天，最近是 2026-01-03') && s.tip.includes('2026-01-12（43 次）') && !s.tip.includes('2026-01-02') && s.tip.length < 260, s.tip);
  await shot('f2-many'); await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(250);
  check('打印：「查过」一个都不印，记过的也不印', await ev(`document.querySelectorAll('.lk').length>4&&[...document.querySelectorAll('.lk')].every(e=>getComputedStyle(e).display==='none')`), await ev(`[...document.querySelectorAll('.lk')].map(e=>getComputedStyle(e).display).join()`));
  await b.send('Emulation.setEmulatedMedia', { media: '' }); await sleep(150); check('回到屏幕：又看得见', (await lk('L-02')).o === '1');
  const e = b.errs.filter(x => !/409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
const rowGeo = () => ev(`(()=>{const R=${rect},t=document.querySelector('[data-k="D5-01"] table');return JSON.stringify({table:R(t),rows:[...t.rows].map(R),cells:[...t.rows].map(r=>[...r.cells].map(R)),chips:[...t.querySelectorAll('.chip')].map(R),lks:[...t.querySelectorAll('.lk')].map(R)})})()`);
const rowLk = n => ev(`(()=>{const e=document.querySelector('[data-k="D5-01"] tbody tr:nth-child(${n}) .lc .lk');return e&&{t:e.textContent,o:getComputedStyle(e).opacity,first:e.closest('tr').cells[0].innerText.trim()}})()`);
await step('lookrow', async () => {
  await load5('查过行'); await editing(false); const f = new URL(b.url).searchParams.get('f'), src = b.read();
  await click('[data-k="D5-01"] > .hd h5'); await sleep(200);
  check('带「标签」一列的表格：每一行的标签旁边有一个「查过」，表头没有', await ev(`[...document.querySelectorAll('[data-k="D5-01"] tbody td.lc')].every(c=>c.querySelectorAll('.lk').length===1&&c.querySelector('.chip').nextElementSibling.classList.contains('lk'))&&!document.querySelector('[data-k="D5-01"] th .lk')&&document.querySelectorAll('[data-k="D5-01"] td.lc').length===2`));
  const r0 = await heights('[data-k="D5-01"] tr'), r1 = await without(() => heights('[data-k="D5-01"] tr')); check('有没有这个按钮，表格每一行都一样高', r0 === r1, [r0, r1]);
  await b.move(20, 700); await sleep(150); let s = await rowLk(1); check('没查过的时候看不见', s.t === '查过' && s.o === '0', s); const g0 = await rowGeo();
  const rp = await ev(`(()=>{const c=document.querySelector('[data-k="D5-01"] tbody tr:nth-child(1)').cells[0];c.scrollIntoView({block:'center'});const r=c.getBoundingClientRect();return{x:r.left+8,y:r.top+r.height/2}})()`); await b.move(rp.x, rp.y); await sleep(150);
  check('鼠标移到表格的这一行上：这一行的出现，另一行的不出现', (await rowLk(1)).o === '1' && (await rowLk(2)).o === '0', [await rowLk(1), await rowLk(2)]); await b.move(20, 700); await sleep(150);
  await click('[data-k="D5-01"] tbody tr:nth-child(1) .lc .lk'); await sleep(300); s = await rowLk(1); check('点表格里的一行：这一行「查过 1」', s.t === '查过 1' && s.first === '否定 ∀', s);
  check('提示里说的是哪一行', (await toastText()).includes('记下了：D5-01「否定 ∀」这一行 查过一次'), await toastText());
  check('另一行和条目自己没有跟着变', (await rowLk(2)).t === '查过' && (await lk('D5-01')).t === '查过');
  const g1 = await rowGeo(); check('数字出现以后：表格的每一格都没有挪动，行没有变高', g0 === g1, [g0, g1]);
  let l = log(); check('记录里写的是这一行的名字，不是行号', l.length === 1 && l[0].unit === 'D5-01' && l[0].row === '否定 ∀', l); check('正文一个字没动', b.read() === src);
  await click('[data-k="D5-01"] > .hd > .lk'); await sleep(300); check('条目自己另外算', (await lk('D5-01')).t === '查过 1' && (await rowLk(1)).t === '查过 1' && log().length === 2); await shot('f2-row');
  await click('[data-k="D5-01"] tbody tr:nth-child(1) .chip'); await click('.menu button', '必抄'); await sleep(350); check('改了这一行的标签，查过的次数还在这一行', b.read().includes('| 否定 ∀ | $\\neg\\forall x\\,P(x)\\equiv\\exists x\\,\\neg P(x)$ | 必抄 |') && (await rowLk(1)).t === '查过 1');
  let d = await b.doc(), p = d.parts.find(p => p.key === 'D5-01'); await b.api('/api/save', { f, unit: 'D5-01', base: p.hash, text: p.raw.replace('| 否定 ∀ |', '| 新加的一行 | $x$ | |\n| 否定 ∀ |').trimEnd() });
  d = await b.doc(); p = d.parts.find(p => p.key === 'D5-01'); await b.api('/api/save', { f, unit: 'D5-01', base: p.hash, text: p.raw.replace('| 否定 ∀ |', '| 全称的否定 |').trimEnd() }); await b.go(b.url); await sleep(300);
  s = await rowLk(2); check('上面多了一行，这一行又改了名字：次数跟着它', s.t === '查过 1' && s.first === '全称的否定' && (await rowLk(1)).t === '查过' && (await rowLk(3)).t === '查过', [s, await rowLk(1)]);
  d = await b.doc(); p = d.parts.find(p => p.key === 'D5-01'); await b.api('/api/save', { f, unit: 'D5-01', base: p.hash, text: p.raw.split('\n').filter(x => !x.includes('全称的否定')).join('\n').trimEnd() }); await b.go(b.url); await sleep(300);
  check('这一行删掉了：页面上不再显示', await ev(`[...document.querySelectorAll('[data-k="D5-01"] td.lc .lk')].every(e=>e.textContent==='查过')`) && (await lk('D5-01')).t === '查过 1');
  const out = cli(['lookups', b.file]); check('记录没有丢，命令行里单独列出来，说了为什么', out.includes('原处已经不在的') && out.includes('D5-01 量词的否定「全称的否定」这一行（表格的这一行现在没有了）  查过 1 次') && log().filter(e => e.t === 'look').length === 2, out);
  check('show 这一段也列出它', cli(['show', b.file, 'D5-01']).includes('以前记在这一段、原处已经不在的') && cli(['show', b.file, 'D5-01']).includes('「全称的否定」这一行（表格的这一行现在没有了）'));
  check('页面上，这一条的悬停提示里说还有一次对不上的', (await lk('D5-01')).tip.includes('查过 1 次') && (await lk('D5-01')).tip.includes('另有 1 次是以前记在这个编号下面的，现在对不上了') && !(await lk('D5-02')).tip.includes('另有'), (await lk('D5-01')).tip);
  await b.api('/api/undo', { f }); await b.go(b.url); await sleep(300); check('撤销删除：这一行回来，次数也回来', (await rowLk(2)).t === '查过 1' && !cli(['lookups', b.file]).includes('原处已经不在的') && !(await lk('D5-01')).tip.includes('另有'));
  /* 编号在工具外面被挪给了别的条目：原来的次数不能算到现在用这个编号的条目头上 */
  const t = b.read(); await b.write(t.replace('##### D5-02 写成 FOL', '##### D5-03 写成 FOL').replace('##### D5-01 量词的否定', '##### D5-01 新插进来的一条\n标签：待定\n\n新的内容。\n\n##### D5-02 量词的否定')); await b.go(b.url); await sleep(500);
  check('开着「先同意再改」：先问我', (await b.doc()).strict && (await b.doc()).pending.length >= 2, (await b.doc()).pending.map(x => x.key)); for (let i = 0; i < 6 && (await b.doc()).pending.length; i++) await b.api('/api/pending', { f, unit: (await b.doc()).pending[0].key, keep: true }); await b.go(b.url); await sleep(400);      /* 用户把这些改动都留下 */
  const d2 = await b.doc(); check('工具外面：D5-01 现在是新插进来的一条，原来的那一条改成了 D5-02', d2.pending.length === 0 && d2.parts.find(p => p.key === 'D5-01').title === 'D5-01 新插进来的一条' && d2.parts.find(p => p.key === 'D5-02').title === 'D5-02 量词的否定', d2.pending);
  s = await lk('D5-01'); check('新的 D5-01 上不显示别人的次数，悬停时说有对不上的', s.t === '查过' && !s.has && s.tip.includes('另有 2 次是以前记在这个编号下面的'), s);
  check('表格跟着原来那一条去了 D5-02：那里的行也不冒领次数', await ev(`[...document.querySelectorAll('[data-k="D5-02"] td.lc .lk')].length===3&&[...document.querySelectorAll('[data-k="D5-02"] td.lc .lk')].every(e=>e.textContent==='查过')`));
  const out2 = cli(['lookups', b.file]); check('命令行里列在「原处已经不在的」，写着记的时候的标题和现在的标题', out2.includes('D5-01 量词的否定（编号还在，标题换了，现在是「新插进来的一条」）  查过 1 次') && out2.includes('D5-01 量词的否定「全称的否定」这一行（编号还在，标题换了，现在是「新插进来的一条」）  查过 1 次') && !out2.includes('D5-01 新插进来的一条  查过'), out2);
  const e = b.errs.filter(x => !/409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
const tagsOn = sel => ev(`JSON.stringify([...document.querySelectorAll(${JSON.stringify(sel)})].map(e=>e.tagName==='BUTTON'?e.textContent+(e.getAttribute('aria-pressed')==='true'?'✓':''):e.textContent))`);
await step('tags', async () => {
  await load3('快捷标签'); await editing(false); const src = b.read();
  await select('[data-k="L-02"] .bd', '每个量词都要变'); await click('#pop button', '批注'); await sleep(200);
  check('新批注下面有三个快捷标签，都没选', await tagsOn('.card.new .tags .tg') === '["找不到","看不懂","缺一步"]', await tagsOn('.card.new .tags .tg'));
  await click('.card.new .tg', '缺一步'); check('点一下选上', await tagsOn('.card.new .tags .tg') === '["找不到","看不懂","缺一步✓"]'); check('点完标签，光标还在打字框里', await ev(`document.activeElement.tagName==='TEXTAREA'&&!!document.activeElement.closest('.card.new')`));
  await click('.card.new .tg', '找不到'); check('可以选几个', await tagsOn('.card.new .tags .tg') === '["找不到✓","看不懂","缺一步✓"]'); await click('.card.new .tg', '找不到'); check('再点一下去掉', await tagsOn('.card.new .tags .tg') === '["找不到","看不懂","缺一步✓"]'); await click('.card.new .tg', '找不到');
  await key('Escape'); check('只点了标签、没写字，按 Esc 不会把它收走', await ev(`!!document.querySelector('.card.new')`));
  await b.go(b.url); await sleep(400); check('刷新以后，没保存的标签还在', await tagsOn('.card.new .tags .tg') === '["找不到✓","看不懂","缺一步✓"]', await tagsOn('.card.new .tags .tg'));
  await click('.card.new button', '保存'); await sleep(350); let c = await last(); check('只有标签、一个字没写，也存成一条批注', c && c.text === '' && c.tags.join() === '找不到,缺一步' && c.status === 'note' && c.anchor.quote === '每个量词都要变', c);
  await b.at(20, 700); await sleep(250); check('平时卡片上只显示选了的', await tagsOn('.card.com .tags .tg') === '["找不到","缺一步"]', await tagsOn('.card.com .tags .tg')); check('没写字的批注不画一条空话', await ev(`!document.querySelector('.card.com .tx')`)); await shot('f2-tags');
  const at = async () => ev(`(()=>{const r=document.querySelector('.card.com').getBoundingClientRect();return{x:r.left+40,y:r.top+14}})()`); let q = await at(); await b.at(q.x, q.y); await sleep(250);
  check('点开这张卡片：三个标签都在，选了的两个描深', await tagsOn('.card.com.on .tags .tg') === '["找不到✓","看不懂","缺一步✓"]', await tagsOn('.card.com.on .tags .tg'));
  await click('.card.com.on .tg', '看不懂'); await sleep(350); check('后来再添一个', (await last()).tags.join() === '找不到,看不懂,缺一步', (await last()).tags);
  await click('.card.com.on .tg', '找不到'); await sleep(350); c = await last(); check('后来去掉一个', c.tags.join() === '看不懂,缺一步' && await tagsOn('.card.com.on .tags .tg') === '["找不到","看不懂✓","缺一步✓"]', c.tags);
  let l = log(); check('添和去都是追加一行 tag', l.filter(e => e.t === 'tag').length === 2 && l.filter(e => e.t === 'comment').length === 1 && l.find(e => e.t === 'comment').tags.join() === '找不到,缺一步', l.map(e => e.t));
  await click('.card.com.on .tg', '看不懂'); await sleep(350); await click('.card.com.on .tg', '缺一步'); await sleep(350); check('只有标签的批注不能把最后一个也去掉：说一句，标签还在', (await toastText()).includes('去掉就空了') && (await last()).tags.join() === '缺一步', await toastText());
  await b.at(20, 700); await sleep(200); await select('[data-k="L-02"] .bd', '贴着谓词'); await click('#pop button', '批注'); await type('什么叫贴着'); await click('.card.new .tg', '看不懂'); await type('？'); await key('Enter', CMD); await sleep(350);
  c = await last(); check('有字也有标签：点完标签接着打字，⌘↩ 保存', c.text === '什么叫贴着？' && c.tags.join() === '看不懂' && c.anchor.quote === '贴着谓词', c);
  check('有字的卡片：字和标签都在（刚存的这张是点开的，选了的那个描深）', await ev(`(()=>{const c=[...document.querySelectorAll('.card.com')].find(c=>c.innerText.includes('什么叫贴着'));return !!c.querySelector('.tx')&&c.classList.contains('on')&&[...c.querySelectorAll('.tags .tg[aria-pressed="true"]')].map(e=>e.textContent).join()==='看不懂'&&c.querySelectorAll('.tags .tg').length===3})()`));
  check('别的卡片还是只显示选了的', await ev(`[...document.querySelectorAll('.card.com:not(.on) .tags .tg')].map(e=>e.tagName+e.textContent).join()`) === 'SPAN缺一步', await ev(`[...document.querySelectorAll('.card.com:not(.on) .tags .tg')].map(e=>e.tagName+e.textContent).join()`));
  await click('[data-k="L-01"] > .hd .tools button', '批注'); await sleep(200); await click('.card.new .tg', '找不到'); await click('.card.new button', '问 AI'); await sleep(350); c = await last(); check('只点标签也能问 AI', c.status === 'open' && c.tags.join() === '找不到' && c.text === '' && !c.anchor, c);
  const todo = cli(['todo', b.file]); check('AI 在 todo 里看得到标签', todo.includes('用户点的快捷标签：找不到') && todo.includes('[缺一步]') && todo.includes('什么叫贴着？'), todo);
  const out = cli(['lookups', b.file]); check('lookups 里按条目数标签', out.includes('L-01 量词的否定  没有查过的记录  批注上的快捷标签：找不到 1') && out.includes('L-02 把 ¬ 往里推  没有查过的记录  批注上的快捷标签：看不懂 1、缺一步 1'), out);
  await b.at(20, 700); await sleep(200); await click('[data-k="L-03"] > .hd .tools button', '批注'); await sleep(200); await b.at(20, 700); await sleep(350); check('什么都没点没写的空批注，点别处照旧收走', await ev(`!document.querySelector('.card.new')`) && (await b.doc()).comments.length === 3);
  check('正文一个字没动', b.read() === src);
  const e = b.errs.filter(x => !/409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});
await step('lookplain', async () => {                       /* 普通的 Markdown：没有带编号的条目，所以没有「查过」；快捷标签是批注上的，照样能用 */
  const f = b.course + '/普通 查过.md'; fs.writeFileSync(f, '# 笔记\n\n## 第一节\n\n这里有一句话可以选。\n\n| 名称 | 标签 |\n|---|---|\n| 甲 | |\n'); b.file = f; b.url = cli(['open', '--no-browser', f]).trim(); await b.go(b.url); await sleep(300);
  check('普通文件里没有「查过」', await ev(`document.querySelectorAll('.lk').length`) === 0 && await ev(`document.querySelectorAll('#doc .pt').length`) >= 2);
  const r = await b.api('/api/look', { f: new URL(b.url).searchParams.get('f'), unit: '笔记/第一节' }); check('直接去记也不行，说了原因，什么都没写', r.ok === false && r.error.includes('只记在带编号的条目') && !fs.existsSync(f.replace(/\.md$/, '.批注.jsonl')), r);
  await select('[data-k="笔记/第一节"] .bd', '一句话'); await click('#pop button', '批注'); await sleep(200); await click('.card.new .tg', '看不懂'); await click('.card.new button', '保存'); await sleep(350);
  const c = await last(); check('普通文件的批注也能点快捷标签', c && c.tags.join() === '看不懂' && c.text === '', c);
  check('命令行里也数得到', cli(['lookups', f]).includes('笔记/第一节  没有查过的记录  批注上的快捷标签：看不懂 1'), cli(['lookups', f]));
  const e = b.errs.filter(x => !/409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
});

/* ---- 第 15 组：数标签、过标签 ---- */
const sampleText = f => fs.readFileSync(new URL('./' + f, import.meta.url), 'utf8');
const loadText = async (n, t) => { b.file = `${b.course}/${n}.md`; fs.writeFileSync(b.file, t); b.url = cli(['open', '--no-browser', b.file]).trim(); await b.go(b.url); await sleep(300); await ev(`window.__kd=[];addEventListener('keydown',e=>__kd.push(e.key+':'+e.defaultPrevented))`); b.errs.length = 0; };      /* __kd：每个按键最后有没有被页面用掉 */
const labOf = async k => (await b.doc()).parts.find(p => p.key === k).label, counts = async () => (await b.doc()).counts;
/* 页面现在显示的：带标签按钮的标题就是条目；没被筛掉、看得见的算显示着 */
const onPage = `(()=>{const vis=e=>!e.closest('.off')&&e.offsetHeight>0,chips=[...document.querySelectorAll('#doc .pt > .hd > .chip')];return{items:chips.filter(vis).length,rows:[...document.querySelectorAll('#doc tr[data-lab]')].filter(vis).length,own:Object.fromEntries(['必抄','待定','可删'].map(l=>[l,chips.filter(c=>c.textContent===l).length])),btn:[...document.querySelectorAll('#live .seg button')].map(b=>+b.dataset.n),drawn:[...document.querySelectorAll('#live .seg button')].map(b=>getComputedStyle(b,'::after').content.replace(/"/g,'')).join()}})()`;
const tocN = t => ev(`(()=>{const e=[...document.querySelectorAll('#toc button')].find(e=>e.textContent.replace(/\\s+/g,'').includes(${JSON.stringify(t.replace(/\s+/g, ''))}));return e&&{n:e.dataset.n||'',drawn:getComputedStyle(e,'::after').content.replace(/"/g,''),title:e.title}})()`);
const rv = () => ev(`(()=>{const e=document.querySelector('#rv'),c=document.querySelector('.rvc'),v=__mdnote.S.rv,r=c&&c.getBoundingClientRect(),br=e.getBoundingClientRect();return{open:!e.hidden&&e.offsetHeight>0,text:(e.querySelector('.rvp')||{}).textContent||'',name:(e.querySelector('.rvn')||{}).textContent||'',cur:v.cur?v.cur.k+(v.cur.row===null?'':':'+v.cur.row):'',mark:c?(c.dataset.k||'tr:'+c.dataset.l.split(',')[0]):'',marks:document.querySelectorAll('.rvc').length,seen:!!r&&r.top>=40&&r.top<br.top-30,pressed:(document.querySelector('#live .rvb')||{getAttribute:()=>''}).getAttribute('aria-pressed'),asks:[...e.querySelectorAll('.rva')].map(a=>a.textContent)}})()`);
const VK = { ' ': 32, ArrowLeft: 37, ArrowRight: 39, ArrowDown: 40, Escape: 27, Enter: 13 }, ALT = 1, CTRL = 2, SHIFT = 8;
/* 真的按一下键。o.modifiers：按着哪个修饰键；o.autoRepeat：按住不放时连发的那种；o.wait：按完等多久 */
const hit = async (k, o = {}) => { const base = { key: k, code: k === ' ' ? 'Space' : /^\d$/.test(k) ? 'Digit' + k : k, windowsVirtualKeyCode: VK[k] || k.toUpperCase().charCodeAt(0), modifiers: o.modifiers || 0 }; await b.send('Input.dispatchKeyEvent', { type: k.length === 1 && !o.modifiers ? 'keyDown' : 'rawKeyDown', ...base, ...(k.length === 1 && !o.modifiers ? { text: k } : {}), autoRepeat: !!o.autoRepeat }); await b.send('Input.dispatchKeyEvent', { type: 'keyUp', ...base }); await sleep(o.wait ?? 380); };
const used = async () => { const x = await ev(`__kd.splice(0).join()`); return x; };
const openBar = async () => { await click('#live button', '过标签'); await sleep(350); };

await step('counts', async () => {
  await b.size(1400); await loadText('数 三级', sampleText('sample.md'));
  let c = await counts(), p = await ev(onPage);
  check('按钮上有数：全部 4、必抄 2、待定 1、可删 1', p.btn.join() === '4,2,1,1' && p.drawn === '4,2,1,1', p);
  check('数是服务数的，和页面上画出来的标签一样', JSON.stringify(c.items) === JSON.stringify(p.own) && p.btn[0] === p.items, [c.items, p.own]);
  check('按钮上的字没有变（数是画在后面的）', await ev(`[...document.querySelectorAll('#live .seg button')].map(b=>b.textContent).join()`) === '全部,必抄,待定,可删');
  const tips = await ev(`[...document.querySelectorAll('#live .seg button')].map(b=>b.title)`);
  check('鼠标停上去：说明里有表格行的数，和自己写了标签的行数', tips[0].includes('一共 4 条') && tips[0].includes('3 行') && tips[0].includes('自己写了标签的 1 行') && tips[1].includes('有 2 行') && tips[1].includes('自己写了「必抄」的 0 行') && tips[3].includes('自己写了「可删」的 1 行'), tips);
  check('显示的条数和条目数不一样时，说明里讲清楚', tips[3].includes('按「可删」看时显示 2 条') && !tips[1].includes('看时显示'), [tips[1], tips[3]]);
  let L = await tocN('L Logic'), P = await tocN('P Probability');
  check('目录：模块后面是还有几条待定，说明里三个数都有', L.n === '1' && L.drawn === '1' && L.title === 'L · Logic\n必抄 1 · 待定 1 · 可删 1', L);
  check('目录：没有待定的模块不写数，说明里照样有', P.n === '' && P.drawn !== '0' && P.title.endsWith('必抄 1 · 待定 0 · 可删 0'), P);
  check('目录：条目那一行没有数', (await tocN('贝叶斯')).n === '' && (await tocN('贝叶斯')).title === 'P-01 贝叶斯');
  await click('[data-k="P-01"] > .hd .chip'); await click('.menu button', '待定'); await sleep(400); p = await ev(onPage); P = await tocN('P Probability');
  check('改了标签，按钮和目录里的数马上跟着变', p.btn.join() === '4,1,2,1' && P.n === '1' && P.title.endsWith('必抄 0 · 待定 1 · 可删 0'), [p.btn, P]);
  await click('[data-k="L-01"] > .hd .chip'); await click('.menu button', '待定'); await sleep(400); c = await counts();
  check('行没写标签就跟着条目：条目改成待定，两行也算待定', JSON.stringify(c.rows) === JSON.stringify({ 必抄: 0, 待定: 2, 可删: 1 }) && JSON.stringify(c.rows_own) === JSON.stringify({ 必抄: 0, 待定: 0, 可删: 1 }), c);
  const said = JSON.parse(cli(['labels', '--json', b.file])); p = await ev(onPage);
  check('mdnote labels 说的和页面上的一样', said.total === 4 && Object.values(said.items).join() === p.btn.slice(1).join() && JSON.stringify(said.groups.map(g => [g.code, g.items['待定']])) === '[["L",2],["P",1]]', said);
  check('mdnote labels 只读', cli(['labels', b.file]).startsWith('条目一共 4 条：必抄 0，待定 3，可删 1') && b.read().includes('### L-01 量词的否定\n标签：待定'));
  await shot('p1-counts');
  /* 五级的小抄：模块和题型都有数，分类（知识点、易错）没有 */
  await loadText('数 五级', deep());
  const t5 = { A: await tocN('A 智能体'), A1: await tocN('A1 选 agent'), D: await tocN('D 逻辑'), D4: await tocN('D4 小论域'), D5: await tocN('D5 英文'), E1: await tocN('E1 联合表') };
  check('五级：模块和题型后面各有自己的数', t5.A.n === '1' && t5.A1.n === '1' && t5.D.n === '1' && t5.D5.n === '1' && t5.E1.n === '2' && t5.D5.title.endsWith('必抄 1 · 待定 1 · 可删 0'), t5);
  check('五级：只有题目、没有条目的题型不写数', t5.D4.n === '' && t5.D4.title === 'D4 · 小论域展开', t5.D4);
  await click('#toc button', 'D5'); await sleep(300); const kind = await tocN('知识点');
  check('五级：知识点这类分类不写数', !kind || kind.n === '', kind);
  for (const w of [1400, 1181, 1100, 961, 800, 390]) { await b.size(w); await sleep(250); check(`${w} 宽：顶栏多了数和「过标签」也不左右滚动`, await ev('document.documentElement.scrollWidth<=innerWidth'), await ev('document.documentElement.scrollWidth')); }
  await b.size(1240);
  await loadText('数 普通', '# 笔记\n\n## 一\n\n字\n\n## 二\n\n字\n');
  check('普通的 MD：没有标签按钮，没有「过标签」，目录里没有数', await ev(`!document.querySelector('#live .seg')&&!document.querySelector('#live .rvb')&&![...document.querySelectorAll('#toc button')].some(b=>b.dataset.n)`));
});

await step('pin', async () => {
  /* 钉住：每个样例、每个标签，页面筛出来的条数和行数，就是服务数的。留下什么的规矩在 render.js，数在 Python，两边不能各说各的 */
  for (const f of ['sample.md', 'sample5.md', 'wide.md', 'hostile.md']) {
    await loadText('钉 ' + f.replace('.md', ''), sampleText(f));
    const c = await counts(), all = await ev(onPage), total = Object.values(c.items).reduce((a, x) => a + x, 0);
    check(`${f}：全部 = 条目总数，每个标签的条数 = 页面上画着这个标签的条目`, all.items === total && all.btn[0] === total && JSON.stringify(all.own) === JSON.stringify(c.items) && all.rows === Object.values(c.rows).reduce((a, x) => a + x, 0), [all, c.items, c.rows]);
    for (const l of ['必抄', '待定', '可删']) {
      await click('#live .seg button', l); await sleep(250);
      const p = await ev(onPage);
      check(`${f}：按「${l}」看，显示的条数 = 服务数的`, p.items === c.shown[l], [p.items, c.shown[l]]);
      check(`${f}：按「${l}」看，显示的行数 = 服务数的`, p.rows === c.rows[l], [p.rows, c.rows[l]]);
      check(`${f}：按钮上「${l}」的数 = 自己是这个标签的条目`, p.btn[['必抄', '待定', '可删'].indexOf(l) + 1] === c.items[l], [p.btn, c.items]);
    }
    await click('#live .seg button', '全部'); await sleep(150);
  }
});

await step('reviewbar', async () => {
  await b.size(1400); await loadText('过 五级', deep()); const orig5 = b.read();
  let s = await rv(); check('「过标签」一开始关着', !s.open && s.pressed === 'false' && s.marks === 0, s);
  await openBar(); s = await rv();
  check('点「过标签」：出来一条，从第一条待定开始', s.open && s.text === '待定 4 条 · 第 1 条' && s.cur === 'A1-01' && s.name === 'A1-01 五种类型' && s.pressed === 'true', s);
  check('现在这一条框起来了，只框一条，滚到了眼前', s.mark === 'A1-01' && s.marks === 1 && s.seen, s);
  check('这一条上有五个按钮和两个开关，没有一次定好几条的', await ev(`[...document.querySelectorAll('#rv button')].map(b=>b.firstChild.textContent).join()`) === '必抄,可删,先留着,上一条,下一条,也过表格行,关' && await ev(`!/全部|所有|都/.test(document.querySelector('#rv').textContent)`), await text('#rv'));
  check('「也过表格行」默认关着', await ev(`document.querySelector('#rv .rvr').getAttribute('aria-pressed')`) === 'false');
  check('第一条：上一条点不了', await ev(`[...document.querySelectorAll('#rv button')].find(b=>b.textContent.startsWith('上一条')).disabled`));
  await click('#rv button', '下一条'); await sleep(350); s = await rv(); check('下一条：到第 2 条，滚过去', s.text === '待定 4 条 · 第 2 条' && s.mark === 'D5-02' && s.seen && s.marks === 1, s);
  await click('#rv button', '先留着'); await sleep(350); s = await rv(); check('先留着：什么都不改，到第 3 条', s.text === '待定 4 条 · 第 3 条' && s.mark === 'E1-01' && b.read() === orig5, s);
  await click('#rv button', '上一条'); await sleep(350); s = await rv(); check('上一条：回到第 2 条', s.text === '待定 4 条 · 第 2 条' && s.mark === 'D5-02' && s.seen, s);
  await click('#rv button', '必抄'); await sleep(450); s = await rv();
  check('点必抄：只改这一条', b.read() === orig5.replace('##### D5-02 写成 FOL\n标签：待定', '##### D5-02 写成 FOL\n标签：必抄'), b.read().length - orig5.length);
  check('定了以后接着看下一条待定：还是第 2 条，一共少了一条', s.text === '待定 3 条 · 第 2 条' && s.mark === 'E1-01' && s.seen, s);
  check('这是一次能撤销的改动：下面有「撤销」，顶栏也有', (await text('#toast')).includes('D5-02：必抄') && (await text('#toast')).includes('撤销') && (await text('#live')).includes('撤销「改标签」'), await text('#toast'));
  check('按钮和目录里的数跟着变', (await ev(onPage)).btn.join() === '5,2,3,0' && (await tocN('D5 英文')).n === '');
  await click('#toast button', '撤销'); await sleep(450); s = await rv();
  check('撤销：文件一字不差地回去', b.read() === orig5);
  check('撤销以后回到刚才那一条', s.text === '待定 4 条 · 第 2 条' && s.mark === 'D5-02' && s.seen, s);
  await click('#rv button', '可删'); await sleep(450); check('点可删', await labOf('D5-02') === '可删' && (await rv()).text === '待定 3 条 · 第 2 条');
  await click('#rv button', '下一条'); await sleep(350); s = await rv(); check('到最后一条：下一条点不了', s.text === '待定 3 条 · 第 3 条' && s.mark === 'E1-02' && await ev(`[...document.querySelectorAll('#rv button')].find(b=>b.textContent.startsWith('下一条')).disabled`), s);
  await click('#rv button', '先留着'); await sleep(300); s = await rv(); check('最后一条再往后：不动，说一声', s.text === '待定 3 条 · 第 3 条' && (await text('#toast')).includes('后面没有待定的了'), [s, await text('#toast')]);
  await click('#rv button', '必抄'); await sleep(450); s = await rv(); check('定了最后一条：停在现在的最后一条', s.text === '待定 2 条 · 第 2 条' && s.mark === 'E1-01', s);
  await click('#live button', '撤销'); await sleep(450); s = await rv(); check('顶栏的撤销也一样：一次只撤一条，回到那一条', await labOf('E1-02') === '待定' && await labOf('D5-02') === '可删' && s.text === '待定 3 条 · 第 3 条' && s.mark === 'E1-02', s);
  /* 别处改了标签，这一条跟着走 */
  await click('[data-k="D5-02"] > .hd .chip'); await click('.menu button', '待定'); await sleep(450); s = await rv(); check('在标题旁把刚定的那条改回待定：数回到 4 条', s.text.startsWith('待定 4 条'), s);
  /* 按标签看着的时候 */
  await click('#live .seg button', '必抄'); await sleep(300); const hid = (await rv()).cur, was = b.read(); s = await rv(); check('正按「必抄」看：现在这条待定的被筛掉了，看不见', !s.seen && await ev(`document.querySelector('.rvc').offsetHeight===0`), s);
  await click('#rv button', '必抄'); await sleep(450); s = await rv();
  check('看不见的条目不定：先回到「全部」把它放到眼前，说一声', b.read() === was && s.cur === hid && s.seen && await ev(`__mdnote.S.filter===''`) && (await text('#toast')).includes('再定一次'), [s, await text('#toast')]);
  check('筛选是它换掉的，也说了一声', (await text('#toast')).includes('按「必抄」看时这一条不显示，先回到「全部」'), await text('#toast'));
  await click('#live .seg button', '必抄'); await sleep(300); await click('#rv button', '上一条'); await sleep(400); s = await rv();
  check('正按「必抄」看时翻到上一条：也先回到「全部」把它放出来', s.seen && s.cur !== hid && await ev(`__mdnote.S.filter===''&&document.querySelector('.rvc').offsetHeight>0`), s);
  await ev('scrollTo(0,0)'); await sleep(150); const far = (await rv()).cur; s = await rv(); check('自己滚到别处去了：这一条不在眼前', !s.seen && far !== 'A1-01', s);
  await click('#rv button', '可删'); await sleep(450); s = await rv(); check('不在眼前的条目不定：先滚回来', b.read() === was && s.cur === far && s.seen, s);
  await click('#rv button', '可删'); await sleep(450); check('看到了再点一次才定', await labOf(far) === '可删'); await click('#live button', '撤销'); await sleep(450); check('撤销', b.read() === was);
  await click('#live .seg button', '待定'); await sleep(300); const k0 = (await rv()).cur; await click('#rv button', '必抄'); await sleep(450); s = await rv();
  check('正按「待定」看：定了的那条先变灰，不突然消失；接着看下一条', await ev(`document.querySelector('[data-k="${k0}"]').classList.contains('stale')&&document.querySelector('[data-k="${k0}"]').offsetHeight>0`) && s.cur !== k0 && s.seen, [k0, s]);
  await click('#live button', '撤销'); await sleep(400); await click('#live .seg button', '全部'); await sleep(200);
  /* 关掉、再打开 */
  const at = (await rv()).cur; await click('#rv button', '关'); await sleep(250); s = await rv(); check('点「关」：这一条收走，框也没了', !s.open && s.marks === 0 && s.pressed === 'false', s);
  await openBar(); s = await rv(); check('没动地方就再打开：接着刚才那一条', s.open && s.cur === at && at !== 'A1-01' && s.seen, [at, s]);
  await click('#rv button', '关'); await sleep(250); await ev('scrollTo(0,0)'); await sleep(150); await openBar(); s = await rv();
  check('滚回最上面再打开：从现在读的地方开始，不跳回上次那一条', s.open && s.cur === 'A1-01' && s.text === '待定 4 条 · 第 1 条' && s.seen, [at, s]);
  await shot('p2-review');
  /* 打印时不印这一条 */
  await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(250);
  check('打印：不印这一条，也不印那个框', await ev(`getComputedStyle(document.querySelector('#rv')).display==='none'&&getComputedStyle(document.querySelector('.rvc')).outlineStyle==='none'`));
  await b.send('Emulation.setEmulatedMedia', { media: '' }); await sleep(150);
  for (const w of [1181, 961, 800, 390]) { await b.size(w); await sleep(250); check(`${w} 宽：这一条开着也不左右滚动，按钮都在窗口里`, await ev('document.documentElement.scrollWidth<=innerWidth') && await ev(`[...document.querySelectorAll('#rv button')].every(b=>{const r=b.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth&&r.bottom<=innerHeight})`), await ev('document.documentElement.scrollWidth')); }
  await b.size(1400); await sleep(200);
  /* 一条待定都没有 */
  for (let i = 0; i < 6 && (await rv()).cur; i++) { await click('#rv button', '必抄'); await sleep(420); }
  s = await rv(); check('都定完了：说没有待定的了，不自己关', s.open && s.text.startsWith('没有待定的条目了') && s.marks === 0 && (await ev(onPage)).btn[2] === 0, s);
  /* 换文件、回首页 */
  await click('#bar .name'); await click('.menu button', '回到首页'); await sleep(350); check('回到首页：这一条不跟过去', await ev(`getComputedStyle(document.querySelector('#rv')).display==='none'||document.querySelector('#rv').hidden`));
  check('回到首页：它是真的关了，不只是看不见', await ev(`__mdnote.S.rv.on===false&&__mdnote.S.rv.cur===null&&!document.documentElement.classList.contains('rv')`), await ev(`JSON.stringify([__mdnote.S.rv.on,document.documentElement.className])`));
  await used(); for (const k of ['1', '3', ' ', 'ArrowRight', 'ArrowLeft']) await hit(k, { wait: 90 }); check('首页上这几个键没人拦', !(await used()).includes('true'));
  await loadText('过 三级', sampleText('sample.md')); s = await rv(); check('打开别的文件：一开始也是关着的', !s.open && s.marks === 0, s);
  check('全程没有报错', b.errs.length === 0, b.errs);
});

await step('reviewkeys', async () => {
  await b.size(1400); await loadText('键 五级', deep()); const orig5 = b.read(), same = () => b.read() === orig5;
  /* 关着的时候：这几个键和平时一样，什么都不定 */
  for (const k of ['1', '3', ' ', 'ArrowRight', 'ArrowLeft', 'Escape']) await hit(k, { wait: 120 });
  check('关着：按 1、3、空格、左右、Esc，什么都不改，也不打开', same() && !(await rv()).open);
  check('关着：这些键页面一个都不拦', (await used()) === '1:false,3:false, :false,ArrowRight:false,ArrowLeft:false,Escape:false');
  await ev('scrollTo(0,0)'); await hit(' ', { wait: 500 }); check('关着：空格照常往下翻页', await ev('scrollY') > 200, await ev('scrollY')); await ev('scrollTo(0,0)'); await used();
  /* 开着 */
  await openBar(); let s = await rv(); check('开着：从第 1 条开始', s.text === '待定 4 条 · 第 1 条' && s.mark === 'A1-01', s);
  await hit('ArrowRight'); s = await rv(); check('→：下一条', s.text === '待定 4 条 · 第 2 条' && s.mark === 'D5-02' && s.seen, s);
  await hit('ArrowLeft'); s = await rv(); check('←：上一条', s.text === '待定 4 条 · 第 1 条' && s.mark === 'A1-01', s);
  await hit(' '); s = await rv(); check('空格：先留着，看下一条，什么都不改', s.text === '待定 4 条 · 第 2 条' && same(), s);
  check('开着：空格和左右键被这一条用掉，页面不跟着滚', (await used()) === 'ArrowRight:true,ArrowLeft:true, :true');
  await hit('1', { wait: 450 }); s = await rv(); check('1：必抄，只改这一条，接着看下一条', b.read() === orig5.replace('##### D5-02 写成 FOL\n标签：待定', '##### D5-02 写成 FOL\n标签：必抄') && s.text === '待定 3 条 · 第 2 条' && s.mark === 'E1-01', s);
  await hit('z', { modifiers: CMD, wait: 450 }); s = await rv(); check('⌘Z 照常能用：撤销这一次，回到那一条', same() && s.text === '待定 4 条 · 第 2 条' && s.mark === 'D5-02', s);
  await hit('3', { wait: 450 }); check('3：可删', await labOf('D5-02') === '可删' && (await rv()).mark === 'E1-01'); await hit('z', { modifiers: CMD, wait: 450 }); check('再撤销', same());
  await used();
  /* 按住不放：定标签的键不连发 */
  await hit('1', { autoRepeat: true, wait: 300 }); await hit('3', { autoRepeat: true, wait: 300 }); await hit(' ', { autoRepeat: true, wait: 300 }); s = await rv();
  check('按住不放连发出来的 1、3、空格：不定，也不跳', same() && s.text === '待定 4 条 · 第 2 条', s);
  check('连发的空格照样不让页面滚', (await used()).endsWith(' :true'));
  await hit('ArrowRight', { autoRepeat: true }); s = await rv(); check('左右键按住可以连着翻', s.text === '待定 4 条 · 第 3 条', s); await hit('ArrowLeft');
  /* 按着 ⌘ ⌃ ⌥ ⇧ */
  await used();
  for (const m of [CMD, CTRL, ALT, SHIFT]) for (const k of ['1', '3', ' ', 'ArrowRight']) await hit(k, { modifiers: m, wait: 90 });
  s = await rv(); check('按着 ⌘、⌃、⌥、⇧ 的时候：一个都不管', same() && s.text === '待定 4 条 · 第 2 条', s);
  check('带 ⌘ ⌃ ⌥ 的键原样放过去，快捷键不受影响', !(await used()).includes('true'));
  /* 正在打字 */
  await click('#bar input'); for (const k of ['1', '3', ' ', '1']) await hit(k, { wait: 90 }); s = await rv();
  check('在「查找」里打字：字进了输入框，标签不动，这一条不跳', await ev(`document.querySelector('#bar input').value`) === '13 1' && same() && s.text === '待定 4 条 · 第 2 条', [await ev(`document.querySelector('#bar input').value`), s]);
  await hit('Escape', { wait: 200 }); check('在输入框里按 Esc：这一条不关', (await rv()).open); await ev(`(i=>{i.value='';i.blur()})(document.querySelector('#bar input'))`); await sleep(150); await used();
  await click('[data-k="D5-02"] > .hd .tools button', '批注'); await sleep(250); for (const k of ['1', '3', ' ']) await hit(k, { wait: 90 });
  check('在批注框里打字：也一样', await ev(`document.activeElement.tagName==='TEXTAREA'&&document.activeElement.value`) === '13 ' && same() && (await rv()).text === '待定 4 条 · 第 2 条', await ev(`document.activeElement.value`));
  /* 输入法正在组字 */
  await b.send('Input.imeSetComposition', { text: 'bi chao', selectionStart: 7, selectionEnd: 7 }); await sleep(120); for (const k of ['1', '3', ' ']) await hit(k, { wait: 90 });
  check('拼音没打完时按 1、3、空格：标签不动', same() && (await rv()).text === '待定 4 条 · 第 2 条');
  await b.send('Input.insertText', { text: '' }); await sleep(120); await ev(`(t=>{t.value='';t.dispatchEvent(new Event('input'))})(document.activeElement)`); await hit('Escape', { wait: 300 }); s = await rv();
  check('在批注框里按 Esc：归批注框（空的批注收走），这一条还开着', s.open && await ev(`!document.querySelector('.card.new')&&document.activeElement.tagName!=='TEXTAREA'&&!__mdnote.S.ime`), await ev(`[...document.querySelectorAll('.card')].map(c=>c.className).join()+' '+document.activeElement.tagName`));
  const fake = (k, more) => ev(`(()=>{const e=new KeyboardEvent('keydown',{key:${JSON.stringify(k)},bubbles:true,cancelable:true,${more.startsWith('{') ? '' : more}});${more.startsWith('{') ? `Object.defineProperty(e,'keyCode',${more});` : ''}document.body.dispatchEvent(e);return e.defaultPrevented})()`);
  const c1 = await fake('1', 'isComposing:true'), c2 = await fake('3', '{get:()=>229}'), c3 = await fake(' ', 'isComposing:true'); await sleep(350);
  check('组字中的按键（isComposing、keyCode 229）：不定，也不拦', !c1 && !c2 && !c3 && same() && (await rv()).text === '待定 4 条 · 第 2 条', [c1, c2, c3, await rv()]);
  const c4 = await fake('ArrowRight', 'isComposing:false'); await sleep(350); s = await rv(); check('同样的按键不在组字时是管用的（上面那几项不是白测）', c4 && s.text === '待定 4 条 · 第 3 条', [c4, s]); await hit('ArrowLeft');
  /* 焦点在按钮上：空格本来就是按下那个按钮，不能再多跳一条 */
  await ev(`[...document.querySelectorAll('#rv button')].find(b=>b.textContent.startsWith('必抄')).focus()`); await hit(' ', { wait: 500 }); s = await rv();
  check('焦点在「必抄」上按空格：按下的是它，只定一条，不多跳', await labOf('D5-02') === '必抄' && await labOf('E1-01') === '待定' && s.text === '待定 3 条 · 第 2 条' && s.mark === 'E1-01', s);
  await hit('z', { modifiers: CMD, wait: 450 }); check('撤销回来', same());
  /* Esc：前面有东西时先归它 */
  await used(); await click('[data-k="D5-02"] > .hd .chip'); await sleep(150); await hit('1', { wait: 250 });
  check('标签的小菜单开着：1 不归这一条管', same() && await ev(`!!document.querySelector('.menu')`));
  await hit('Escape', { wait: 250 }); s = await rv(); check('小菜单开着按 Esc：只关菜单，这一条还在', s.open && await ev(`!document.querySelector('.menu')`), s);
  await select('[data-k="D5-02"] .bd', '先定外层'); await hit('Escape', { wait: 250 }); s = await rv(); check('选了字、小条开着按 Esc：只收小条', s.open && await ev(`document.querySelector('#pop').hidden`), s);
  await b.api('/api/comment', { f: fid(), unit: 'D5-02', text: '自己记一笔' }); await ev('__mdnote.refresh()'); await sleep(500); await click('.card.com'); await sleep(250);
  check('选中了一张批注卡', await ev(`!!__mdnote.S.active`)); await hit('Escape', { wait: 250 }); s = await rv(); check('选中批注卡时按 Esc：先放开卡片，这一条还在', s.open && await ev(`!__mdnote.S.active`), s);
  await hit('Escape', { wait: 300 }); s = await rv(); check('前面什么都没有了，再按 Esc：关掉这一条', !s.open && s.marks === 0 && s.pressed === 'false', s);
  await hit('1', { wait: 250 }); await hit('3', { wait: 250 }); check('关掉以后 1 和 3 又不管用了', b.read() === orig5);
  check('全程没有报错', b.errs.length === 0, b.errs);
});

await step('reviewask', async () => {
  await b.size(1400); await loadText('议 五级', deep()); const orig5 = b.read();
  const a = /s-[\w-]+/.exec(cli(['label', '--by', 'claude', b.file, 'D5-02', '必抄', '--why', '考试常考']))[0], r = /s-[\w-]+/.exec(cli(['label', '--by', 'codex', b.file, 'D5-01', '可删', '--row', '否定 ∀', '--why', '这一行用不上']))[0], e = /s-[\w-]+/.exec(cli(['label', '--by', 'claude', b.file, 'E1-01', '可删', '--why', '太简单']))[0];
  await b.go(b.url); await sleep(400); await ev(`window.__kd=[];addEventListener('keydown',e=>__kd.push(e.key+':'+e.defaultPrevented))`);
  check('AI 提了标签建议：数不变，文件不变', (await ev(onPage)).btn.join() === '5,1,4,0' && b.read() === orig5);
  await openBar(); let s = await rv(); check('第 1 条没有建议：不多出一行', s.mark === 'A1-01' && s.asks.length === 0, s);
  await hit('ArrowRight'); s = await rv();
  check('到有建议的那一条：建议和理由都在这一条上', s.mark === 'D5-02' && s.asks.length === 1 && s.asks[0].includes('Claude 建议改成「必抄」：考试常考') && s.asks[0].includes('接受') && s.asks[0].includes('退回'), s);
  await hit('Enter', { wait: 300 }); await hit(' ', { wait: 350 }); await hit('ArrowLeft', { wait: 350 });
  check('键盘接受不了建议：回车没用，空格只是先留着', (await b.doc()).suggestions.length === 3 && b.read() === orig5);
  s = await rv(); check('回到这一条，建议还在', s.mark === 'D5-02' && s.asks.length === 1, s);
  await click('#rv .rva button', '接受'); await sleep(500); s = await rv();
  check('点「接受」：只接受这一条建议，标签改了', b.read() === orig5.replace('##### D5-02 写成 FOL\n标签：待定', '##### D5-02 写成 FOL\n标签：必抄') && (await b.doc()).suggestions.map(x => x.id).sort().join() === [r, e].sort().join(), (await b.doc()).suggestions.map(x => x.id));
  check('接受以后接着看下一条；它自己的建议还等着', s.text === '待定 3 条 · 第 2 条' && s.mark === 'E1-01' && s.asks.length === 1 && s.asks[0].includes('太简单'), s);
  await click('#toast button', '撤销'); await sleep(500); s = await rv();
  check('接受也能撤销：文件回去，建议回来，回到那一条', b.read() === orig5 && (await b.doc()).suggestions.length === 3 && s.mark === 'D5-02' && s.asks.length === 1, s);
  await click('#rv .rva button', '退回'); await sleep(500); s = await rv();
  check('点「退回」：标签不动，建议退回去了，这一条不跳', b.read() === orig5 && (await b.doc()).suggestions.map(x => x.id).sort().join() === [r, e].sort().join() && s.mark === 'D5-02' && s.asks.length === 0 && s.text === '待定 4 条 · 第 2 条', s);
  check('AI 那边看得到被退回了', cli(['todo', b.file]).includes(a), cli(['todo', b.file]).slice(0, 300));
  /* 行上的建议：不过表格行时，列在它所在的条目上。D5-01 是必抄，先在标题旁改成待定，它才进队 */
  await click('[data-k="D5-01"] > .hd .chip'); await click('.menu button', '待定'); await sleep(450); await hit('ArrowLeft'); s = await rv();
  check('表格行上的建议列在条目这里，说清楚是哪一行', s.mark === 'D5-01' && s.asks.length === 1 && s.asks[0].includes('Codex 建议把表格里「否定 ∀」这一行改成「可删」：这一行用不上'), s);
  await click('#rv .rva button', '接受'); await sleep(500); s = await rv();
  check('提出以后这一段又改过：第一次点「接受」先不改，按钮变成「看过了，接受」', (await b.doc()).suggestions.some(x => x.id === r) && s.asks.length === 1 && s.asks[0].includes('看过了，接受'), s);
  await click('#rv .rva button', '看过了，接受'); await sleep(500); s = await rv();
  check('再点一次才接受：只改那一行，条目还是待定，这一条不跳', (await b.doc()).counts.row_labels['D5-01'].map(x => x[1] + (x[2] ? '!' : '')).join() === '可删!,可删!' && await labOf('D5-01') === '待定' && s.mark === 'D5-01' && s.asks.length === 0, [(await b.doc()).counts.row_labels, s]);
  check('全程没有报错（那一次「再点一次」是服务说的 409，不算）', b.errs.filter(x => !/409.*\/api\/decide/.test(x)).length === 0, b.errs);
});

await step('reviewrows', async () => {
  /* D5-01 是必抄，表里第一行没写（跟着条目），第二行改成自己写的待定 */
  const text = deep().replace('\\forall x\\,\\neg P(x)$ | 可删 |', '\\forall x\\,\\neg P(x)$ | 待定 |'); await b.size(1400); await loadText('行 五级', text);
  check('样例改好了：有一行自己写了待定', b.read() !== deep() && (await counts()).rows['待定'] === 1, await counts());
  await openBar(); let s = await rv(); check('不过表格行时：只数条目', s.text === '待定 4 条 · 第 1 条', s);
  await click('#rv button', '也过表格行'); await sleep(300); s = await rv();
  check('打开「也过表格行」：待定的行也进来，条和行分开数', s.text === '待定 4 条 + 1 行 · 第 1 个' && await ev(`document.querySelector('#rv .rvr').getAttribute('aria-pressed')`) === 'true', s);
  await hit('ArrowRight'); s = await rv(); const line = (await counts()).row_labels['D5-01'][1][0];
  check('下一个就是那一行：框的是这一行，名字里说清楚', s.cur === 'D5-01:' + line && s.mark === 'tr:' + line && s.marks === 1 && s.seen && s.name.startsWith('D5-01 表格里的一行：否定 ∃') && s.text === '待定 4 条 + 1 行 · 第 2 个', s); await shot('p3-rows');
  const before = b.read(); await hit('1', { wait: 450 }); s = await rv();
  check('1：只改这一行的标签', b.read() === before.replace('\\forall x\\,\\neg P(x)$ | 待定 |', '\\forall x\\,\\neg P(x)$ | 必抄 |') && await labOf('D5-01') === '必抄', b.read().length - before.length);
  check('接着看下一个；行少了一行', s.text === '待定 4 条 + 0 行 · 第 2 个' && s.mark === 'D5-02', s);
  await click('#toast button', '撤销'); await sleep(450); s = await rv(); check('撤销：回到那一行', b.read() === before && s.cur === 'D5-01:' + line && s.mark === 'tr:' + line, s);
  /* 条目改成待定：没写标签的那一行跟着算待定，也进来 */
  await click('[data-k="D5-01"] > .hd .chip'); await click('.menu button', '待定'); await sleep(450); s = await rv();
  check('条目改成待定：没写标签的行跟着算待定，条和行都多一个', s.text.startsWith('待定 5 条 + 2 行'), s);
  await hit('ArrowLeft'); await hit('ArrowLeft'); s = await rv(); check('往回：先是没写标签的那一行，再是条目自己', s.mark === 'D5-01' && s.text === '待定 5 条 + 2 行 · 第 2 个', s);
  await hit('1', { wait: 450 }); s = await rv(); const rl = (await counts()).row_labels['D5-01'];
  check('条目定成必抄：跟着它的那一行一起离开，自己写了待定的那一行还在', await labOf('D5-01') === '必抄' && rl.map(x => x[1]).join() === '必抄,待定' && s.text === '待定 4 条 + 1 行 · 第 2 个' && s.mark === 'tr:' + line, [rl, s]);
  await click('#rv button', '可删'); await sleep(450); check('行上点可删', (await counts()).row_labels['D5-01'][1].join() === line + ',可删,true');
  await click('#rv button', '也过表格行'); await sleep(300); s = await rv(); check('关掉「也过表格行」：又只数条目', s.text.startsWith('待定 4 条 · 第') && !s.mark.startsWith('tr:'), s);
  check('全程没有报错', b.errs.length === 0, b.errs);
});
/* ---------------------------------------------------------------- 第 16 组：过标签的边角 */
const toastInner = () => ev(`document.querySelector('#toast').innerText`);
const longSheet = () => '---\nformat: cheatsheet-v1\n---\n\n# 长的小抄\n\n' + [...'ABCDEFGH'].map(m => `## ${m} · 模块 ${m}\n\n` + [1, 2, 3].map(i => `### ${m}-0${i} ${m} 的第 ${i} 条\n标签：${['必抄', '待定', '可删'][i - 1]}\n\n` + [1, 2, 3, 4, 5, 6, 7, 8].map(j => `${m}${i} 的第 ${j} 段话。`).join('\n\n') + '\n').join('\n')).join('\n');
const bring = async (k, y = 70) => { await ev(`scrollBy(0,document.querySelector('[data-k="${k}"]').getBoundingClientRect().top-${y})`); await sleep(300); };      /* 把这一段的标题滚到离窗口上边 y 的地方 */
/* 页面每两秒问一次文件变了没有。要测「别处刚改过、这一页还不知道」，先让它问不出来 */
const holdPolls = () => ev(`(()=>{const f=window.fetch;window.fetch=(u,o)=>String(u).includes('/api/rev')?f(u,o).then(r=>r.json()).then(j=>new Response(JSON.stringify({...j,rev:__mdnote.S.doc.rev}))):f(u,o);window.__free=()=>{window.fetch=f}})()`);
const pressed = n => ev(`(b=>b.classList.contains('on')+','+b.getAttribute('aria-pressed'))(document.querySelector('#rv .l-${n}'))`);
const undoId = async () => (await b.doc()).undo_id;

await step('reviewfrom', async () => {
  /* 从哪里开始：正在读的地方。上次看的那一条还在眼前才接着它 */
  await b.size(1400); await loadText('长 三级', longSheet()); const orig = b.read(), same = () => b.read() === orig;
  check('样例够长：要滚好几屏，待定的有 8 条', await ev('document.documentElement.scrollHeight') > 4000 && (await counts()).items['待定'] === 8, await ev('document.documentElement.scrollHeight'));
  await bring('E-01'); await openBar(); let s = await rv();
  check('第一次打开：从正在读的地方开始，不是从全文第一条', s.cur === 'E-02' && s.text === '待定 8 条 · 第 5 条' && s.seen, s);
  await click('#rv button', '关'); await sleep(250); await bring('B-01'); await openBar(); s = await rv();
  check('关掉以后滚到别处再打开：从现在读的地方开始，不跳回上次那一条', s.cur === 'B-02' && s.text === '待定 8 条 · 第 2 条' && s.seen, s);
  await bring('B-03', 200); await click('#rv button', '关'); await sleep(250);      /* 往下读了一点：B-02 的标题滚上去了，正文还露着一截；读到的地方已经是 B-03 */
  check('（这时按读的地方算，该是下一条 C-02）', await ev(`(()=>{const y=k=>document.querySelector('[data-k="'+k+'"]').getBoundingClientRect();return y('B-02').top<0&&y('B-03').top>100&&y('B-03').top<300&&y('C-01').top>innerHeight*.4})()`));
  await openBar(); s = await rv();
  check('上次那一条还有一大截在眼前：接着它，不往后跳', s.cur === 'B-02' && s.text === '待定 8 条 · 第 2 条', s);
  await click('#rv button', '关'); await sleep(250); await bring('G-01'); await openBar(); s = await rv();
  check('再滚到后面打开：又是从读的地方开始', s.cur === 'G-02' && s.text === '待定 8 条 · 第 7 条' && s.seen, s);
  /* 只露一条边不算在眼前 */
  const edge = async where => { await ev(`(()=>{const r=document.querySelector('.rvc').getBoundingClientRect(),top=document.querySelector('#bar').getBoundingClientRect().bottom,bot=document.querySelector('#rv').getBoundingClientRect().top;scrollBy(0,${where === 'bottom' ? 'r.top-(bot-10)' : where === 'top' ? 'r.bottom-(top+10)' : 'r.top-(top-60)'})})()`); await sleep(300); };
  await edge('bottom'); await hit('1', { wait: 450 }); s = await rv();
  check('这一条只在下面露出一条边：按 1 不定，先带回来', same() && s.cur === 'G-02' && s.seen && (await toastInner()).includes('再定一次'), [s, await toastInner()]);
  await hit('1', { wait: 450 }); check('看到了再按一次才定', await labOf('G-02') === '必抄' && (await rv()).cur === 'H-02'); await hit('z', { modifiers: CMD, wait: 450 }); s = await rv(); check('撤销，回到它', same() && s.cur === 'G-02', s);
  await edge('top'); await hit('3', { wait: 450 }); s = await rv();
  check('这一条只在上面剩一条边：按 3 也不定', same() && s.cur === 'G-02' && s.seen && (await toastInner()).includes('再定一次'), [s, await toastInner()]);
  await edge('middle'); await hit('3', { wait: 450 });
  check('标题滚上去了，正文还有一大截在眼前：算看着，按一次就定', await labOf('G-02') === '可删' && (await rv()).cur === 'H-02', await rv()); await hit('z', { modifiers: CMD, wait: 450 }); check('撤销', same());
  /* 现在这一条在别处被删了：接着看它后面的，不回到全文第一条 */
  s = await rv(); check('还在 G-02', s.cur === 'G-02', s);
  await b.api('/api/delete', { f: fid(), unit: 'G-02' }); await ev('__mdnote.refresh()'); await sleep(700); s = await rv();
  check('现在这一条被删了：接着看后面那一条', s.cur === 'H-02' && s.text === '待定 7 条 · 第 7 条' && s.seen, s);
  await b.api('/api/delete', { f: fid(), unit: 'H-02' }); await ev('__mdnote.refresh()'); await sleep(700); s = await rv();
  check('最后一条也被删了：停在现在的最后一条待定', s.cur === 'F-02' && s.text === '待定 6 条 · 第 6 条', s);
  check('全程没有报错', b.errs.length === 0, b.errs);
});

await step('reviewback', async () => {
  /* 「上一条」回得到这一轮定过的，还能改 */
  await b.size(1400); await loadText('回 五级', deep()); const orig5 = b.read(), same = () => b.read() === orig5;
  await openBar(); await hit('ArrowRight'); await hit('1', { wait: 450 }); let s = await rv();
  check('在第 2 条上定了必抄，到了下一条', await labOf('D5-02') === '必抄' && s.cur === 'E1-01' && s.text === '待定 3 条 · 第 2 条', s);
  await hit('ArrowLeft'); s = await rv();
  check('上一条：回到刚定的那一条，不是更前面那条待定的', s.cur === 'D5-02' && s.mark === 'D5-02' && s.seen, s);
  check('说清楚它已经定成了什么；它不算在待定的数里', s.text === '待定 3 条 · 这一条已经是「必抄」' && s.name === 'D5-02 写成 FOL', s);
  check('「必抄」是按下的样子，「可删」不是', await pressed(0) === 'true,true' && await pressed(2) === 'false,false', [await pressed(0), await pressed(2)]);
  let u = await undoId(); await hit('1', { wait: 350 });
  check('已经是必抄，再按 1：不改，不多出一步撤销，说一声', await labOf('D5-02') === '必抄' && await undoId() === u && (await toastInner()).includes('这一条已经是「必抄」了') && (await rv()).cur === 'D5-02', await toastInner());
  await hit('3', { wait: 450 }); s = await rv();
  check('定过的还能改：按 3 改成可删，接着看后面的待定', await labOf('D5-02') === '可删' && s.cur === 'E1-01' && s.text === '待定 3 条 · 第 2 条' && (await toastInner()).includes('D5-02：可删'), [s, await toastInner()]);
  await hit('ArrowLeft'); s = await rv(); check('再回来：现在说的是可删', s.cur === 'D5-02' && s.text === '待定 3 条 · 这一条已经是「可删」' && await pressed(2) === 'true,true', s);
  await hit(' '); s = await rv(); check('在定过的那一条上按空格：不改它，看下一条', await labOf('D5-02') === '可删' && s.cur === 'E1-01', s);
  await hit('ArrowLeft'); await hit('ArrowLeft'); s = await rv(); check('再往前一条：是前面那条待定的', s.cur === 'A1-01' && s.text === '待定 3 条 · 第 1 条', s);
  await hit('3', { wait: 450 }); s = await rv(); check('第 1 条定成可删：接着看后面第一条待定（跳过定过的）', await labOf('A1-01') === '可删' && s.cur === 'E1-01' && s.text === '待定 2 条 · 第 1 条', s);
  await hit('ArrowLeft'); s = await rv(); const one = s.cur; await hit('ArrowLeft'); s = await rv();
  check('往回走：按文件里的顺序，先是 D5-02，再是 A1-01，都回得去', one === 'D5-02' && s.cur === 'A1-01' && s.text === '待定 2 条 · 这一条已经是「可删」', [one, s]);
  check('到头了：上一条点不了', await ev(`[...document.querySelectorAll('#rv button')].find(b=>b.textContent.startsWith('上一条')).disabled`));
  await hit('ArrowRight'); await hit('ArrowRight'); s = await rv(); check('往后走回来', s.cur === 'E1-01', s);
  /* 连着撤销三次：每一次都回到被撤销的那一条 */
  await hit('z', { modifiers: CMD, wait: 500 }); s = await rv(); check('撤销第三步：A1-01 又是待定，回到它', await labOf('A1-01') === '待定' && s.cur === 'A1-01' && s.text === '待定 3 条 · 第 1 条' && s.seen, s);
  await hit('z', { modifiers: CMD, wait: 500 }); s = await rv(); check('撤销第二步：D5-02 回到必抄，回到它', await labOf('D5-02') === '必抄' && s.cur === 'D5-02' && s.text === '待定 3 条 · 这一条已经是「必抄」', s);
  await hit('z', { modifiers: CMD, wait: 500 }); s = await rv(); check('撤销第一步：D5-02 又是待定，还在它上面，文件一字不差', same() && s.cur === 'D5-02' && s.text === '待定 4 条 · 第 2 条', s);
  /* 定过的那条在标题旁自己改：这里不跟着跳 */
  await hit('1', { wait: 450 }); await bring('D5-02', 200); await click('[data-k="D5-02"] > .hd .chip'); await click('.menu button', '可删'); await sleep(450); s = await rv();
  check('在标题旁把刚定的那条改成可删：这一条不动地方', await labOf('D5-02') === '可删' && s.cur === 'E1-01' && s.text === '待定 3 条 · 第 2 条', s);
  await click('[data-k="D5-02"] > .hd .chip'); await click('.menu button', '待定'); await sleep(450); s = await rv();
  check('在标题旁把它改回待定：数多一条，这一条还是不动地方', s.cur === 'E1-01' && s.text === '待定 4 条 · 第 3 条', s);
  /* 都定完以后 */
  for (let i = 0; i < 9 && (await rv()).cur; i++) await hit('1', { wait: 450 });
  s = await rv(); check('都定完了：说没有待定的了，还有「上一条」可点', s.open && s.text === '没有待定的条目了' && s.cur === '' && await ev(`[...document.querySelectorAll('#rv button')].map(b=>b.firstChild.textContent).join()`) === '上一条,也过表格行,关', await text('#rv'));
  await used(); for (const k of [' ', 'ArrowRight', '1', '3']) await hit(k, { wait: 120 });
  check('没有可过的了：空格、→、1、3 和平时一样，页面不拦', (await used()) === ' :false,ArrowRight:false,1:false,3:false' && (await rv()).cur === '', await rv());
  const all = b.read(); await hit('ArrowLeft'); s = await rv();
  check('←：回到最后定的那一条，还能改', (await used()) === 'ArrowLeft:true' && s.cur === 'E1-02' && s.text === '待定 0 条 · 这一条已经是「必抄」' && b.read() === all, s);
  await click('#rv button', '关'); await sleep(250); await openBar(); s = await rv();
  check('关了再打开是新的一轮：没有待定的，也没有「上一条」', s.text === '没有待定的条目了' && await ev(`[...document.querySelectorAll('#rv button')].map(b=>b.firstChild.textContent).join()`) === '也过表格行,关', await text('#rv'));
  await used(); await hit('ArrowLeft', { wait: 150 }); check('这时 ← 也不拦', (await used()) === 'ArrowLeft:false');
  check('到这里全程没有报错', b.errs.length === 0, b.errs);

  /* 别处刚改过，这一页还不知道 */
  await loadText('回 别处', deep()); const o2 = b.read(); await openBar(); await hit('ArrowRight'); await holdPolls();
  await b.api('/api/label', { f: fid(), unit: 'D5-02', value: '可删' });      /* 另一个窗口刚把它定成了可删 */
  await hit('1', { wait: 800 }); s = await rv();
  check('这一条刚在别处定过：这一次不改它，也不悄悄跳到下一条', await labOf('D5-02') === '可删' && await labOf('E1-01') === '待定' && s.cur === 'D5-02' && s.text === '待定 3 条 · 这一条已经是「可删」', s);
  check('照实说：在别处改过，现在是什么，这一次没有动它', (await toastInner()).includes('D5-02 刚刚在别处改过，现在是「可删」。这一次没有动它'), await toastInner());
  await hit('1', { wait: 500 }); s = await rv(); check('看清楚了再按一次：这才改', await labOf('D5-02') === '必抄' && s.cur === 'E1-01', s);
  { const p = (await b.doc()).parts.find(p => p.key === 'E1-01'); await b.api('/api/save', { f: fid(), unit: 'E1-01', base: p.hash, text: p.raw.replace('$P(X)=\\sum_y P(X,y)$', '$P(X)=\\sum_y P(X,y)$\n\n别处加的一句。') }); } const o3 = b.read();      /* 另一个窗口刚在这一条里加了一句 */
  await hit('3', { wait: 800 }); s = await rv();
  check('这一条的正文刚在别处变过（还是待定）：不改，请你再按一次', b.read() === o3 && o3.includes('别处加的一句') && o2 !== o3 && s.cur === 'E1-01' && (await toastInner()).includes('这一段刚刚变过，请再点一次'), [s, await toastInner()]);
  check('页面跟上了：新加的那一句看得到', (await text('[data-k="E1-01"]')).includes('别处加的一句'));
  await hit('3', { wait: 500 }); check('再按一次：定了', await labOf('E1-01') === '可删' && (await rv()).cur === 'E1-02');
  /* 连着按两下：第一下还没改完，第二下不算 */
  await ev(`(()=>{window.__n=0;const f=window.fetch;window.fetch=(u,o)=>{if(String(u).includes('/api/label'))__n++;return f(u,o)}})()`);
  const t3 = b.read(); await ev(`(()=>{for(const k of ['1','1','3'])document.body.dispatchEvent(new KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true}))})()`); await sleep(800); s = await rv();
  check('一下子按了三下：只发一次，只定一条，是第一下按的那个', await ev('__n') === 1 && await labOf('E1-02') === '必抄' && b.read() === t3.replace('##### E1-02 分母\n标签：待定', '##### E1-02 分母\n标签：必抄'), [await ev('__n'), await labOf('E1-02')]);
  check('这一段只有那两次「刚变过」是服务说的（409），别的没有报错', b.errs.length > 0 && b.errs.every(x => /409/.test(x)), b.errs);

  /* 换文件、不再是小抄 */
  await loadText('回 甲', deep()); const idA = fid(), fileA = b.file, fileB = `${b.course}/回 乙.md`; fs.writeFileSync(fileB, sampleText('sample.md'));
  const idB = new URL(cli(['open', '--no-browser', fileB]).trim()).searchParams.get('f');
  await openBar(); await hit('ArrowRight'); s = await rv(); check('在甲里开着，看到第 2 条', s.open && s.cur === 'D5-02', s);
  await ev(`__mdnote.open(${JSON.stringify(idB)})`); await sleep(700); s = await rv();
  check('在这一页里换到另一个文件：这一条关了，不带过去', !s.open && s.marks === 0 && s.pressed === 'false' && await ev(`__mdnote.S.id===${JSON.stringify(idB)}&&__mdnote.S.rv.on===false`), s);
  await hit('1', { wait: 250 }); check('换过去以后 1 不管用', fs.readFileSync(fileB, 'utf8') === sampleText('sample.md') && fs.readFileSync(fileA, 'utf8') === deep());
  await openBar(); s = await rv(); check('在乙里打开：是乙自己的待定，从头数', s.open && s.cur === 'L-02' && s.text === '待定 1 条 · 第 1 条', s);
  await ev(`__mdnote.open(${JSON.stringify(idA)})`); await sleep(700); s = await rv(); check('换回甲：也是关着的', !s.open && s.marks === 0, s);
  await openBar(); s = await rv(); check('甲里再打开：是甲自己的待定', s.open && s.text.startsWith('待定 4 条 · 第') && s.marks === 1 && s.seen, s);
  /* 开着的时候，这个文件里的条目在别处一条一条删光了：没有标签可数，它自己关掉 */
  await ev(`__mdnote.open(${JSON.stringify(idB)})`); await sleep(700); await openBar(); s = await rv(); check('在乙里开着', s.open && s.cur === 'L-02', s);
  const docB = async () => (await b.api('/api/doc?f=' + idB)).doc;
  for (const k of (await docB()).parts.filter(p => p.id && !/e\d+$/.test(p.id)).map(p => p.key)) await b.api('/api/delete', { f: idB, unit: k });
  await ev('__mdnote.refresh()'); await sleep(700); s = await rv(); const left = fs.readFileSync(fileB, 'utf8');
  check('这个文件不再是小抄了（没有标签可数）：这一条自己关掉，「过标签」也没有了', (await docB()).counts === null && !s.open && s.marks === 0 && await ev(`__mdnote.S.rv.on===false&&!document.querySelector('#live .rvb')&&!document.documentElement.classList.contains('rv')`), [s, (await docB()).counts]);
  await hit('1', { wait: 250 }); await hit('3', { wait: 250 }); check('1 和 3 不管用', fs.readFileSync(fileB, 'utf8') === left && fs.readFileSync(fileA, 'utf8') === deep());
});

await step('reviewguard', async () => {
  await b.size(1400); await loadText('守 五级', deep()); const orig5 = b.read(), same = () => b.read() === orig5;
  /* 键盘焦点 */
  await ev(`document.querySelector('#live .rvb').focus()`); await hit(' ', { wait: 450 }); let s = await rv();
  check('焦点在「过标签」上按空格：打开', s.open && s.cur === 'A1-01', s);
  check('打开以后焦点不留在那个按钮上', await ev(`document.activeElement===document.body`), await ev('document.activeElement.className'));
  await hit(' ', { wait: 450 }); s = await rv(); check('接着按空格：是「先留着」，不是把它又关上', s.open && s.cur === 'D5-02' && same(), s);
  await click('#rv button', '关'); await sleep(250); await ev(`document.querySelector('#toc button').focus()`); await ev(`document.querySelector('#live .rvb').click()`); await sleep(400); s = await rv();
  check('打开的时候焦点在别的按钮上（目录里的一行）：打开以后不留在那里', s.open && await ev(`document.activeElement===document.body`), await ev('document.activeElement.tagName+document.activeElement.className'));
  const y0 = await ev('scrollY'); await hit(' ', { wait: 450 }); s = await rv(); check('这时按空格是「先留着」，不是去按目录那一行', s.open && s.cur !== '' && same() && (await used()).endsWith(' :true'), [s, y0]);
  check('按在这一条的按钮上：页面不让键盘焦点跟过去', await ev(`(()=>{const e=new MouseEvent('mousedown',{bubbles:true,cancelable:true});[...document.querySelectorAll('#rv button')].find(b=>b.textContent.startsWith('上一条')).dispatchEvent(e);return e.defaultPrevented})()`));
  for (let i = 0; i < 4; i++) await hit('ArrowLeft', { wait: 200 }); await hit('ArrowRight'); s = await rv(); check('回到第 2 条', s.cur === 'D5-02', s);
  await hit('ArrowRight'); await click('#rv button', '上一条'); await sleep(350); s = await rv();
  check('用鼠标点这一条上的按钮：键盘焦点不跟到按钮上', s.cur === 'D5-02' && await ev(`document.activeElement===document.body`), await ev('document.activeElement.tagName'));
  await hit(' ', { wait: 450 }); s = await rv(); check('点完「上一条」接着按空格：往后走一条，不是再点一次「上一条」', s.cur === 'E1-01', s);
  /* 输入法：没有输入框时开始组字也一样 */
  await used(); await ev(`document.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}))`); for (const k of ['1', '3', ' ', 'ArrowRight']) await hit(k, { wait: 100 }); s = await rv();
  check('开始组字以后：1、3、空格、→ 都不管，也不拦', same() && s.cur === 'E1-01' && !(await used()).includes('true'), s);
  await ev(`document.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}))`); await sleep(120); await hit('ArrowRight'); s = await rv(); check('组完了，→ 又管用', s.cur === 'E1-02', s); await hit('ArrowLeft');
  /* 下拉和可以直接改的地方：和输入框一样，不管 */
  await ev(`(()=>{const s=document.createElement('select');s.id='tsel';s.innerHTML='<option>甲</option><option>乙</option>';const d=document.createElement('div');d.id='tce';d.contentEditable='true';document.body.append(s,d)})()`); await used();
  await ev(`document.querySelector('#tsel').focus()`); for (const k of ['1', '3', 'ArrowRight']) await hit(k, { wait: 100 }); s = await rv();
  check('焦点在下拉上：1、3、→ 不管', same() && s.cur === 'E1-01' && !(await used()).includes('true'), [s, await ev('document.activeElement.id')]);
  await ev(`document.querySelector('#tce').focus()`); for (const k of ['1', '3', ' ']) await hit(k, { wait: 100 }); s = await rv();
  check('焦点在可以直接改字的地方：字打进去，标签不动', same() && s.cur === 'E1-01' && !(await used()).includes('true') && (await ev(`document.querySelector('#tce').textContent`)).replace(/\u00a0/g, ' ') === '13 ', [s, await ev(`document.querySelector('#tce').textContent`)]);
  await ev(`(()=>{document.activeElement.blur();document.querySelector('#tsel').remove();document.querySelector('#tce').remove()})()`); await hit('ArrowLeft'); s = await rv(); check('拿掉以后键又管用', s.cur === 'D5-02', s);
  await click('#rv button', '关'); await sleep(250);

  /* AI 的建议：不在眼前的不接受；对不上原文的点不了 */
  const a = /s-[\w-]+/.exec(cli(['label', '--by', 'claude', b.file, 'E1-02', '可删', '--why', '太细']))[0], c = /s-[\w-]+/.exec(cli(['label', '--by', 'codex', b.file, 'D5-02', '可删', '--why', '用不上']))[0];
  await b.go(b.url); await sleep(400); await ev(`window.__kd=[];addEventListener('keydown',e=>__kd.push(e.key+':'+e.defaultPrevented))`); b.errs.length = 0;
  await openBar(); for (let i = 0; i < 3; i++) await hit('ArrowRight'); s = await rv(); check('到了有建议的最后一条', s.cur === 'E1-02' && s.asks.length === 1 && s.asks[0].includes('太细'), s);
  await ev('scrollTo(0,0)'); await sleep(200); s = await rv(); check('自己滚到最上面：这一条不在眼前', !s.seen, s);
  await click('#rv .rva button', '接受'); await sleep(500); s = await rv();
  check('不在眼前的条目，点「接受」不接受：先带回来', same() && (await b.doc()).suggestions.some(x => x.id === a) && s.cur === 'E1-02' && s.seen && (await toastInner()).includes('再定一次'), [s, await toastInner()]);
  await ev('scrollTo(0,0)'); await sleep(200); await click('#rv .rva button', '退回'); await sleep(500);
  check('退回不改正文，不用看着也行', same() && !(await b.doc()).suggestions.some(x => x.id === a));
  for (let i = 0; i < 2; i++) await hit('ArrowLeft'); s = await rv(); check('回到 D5-02，它的建议在', s.cur === 'D5-02' && s.asks.length === 1 && s.asks[0].includes('用不上'), s);
  check('建议对得上原文时「接受」点得了', await ev(`!document.querySelector('#rv .rva button.main').disabled`));
  await hit('1', { wait: 450 }); await hit('ArrowLeft'); s = await rv();
  check('自己先定成了必抄，再回来：那条建议还列着', s.cur === 'D5-02' && s.text.endsWith('这一条已经是「必抄」') && s.asks.length === 1, s);
  check('它说的「待定」那一行已经不在了：「接受」点不了，告诉你去哪里看', await ev(`(b=>b.disabled&&b.title.includes('对不上原文'))(document.querySelector('#rv .rva button.main'))`), await ev(`document.querySelector('#rv .rva button.main').title`));
  const t = b.read(); await ev(`document.querySelector('#rv .rva button.main').click()`); await sleep(400); check('点不了就是真的点不了', b.read() === t && (await b.doc()).suggestions.some(x => x.id === c));
  check('全程没有报错', b.errs.length === 0, b.errs);
});

await step('reviewodd', async () => {
  /* 按标签看着的时候，被筛掉的那一行：先放出来，再定 */
  await b.size(1400); await loadText('怪 五级', deep().replace('\\forall x\\,\\neg P(x)$ | 可删 |', '\\forall x\\,\\neg P(x)$ | 待定 |')); const t0 = b.read();
  await openBar(); await click('#rv button', '也过表格行'); await sleep(300); await hit('ArrowRight'); let s = await rv(); const line = (await counts()).row_labels['D5-01'][1][0], row = 'D5-01:' + line;
  check('到了那一行待定的', s.cur === row && s.seen, s);
  await click('#live .seg button', '必抄'); await sleep(350); s = await rv();
  check('按「必抄」看：条目还显示着，这一行被筛掉了', s.cur === row && await ev(`document.querySelector('[data-k="D5-01"]').offsetHeight>0&&document.querySelector('tr.rvc').getClientRects().length===0`), s);
  await hit('1', { wait: 500 }); s = await rv();
  check('看不见的行不定：先回到「全部」把它放出来，说一声', b.read() === t0 && s.cur === row && s.seen && await ev(`__mdnote.S.filter===''&&document.querySelector('tr.rvc').getClientRects().length>0`) && (await toastInner()).includes('按「必抄」看时这一行不显示，先回到「全部」') && (await toastInner()).includes('再定一次'), [s, await toastInner()]);
  await hit('1', { wait: 500 }); s = await rv();
  check('看到了再按一次：这一行定了', b.read() === t0.replace('\\forall x\\,\\neg P(x)$ | 待定 |', '\\forall x\\,\\neg P(x)$ | 必抄 |') && s.cur === 'D5-02' && s.text === '待定 4 条 + 0 行 · 第 2 个', s);
  await hit('z', { modifiers: CMD, wait: 500 }); s = await rv(); check('撤销：回到那一行', b.read() === t0 && s.cur === row, s);
  await hit('ArrowLeft'); await click('#live .seg button', '必抄'); await sleep(350); await hit('ArrowRight', { wait: 500 }); s = await rv();
  check('正按「必抄」看时走到这一行：一到就放出来，说一声', s.cur === row && s.seen && await ev(`__mdnote.S.filter===''`) && (await toastInner()).includes('按「必抄」看时这一行不显示，先回到「全部」'), [s, await toastInner()]);
  await hit('3', { wait: 500 }); check('这回看得见，按一次就定', b.read() === t0.replace('\\forall x\\,\\neg P(x)$ | 待定 |', '\\forall x\\,\\neg P(x)$ | 可删 |')); await hit('z', { modifiers: CMD, wait: 500 }); check('撤销', b.read() === t0);
  /* 行上的建议：过表格行时列在那一行上，不重复列在条目上 */
  cli(['label', '--by', 'codex', b.file, 'D5-01', '可删', '--row', '否定 ∀', '--why', '这一行用不上']); await b.api('/api/label', { f: fid(), unit: 'D5-01', value: '待定' }); await ev('__mdnote.refresh()'); await sleep(600);
  for (let i = 0; i < 6; i++) await hit('ArrowLeft', { wait: 200 }); await hit('ArrowRight'); s = await rv();
  check('过表格行时：条目上不列行的建议', s.cur === 'D5-01' && s.asks.length === 0 && s.text === '待定 5 条 + 2 行 · 第 2 个', s);
  await hit('ArrowRight'); s = await rv(); check('到了那一行：建议在这里', s.cur.startsWith('D5-01:') && s.cur !== row && s.asks.length === 1 && s.asks[0].includes('这一行用不上'), s);
  await hit('ArrowRight'); s = await rv(); check('下一行没有建议', s.cur === row && s.asks.length === 0, s);
  check('到这里没有报错', b.errs.length === 0, b.errs);

  /* 各种写法的表格：页面上有标签按钮的行，这里都定得了 */
  const odd = '---\nformat: cheatsheet-v1\n---\n# 小抄\n\n## A · 甲\n\n### A-01 两格都叫标签\n标签：必抄\n\n| 标签 | 名称 | 标签 |\n|---|---|---|\n| 可删 | 甲 | 待定 |\n| | 乙 | 必抄 |\n\n### A-02 两头没有竖线\n标签：必抄\n\n名称 | 标签\n--- | ---\n丙 | 待定\n丁 |\n\n### A-03 格子里写了别的字\n标签：待定\n\n| 名称 | 标签 |\n|---|---|\n| 戊 | 重要 |\n| 己 | |\n\n### A-04 最后一条\n标签：必抄\n\n内容\n';
  await loadText('怪 表格', odd); await openBar(); await click('#rv button', '也过表格行'); await sleep(300); for (let i = 0; i < 3; i++) await hit('ArrowLeft', { wait: 250 }); s = await rv();
  check('服务数的待定行有 4 行，其中 1 行页面上没有标签按钮', (await counts()).rows['待定'] === 4 && await ev(`document.querySelectorAll('#doc tr[data-lab] .chip').length`) === 5 && await ev(`document.querySelectorAll('#doc tr[data-lab]').length`) === 6);
  check('没有按钮的那一行不进队，数里不算它', s.text === '待定 1 条 + 3 行 · 第 1 个' && s.cur.startsWith('A-01:'), s);
  check('第一格是「标签」那一列时，这一行的名字用后面那一格', s.name === 'A-01 表格里的一行：甲', s.name);
  check('照实说还有一行过不到、为什么、怎么办', await ev(`(document.querySelector('#rv .rvx')||{}).textContent||''`) === '表格里另有 1 行也算待定，可是这里过不到：那一行「标签」格里写了别的字，页面上没有标签按钮。要定它，打开「编辑」改那一格', await text('#rv'));
  await hit('3', { wait: 500 }); s = await rv();
  check('两格都叫「标签」：改的是页面认的后面那一格，前面那一格不动', b.read() === odd.replace('| 可删 | 甲 | 待定 |', '| 可删 | 甲 | 可删 |') && (await toastInner()).includes('A-01 表格里的一行：可删') && (await toastInner()).includes('撤销'), [await toastInner(), s]);
  check('定了就接着看下一行', s.cur.startsWith('A-02:') && s.text === '待定 1 条 + 2 行 · 第 1 个' && s.name.includes('丙'), s);
  await hit('1', { wait: 500 }); s = await rv();
  check('两头没有竖线的表格：也定得了', b.read().includes('\n丙 | 必抄\n') && (await toastInner()).includes('A-02 表格里的一行：必抄') && s.cur === 'A-03', [await toastInner(), s]);
  await hit('ArrowRight'); s = await rv(); check('条目后面是它那一行有按钮的；写了别的字的那一行跳过去', s.name.includes('己') && s.text === '待定 1 条 + 1 行 · 第 2 个', s);
  await hit('ArrowRight', { wait: 300 }); check('后面没有了', (await toastInner()).includes('后面没有待定的了') && (await rv()).name.includes('己'));
  await hit('z', { modifiers: CMD, wait: 500 }); await hit('z', { modifiers: CMD, wait: 500 }); s = await rv(); check('两次撤销：文件一字不差，回到第一行', b.read() === odd && s.cur.startsWith('A-01:'), s);
  /* 万一服务说改了、这一行算的却还不是这个标签（这里让那一次请求什么都不改，装作这样）：照实说，不说定好了 */
  await ev(`(()=>{const f=window.fetch;window.fetch=(u,o)=>String(u).includes('/api/label')?f('/api/doc?f='+__mdnote.S.id,{cache:'no-store'}):f(u,o);window.__real=()=>{window.fetch=f}})()`);
  await hit('1', { wait: 500 }); s = await rv(); let said = await toastInner();
  check('没改成时照实说：不说定好了，没有「撤销」可点，这一行还在队里', said.includes('A-01 表格里的一行：现在算的还不是「必抄」') && !said.includes('：必抄') && await ev(`![...document.querySelectorAll('#toast button')].some(b=>b.textContent==='撤销')`) && b.read() === odd && s.cur.startsWith('A-01:') && s.text === '待定 1 条 + 3 行 · 第 1 个', [said, s]);
  await ev('__real()'); await hit('1', { wait: 500 }); check('换回真的：定得了', b.read() === odd.replace('| 可删 | 甲 | 待定 |', '| 可删 | 甲 | 必抄 |'));
  /* AI 给两头没有竖线的行提标签建议：现在提得了。页面把它当普通的改字建议（右边一张卡片），不列在这一条上；BACKLOG 和给 AI 的说明里是这样写的 */
  const said2 = cli(['label', '--by', 'claude', b.file, 'A-02', '可删', '--row', '丙', '--why', '这一行不考']); await ev('__mdnote.refresh()'); await sleep(600); s = await rv();
  check('给两头没有竖线的行提标签建议：提得了，对得上原文', said2.includes('已提出') && (await b.doc()).suggestions.length === 1 && (await b.doc()).suggestions[0].pos.st === 'ok', [said2, s]);
  check('这样的建议不列在这一条上，右边有它的卡片，卡片上有「接受」', s.cur.startsWith('A-02:') && s.name.includes('丙') && !s.asks.some(a => a.includes('建议') || a.includes('这一行不考')) && await ev(`!document.querySelector('#rv .rva:not(.rvx)')&&[...document.querySelectorAll('.card.sug')].filter(c=>c.textContent.includes('这一行不考')&&[...c.querySelectorAll('button')].some(b=>b.textContent==='接受')).length`) === 1, [s, await text('#side')]);
  const t2 = b.read(); await click('.card.sug button', '接受'); await sleep(500); check('在卡片上接受：只改了那一格', b.read() === t2.replace('\n丙 | 待定\n', '\n丙 | 可删\n') && b.read() !== t2, b.read().slice(-220));
  check('全程没有报错', b.errs.length === 0, b.errs);
});
/* ---------------------------------------------------------------- 1.3 发布前审查查出来的问题。各归各的组：3 输入法，13 导出和坏的批注文件，14 快捷标签和「查过」，15 按标签看，16 过标签和晚到的答复 */
/* 让名字里有 part 的请求晚 ms 毫秒才有答复（服务照常马上做）；__fast() 换回来 */
const slow = (part, ms) => ev(`(()=>{const f=window.fetch;window.fetch=async(u,o)=>{const r=await f(u,o);if(String(u).includes(${JSON.stringify(part)}))await new Promise(z=>setTimeout(z,${ms}));return r};window.__fast=()=>{window.fetch=f};return 1})()`);
const noToast = () => ev(`(document.querySelectorAll('#toast > *').forEach(e=>e.drop()),1)`);
const composeKey = (sel, k, how) => ev(`(()=>{const i=document.querySelector(${JSON.stringify(sel)}),e=new KeyboardEvent('keydown',{key:${JSON.stringify(k)},bubbles:true,cancelable:true${how === 'flag' ? ',isComposing:true' : ''}});${how === 'flag' ? '' : `Object.defineProperty(e,'keyCode',{get:()=>229});`}i.dispatchEvent(e);return 1})()`);      /* 输入法正在用的按键：有的引擎给 isComposing，有的只给 229 */

await step('imekeys', async () => {
  await load3('输入法按键');
  for (const how of ['flag', '229']) {
    await click('#bar input'); await ev(`document.querySelector('#bar input').value=''`); await type('量词'); await sleep(150); const y = await ev('scrollY');
    const st = () => ev(`[document.querySelector('#bar input').value,document.activeElement===document.querySelector('#bar input'),!!document.querySelector('.menu')].join()`);
    await composeKey('#bar input', 'Escape', how); check(`查找：组字时的 Esc 不清掉字（${how}）`, await st() === '量词,true,true', await st());
    await composeKey('#bar input', 'Enter', how); await sleep(150); check(`查找：选字的回车不跳走（${how}）`, await st() === '量词,true,true' && await ev('scrollY') === y, await st());
    await key('Escape'); check('平常的 Esc 照旧清掉', await ev(`document.querySelector('#bar input').value`) === '');
  }
  await click('[data-k="L-02"] > .hd .tools button', '批注'); await sleep(150); await composeKey('.card.new textarea', 'Escape', '229'); await sleep(100);
  check('空的批注：取消候选字的那一下 Esc 不把它收走', await ev(`!!document.querySelector('.card.new')&&document.activeElement.tagName==='TEXTAREA'`)); await key('Escape'); check('平常的 Esc 照旧收走', await ev(`!document.querySelector('.card.new')`));
  await editing(true); await click('[data-k="L-02"] > .hd .tools button', '编辑'); await sleep(300); await composeKey('.ed textarea', 'Escape', '229'); await sleep(100); check('编辑框：组字时的 Esc 不关掉它', await ev(`!!document.querySelector('.ed textarea')`)); await key('Escape'); await editing(false);
});

await step('exportlate', async () => {                      /* 导出要等一会儿：等的时候表单收起来了，没做成也要说 */
  await b.size(1240); await load3('导出 晚到');
  await ev(`(()=>{const f=window.fetch;window.fetch=async(u,o)=>{if(!String(u).endsWith('/api/export'))return f(u,o);await new Promise(z=>setTimeout(z,1200));return new Response(JSON.stringify({ok:false,error:'磁盘满了'}),{status:500})};window.__fast=()=>{window.fetch=f};return 1})()`);
  const box = () => ev(`(r=>[r.left,r.top].map(Math.round).join())(document.querySelector('.menu.form').getBoundingClientRect())`);
  await click('#bar button', '更多'); await click('.menu button', '导出…'); await sleep(200); const usual = await box(); await click('.menu.form button', '导出'); await sleep(200); await b.at(20, 700); check('点别处：表单收起来了', await ev(`!document.querySelector('.menu')`)); await sleep(1600);
  check('没做成：下面说了一声', (await text('#toast')).includes('没有导出：磁盘满了'), await text('#toast')); await noToast(); await ev('__fast()'); await slow('/api/export', 1200);
  await click('#bar button', '更多'); await click('.menu button', '导出…'); await sleep(200); await click('.menu.form button', '导出'); await sleep(200); await b.at(20, 700); await click('#bar button', '更多'); await sleep(1700);
  check('做成了：说了一声，不去关后来打开的菜单', (await text('#toast')).includes('已导出') && await ev(`!!document.querySelector('.menu')&&!document.querySelector('.menu.form')`), await text('#toast')); await ev('__fast()'); await noToast();
  /* 「更多」开着的时候页面刷新了：顶栏的按钮换了一批，表单还是开在「更多」下面 */
  await ev(`(window.__old=document.querySelector('#bar').lastElementChild,1)`); cli(['suggest', '--by', 'codex', b.file, 'L-02', '--why', 'x'], '<<<<<<< 原文\n每个量词都要变。\n=======\n改了。\n>>>>>>> 改成\n'); await b.move(30, 500); await ev('__mdnote.refresh()'); await sleep(400);
  check('页面刷新过，菜单还开着', await ev(`!window.__old.isConnected&&!!document.querySelector('.menu')`)); await click('.menu button', '导出…'); await sleep(200);
  check('表单开在平常的地方（「更多」下面），不跑到左上角', await box() === usual && parseInt(usual) > 400, [usual, await box()]); await key('Escape');
});
await step('hostileid', async () => {                       /* 别人给的批注文件：编号里夹着 HTML。它只能是编号，不能变成页面上的东西 */
  await load3('坏编号'); const lf = b.file.replace(/\.md$/, '.批注.jsonl'); cli(['suggest', '--by', 'codex', b.file, 'L-02', '--why', 'x'], '<<<<<<< 原文\n每个量词都要变。\n=======\n每个量词都要改变。\n>>>>>>> 改成\n');
  const e = JSON.parse(fs.readFileSync(lf, 'utf8').trim().split('\n').at(-1)), at = new Date().toISOString();
  await b.send('Network.enable'); await b.send('Network.setBlockedURLs', { urls: ['https://*'] });
  for (const bad of ['s-1"><meta http-equiv="refresh" content="0;url=https://evil.example/x"><i x="', 's-2"><img id="pwn" src="/static/nope.png"><b class="']) {
    const c = 'c-9"]<b id="pwn">'; fs.writeFileSync(lf, JSON.stringify({ ...e, id: bad }) + '\n' + JSON.stringify({ id: c, at, by: 'user', t: 'comment', unit: 'L-03', text: '一句话' }) + '\n' + JSON.stringify({ id: 'r-"><b id="pwn">', at, by: 'codex', t: 'reply', to: c, text: '一句回答' }) + '\n'); b.errs.length = 0; b.reqs.length = 0; await b.go(b.url); await sleep(1200);
    check('页面没有被带走，也没有往外发请求', await ev('location.hostname') === '127.0.0.1' && !b.reqs.some(u => u.includes('evil.example')), b.reqs.filter(u => !u.includes('127.0.0.1')));
    check('没有多出别的东西；要加的字还标在原处', await ev(`!document.querySelector('#pwn')&&!document.querySelector('#page meta')&&document.querySelectorAll('[data-g]').length===1&&document.querySelector('[data-g]').tagName==='INS'`) && await ev(`document.querySelector('ins[data-g]').dataset.g`) === bad, await ev(`document.querySelector('[data-k="L-02"] .bd').innerHTML.slice(0,900)`));
    check('卡片照样有，点得开，没有报错', await cards() === 2 && b.errs.length === 0, [await cards(), b.errs]);
  }
  await click('.card.com .who button', '⋯'); await click('.menu button', '修改'); await sleep(200); check('编号怪的批注照样改得了：光标在它的框里', await ev(`document.activeElement.tagName`) === 'TEXTAREA' && b.errs.length === 0, b.errs); await key('Escape');
  await click('.card.sug button', '接受'); await sleep(500); check('编号怪的建议照样接受得了', b.read().includes('每个量词都要改变。'), await text('#toast')); await b.send('Network.setBlockedURLs', { urls: [] });
});

await step('tagkept', async () => {                         /* 快捷标签也是写下的东西：不能悄悄没了 */
  await load3('标签不丢'); await b.size(1240);
  await select('[data-k="L-02"] .bd', '每个量词都要变'); await click('#pop button', '批注'); await type('这句不懂'); await sleep(100);
  const d = await ev(`(()=>{const[k,x]=Object.entries(__mdnote.S.drafts).find(([k])=>k.startsWith('new:'));return{id:k.slice(4),s:x.s,e:x.e}})()`); await b.api('/api/comment', { f: fid(), id: d.id, unit: 'L-02', text: '这句不懂', start: d.s, end: d.e });      /* 同一条在另一个窗口里存过了 */
  await click('.card.new .tg', '缺一步'); await ev('__mdnote.refresh()'); await sleep(500); check('存过的那条没有这个标签：没存的先留着', await tagsOn('.card.new .tags .tg') === '["找不到","看不懂","缺一步✓"]', await tagsOn('.card.new .tags .tg'));
  await click('.card.new button', '保存'); await sleep(500); check('再存一次：标签补上了，还是一条', (await b.doc()).comments.length === 1 && (await last()).tags.join() === '缺一步' && await ev(`!document.querySelector('.card.new')`), (await b.doc()).comments);
  await click('[data-k="L-03"] > .hd .tools button', '批注'); await sleep(150); await click('.card.new .tg', '看不懂'); await click('.card.new button', '放弃'); await sleep(200); check('只点了标签就放弃：也能找回来', (await toastText()).includes('找回来'), await toastText());
  await click('#toast button', '找回来'); await sleep(200); check('找回来了', await tagsOn('.card.new .tags .tg') === '["找不到","看不懂✓","缺一步"]', await tagsOn('.card.new .tags .tg'));
});
await step('lookspace', async () => {                       /* 用鼠标点了「查过」，接着按空格：不是再记一次 */
  await loadText('空格 五级', deep()); const n = () => log().filter(e => e.t === 'look').length;
  await click('[data-k="A1-01"] > .hd > .lk'); await sleep(2200); await hit(' ', { wait: 400 }); check('点完按空格：只记了一次', n() === 1 && await ev(`document.activeElement===document.body`), [n(), await ev('document.activeElement.className')]);
  await ev('scrollTo(0,0)'); await openBar(); await click('[data-k="A1-01"] > .hd > .lk'); await sleep(2200); const c = (await rv()).cur; await hit(' ', { wait: 400 }); check('过标签时也一样：空格是「先留着」', n() === 2 && c === 'A1-01' && (await rv()).cur === 'D5-02', [n(), await rv()]);
  await click('#rv button', '关'); await ev(`document.querySelector('[data-k="A1-01"] > .hd > .lk').focus()`); await sleep(2100); await hit(' ', { wait: 400 }); check('用键盘走到按钮上再按空格，照旧是按它', n() === 3, n());
});

await step('filternew', async () => {
  await b.size(1240); await load3('筛选 新来的'); await click('#live .seg button', '待定'); await sleep(200); const p0 = await ev(onPage);
  cli(['add', '--by', 'claude', b.file, 'L', '--title', '新来的一条'], '正文一句'); await ev('__mdnote.refresh()'); await sleep(500); let p = await ev(onPage);
  check('按「待定」看的时候 AI 加了一条：它也显示出来，和按钮上的数一样', p0.items === 1 && p.btn[2] === 2 && p.items === 2 && await ev(`document.querySelector('[data-k="L-04"]').offsetHeight>0`), [p0, p]);
  await click('[data-k="L-02"] > .hd .chip'); await click('.menu button', '必抄'); await sleep(400); check('改了标签的照旧先变灰，不马上消失', await ev(`(e=>e.offsetHeight>0&&e.classList.contains('stale'))(document.querySelector('[data-k="L-02"]'))`));
  await click('#live .seg button', '可删'); await sleep(200); const n = (await ev(onPage)).items; cli(['add', '--by', 'claude', b.file, 'L', '--title', '又一条'], '正文'); await ev('__mdnote.refresh()'); await sleep(500); p = await ev(onPage); check('对不上现在这个标签的新条目，不显示', p.items === n && p.btn[2] === 2, p);
  /* 标签整个没了：按钮不画了，就不能还藏着一部分 */
  await load3('筛选 没标签了'); await b.api('/api/mode', { f: fid(), strict: false }); await b.go(b.url); await click('#live .seg button', '必抄'); await sleep(200); check('先筛掉了一些', await ev(`document.querySelectorAll('.pt.off').length`) > 0);
  b.write(b.read().replace(/^---[\s\S]*?---\n/, '').replace(/^标签：.*\n/gm, '').replace(/\| 标签 \|/, '| 备注 |')); await ev('__mdnote.refresh()'); await sleep(500);
  check('文件里一个标签都没有了：正文全都显示', await ev(`!document.querySelector('#live .seg')&&document.querySelectorAll('.pt.off').length===0&&__mdnote.S.filter===''`), await ev(`[!!document.querySelector('#live .seg'),document.querySelectorAll('.pt.off').length]`));
});

await step('reviewfit', async () => {                       /* 过标签那一条和别的东西抢地方 */
  const under = sel => ev(`(()=>{const c=document.querySelector('.card.on'),bad=[];for(const e of c.querySelectorAll(${JSON.stringify(sel)})){const r=e.getBoundingClientRect(),t=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);if(!t||!(t===e||e.contains(t)))bad.push(e.textContent+':'+(t?t.id||t.className:''))}const a=c.getBoundingClientRect(),b=document.querySelector('#rv').getBoundingClientRect();return{bad,n:c.querySelectorAll(${JSON.stringify(sel)}).length,gap:Math.round(b.top-a.bottom)}})()`);
  for (const [w, hh] of [[940, 800], [700, 800], [640, 480]]) {
    await b.size(w, hh); await load3('窄 ' + w); cli(['label', '--by', 'claude', b.file, 'L-02', '必抄', '--why', '主线']); await b.go(b.url); await openBar();
    await click('[data-k="L-02"] > .hd .tools button', '批注'); await type('一句'); await sleep(200); let u = await under('button,textarea');
    check(`${w} 宽：开着「过标签」写批注，打字框、快捷标签、按钮都没被盖住`, u.n === 7 && u.bad.length === 0 && u.gap > 0, u); if (w === 700) await shot('p-narrow');
    await click('.card.new button', '保存'); await sleep(400); check(`${w} 宽：「保存」点得到`, (await last())?.text === '一句');
    await ev(`(()=>{const c=[...__mdnote.cards.values()].find(c=>c.kind==='sug');document.querySelector('#live .todo').click()})()`); await sleep(500); u = await under('button'); check(`${w} 宽：建议的「接受」「退回」没被盖住`, u.n === 2 && u.bad.length === 0, u);
  }
  await b.size(1240, 800); await load3('变窄'); await openBar(); await b.size(620, 800); await sleep(300); check('开着的时候窗口变窄：它折成几行，留的地方跟着变', await ev(`document.documentElement.style.getPropertyValue('--rvh')===document.querySelector('#rv').offsetHeight+'px'`), await ev(`[document.documentElement.style.getPropertyValue('--rvh'),document.querySelector('#rv').offsetHeight]`));
  /* 理由很长 */
  const why = '这一条很重要，因为它在练习里反复出现。'.repeat(60).slice(0, 1100); await b.size(700, 700); await load3('长理由'); cli(['label', '--by', 'claude', b.file, 'L-02', '必抄', '--why', why]); await b.go(b.url); await openBar();
  const g = await ev(`(()=>{const e=document.querySelector('#rv'),s=e.querySelector('.rva span'),r=e.getBoundingClientRect();return{h:r.height,scroll:s.scrollHeight>s.clientHeight+20,full:s.textContent.length,tip:s.title.length,btn:[...e.querySelectorAll('button')].every(b=>{const q=b.getBoundingClientRect(),t=document.elementFromPoint(q.left+q.width/2,q.top+q.height/2);return t&&b.contains(t)})}})()`);
  check('理由有一千多字：那一条不超过窗口的三分之一，理由自己能滚，按钮都点得到', g.h < 700 / 3 && g.scroll && g.full > 1100 && g.tip === 1100 && g.btn, g); check('要定的那一条还看得见', (await rv()).seen); await b.size(1240);
});

await step('late', async () => {                            /* 答复来晚了：不画到别的文件里，不把旧的盖在新的上面 */
  await b.size(1240); await load3('甲'); const A = fid(), fA = b.file, uA = b.url; await load3('乙'); const B = fid(); b.file = fA; b.url = uA;
  const now = () => ev(`(()=>{const S=__mdnote.S;return{id:S.id,name:S.doc&&S.doc.name,home:!!document.querySelector('.home'),bar:document.querySelector('#bar .name b')?.textContent||'',toast:document.querySelector('#toast').innerText}})()`), look = `document.querySelector('[data-k="L-02"] > .hd > .lk').click()`;
  await b.go(uA); await slow('/api/look', 900); await ev(look); await ev(`(__mdnote.open(${JSON.stringify(B)}),1)`); await sleep(400); let s = await now(); check('换到乙', s.id === B && s.bar === '三级 乙', s);
  await ev(`(()=>{window.__seen=[];const o=new MutationObserver(()=>__seen.push(document.querySelector('#bar .name b')?.textContent));o.observe(document.querySelector('#bar'),{childList:true,subtree:true});return 1})()`); await sleep(900); s = await now();
  check('甲的答复这才到：还是乙，一次都没画成甲，也不说「记下了」', s.bar === '三级 乙' && s.name === '三级 乙' && !(await ev('__seen.join()')).includes('甲') && !s.toast.includes('记下了'), [s, await ev('__seen')]); check('甲那一次照样记下了', log().filter(e => e.t === 'look').length === 1);
  await b.go(uA); await slow('/api/look', 900); await sleep(1500); await ev(look); await click('#bar .name'); await click('.menu button', '回到首页'); await sleep(1500); s = await now(); check('回了首页：答复到了也不把文件画回来', s.home && s.id === null && !s.name, s);
  await b.go(uA); await ev(`(()=>{const f=window.fetch;window.fetch=async(u,o)=>{const r=await f(u,o);if(String(u).startsWith('/api/doc?f=${A}'))await new Promise(z=>setTimeout(z,800));return r};return 1})()`); await ev(`(__mdnote.open(${JSON.stringify(A)}),__mdnote.open(${JSON.stringify(B)}),1)`); await sleep(1300); s = await now(); check('先点甲、又点乙，甲的内容后到：停在乙', s.id === B, s);
  /* 批注存得慢，已经换了文件：去掉的是甲的草稿 */
  await b.go(uA); await click('[data-k="L-03"] > .hd .tools button', '批注'); await type('存得慢'); await slow('/api/comment', 900); await ev(`document.querySelector('.card.new .act button').click()`); await ev(`(__mdnote.open(${JSON.stringify(B)}),1)`); await sleep(1500); s = await now(); check('批注存好时已经在乙：页面不动', s.bar === '三级 乙', s);
  await ev(`(__mdnote.open(${JSON.stringify(A)}),1)`); await sleep(500); check('回到甲：批注在，没有剩下一份没保存的', (await last()).text === '存得慢' && await ev(`Object.keys(__mdnote.S.drafts).length===0&&!document.querySelector('.card.new')`), await ev('JSON.stringify(__mdnote.S.drafts)'));
  check('留在甲的草稿记录里的，是「已经没有了」', await ev(`Object.values(JSON.parse(localStorage['draft:${A}'])).every(e=>e.v===null)&&!localStorage['draft:${B}']`), await ev(`localStorage['draft:${A}']`));
  /* 定标签以前就在路上的一次刷新，定完才到 */
  await load3('倒序'); await holdPolls(); await openBar(); await slow('/api/doc', 900); await ev(`(window.__names=[],new MutationObserver(()=>__names.push(document.querySelector('#rv .rvp').textContent)).observe(document.querySelector('#rv'),{childList:true,subtree:true}),__mdnote.refresh(),1)`); await sleep(150); await click('#rv button', '必抄'); await sleep(400); const r1 = await rv(); await ev('__names.splice(0)'); await sleep(2300); const r2 = await rv();
  check('定好以后，旧的内容才到：不退回去', r1.text.startsWith('没有待定的条目了') && r2.text === r1.text && !(await ev('__names.join()')).includes('第 1 条') && await ev(`document.querySelector('[data-k="L-02"] > .hd .chip').textContent`) === '必抄', [r1.text, r2.text, await ev('__names')]);
  await ev('__fast()'); await click('#rv button', '上一条'); await sleep(350); check('「上一条」还回得到它', (await rv()).cur === 'L-02', await rv());
  /* 答复还在路上，又改了另一处：提示里的「撤销」撤的是它说的那一处，不是最近的那一处 */
  for (const how of ['过标签', '删除']) {
    await load3('撤销谁 ' + how); await holdPolls(); await openBar(); await editing(true); const o = b.read();
    await ev(`(()=>{const f=window.fetch;let first=1;window.fetch=async(u,o)=>{const r=await f(u,o);if(first&&/^\\/api\\/(label|delete)$/.test(u)){first=0;await new Promise(z=>setTimeout(z,1500))}return r};return 1})()`);
    if (how === '删除') { await click('[data-k="L-02"] > .hd .tools button', '⋯'); await click('.menu button', '删除这一段'); } else await click('#rv button', '必抄');
    await sleep(300); const mid = b.read(); await click('[data-k="L-03"] > .hd .chip'); await click('.menu button', '必抄'); await sleep(2200); const both = b.read(), say = await toastInner(), l3 = await labOf('L-03');
    await click('#toast button', '撤销'); await sleep(700); check(`${how}：晚到的「撤销」只撤它说的那一处，后来改的 L-03 留着`, mid !== o && both !== mid && say.includes(how === '删除' ? '已删除' : 'L-02：必抄') && l3 === '必抄' && await labOf('L-03') === '必抄' && await labOf('L-02') === '待定', [say, b.read().slice(0, 700)]);
  }
});
await step('reviewdraft', async () => {                     /* 过标签的时候，别处还有没保存的字 */
  await b.size(1400); await load3('写着批注'); await openBar(); check('在 L-02', (await rv()).cur === 'L-02');
  await select('[data-k="L-02"] .bd', '每个量词'); await click('#pop button', '批注'); await type('这句不懂'); await click('#rv button', '必抄'); await sleep(900); let c = await last();
  check('写着批注时点「必抄」：标签定了，批注也存好了，还在原来的字上', await labOf('L-02') === '必抄' && c && c.text === '这句不懂' && c.pos.st === 'ok' && c.anchor.quote === '每个量词' && await ev(`!document.querySelector('.card .err')&&!document.querySelector('.card.new')`), [c, await text('#side')]);
  /* 正在组字：先不定 */
  await load3('组着字'); await openBar(); const t0 = b.read(); await click('[data-k="L-02"] > .hd .tools button', '批注'); await sleep(200); await b.send('Input.imeSetComposition', { text: 'zhe', selectionStart: 3, selectionEnd: 3 }); await sleep(150); check('正在组字', await ev('__mdnote.S.ime'));
  await ev(`[...document.querySelectorAll('#rv button')].find(b=>b.textContent.startsWith('必抄')).click()`); await sleep(500); check('组着字点「必抄」：不定，说先把字打完，不说工具改不对', b.read() === t0 && (await toastInner()).includes('先把正在打的字打完') && !(await toastInner()).includes('改不对'), await toastInner());
  await b.send('Input.insertText', { text: '这' }); await sleep(150); await click('#rv button', '必抄'); await sleep(700); check('打完再点：定了', await labOf('L-02') === '必抄' && (await toastInner()).includes('L-02：必抄'), await toastInner());
  /* 这一条正开着编辑框 */
  await load3('编辑着'); await editing(true); await click('[data-k="L-02"] > .hd .tools button', '编辑'); await sleep(300); await ev(`(()=>{const t=document.querySelector('.ed textarea');t.setSelectionRange(t.value.length,t.value.length)})()`); await type('补一句。'); await openBar(); await click('#rv button', '必抄'); await sleep(600);
  check('编辑框里的字还在，标签那一行换成了新的', await ev(`(v=>v.endsWith('补一句。')&&v.includes('标签：必抄')&&!v.includes('标签：待定'))(document.querySelector('.ed textarea').value)`), await ev(`document.querySelector('.ed textarea').value`));
  await click('.ed .row button', '保存'); await sleep(600); check('保存：不说有冲突，字和标签都在', await ev(`!document.querySelector('.ed')`) && b.read().includes('补一句。') && await labOf('L-02') === '必抄', await text('.ed .msg'));
  await click('[data-k="L-02"] > .hd .tools button', '编辑'); await sleep(300); await type('甲'); b.api('/api/save', { f: fid(), unit: 'L-02', base: (await b.doc()).parts.find(p => p.key === 'L-02').hash, text: (await b.doc()).parts.find(p => p.key === 'L-02').raw.replace('每个量词都要变。', '别处改的。') }); await sleep(400); await ev('__mdnote.refresh()'); await sleep(400); await click('.ed .row button', '保存'); await sleep(500);
  check('别处改的是正文：照旧说有冲突，不悄悄盖掉', (await text('.ed .msg')).includes('刚刚被别处改过') && b.read().includes('别处改的。'), await text('.ed .msg')); await click('.ed button', '放弃我写的'); await sleep(200);
  /* 表格里一行的标签，和原来没写标签的条目：也一样 */
  await loadText('编辑着 行', '---\nformat: cheatsheet-v1\n---\n# 小抄\n\n## A · 甲\n\n### A-01 有表格\n标签：必抄\n\n| 名称 | 标签 |\n|---|---|\n| 甲 | 待定 |\n| 乙 | |\n\n### A-02 没写标签\n直接是正文。\n'); await editing(true);
  for (const [k, body, want] of [['A-01', { row: 5, value: '可删' }, '| 甲 | 可删 |'], ['A-02', { value: '必抄' }, '### A-02 没写标签\n标签：必抄\n\n直接是正文。补一句。']]) {
    await click(`[data-k="${k}"] > .hd .tools button`, '编辑'); await sleep(300); await ev(`(()=>{const t=document.querySelector('.ed textarea');t.setSelectionRange(t.value.length,t.value.length)})()`); await type('补一句。');
    const r = await b.api('/api/label', { f: fid(), unit: k, ...body }); await ev('__mdnote.refresh()'); await sleep(400); await click('.ed .row button', '保存'); await sleep(600);
    check(`${k}：编辑的时候标签改了，保存不算冲突`, r.ok && await ev(`!document.querySelector('.ed')`) && b.read().includes(want) && b.read().includes('补一句。'), [r.error, b.read().slice(-160)]);
  }
  /* 没写标签的条目：编辑的时候定了标签，又撤销了 */
  const N = '---\nformat: cheatsheet-v1\n---\n# 小抄\n\n## A · 甲\n\n### A-01 有表格\n标签：必抄\n\n| 名称 | 标签 |\n|---|---|\n| 甲 | 待定 |\n| 乙 | |\n| 甲 | 待定 |\n\n### A-02 没写标签\n直接是正文。\n\n### A-03 也没写\n\n空一行的正文。\n', atEnd = `(()=>{const t=document.querySelector('.ed textarea');t.setSelectionRange(t.value.length,t.value.length)})()`, val = () => ev(`document.querySelector('.ed textarea').value`);
  await loadText('编辑着 撤销', N); await editing(true);
  for (const k of ['A-02', 'A-03']) {
    await click(`[data-k="${k}"] > .hd .tools button`, '编辑'); await sleep(300); await ev(atEnd); await type('补一句。'); const v0 = await val(), f0 = b.read();
    await click(`[data-k="${k}"] > .hd .chip`); await click('.menu button', '必抄'); await sleep(500); const v1 = await val(); await click('#live button', '撤销'); await sleep(500); const v2 = await val();
    check(`${k}：定了标签又撤销，正在改的字也跟着回去`, v1.includes('标签：必抄') && v2 === v0 && b.read() === f0, [v1, v2]); await click('.ed .row button', '保存'); await sleep(500);
    check(`${k}：接着保存，不说有冲突，标签没有写回去`, await ev(`!document.querySelector('.ed')`) && b.read() === f0.replace(k === 'A-02' ? '直接是正文。' : '空一行的正文。', x => x + '补一句。'), [await text('.ed .msg'), b.read().slice(-160)]);
  }
  /* 表格里有两行一模一样，编辑框里删掉了一行：分不清改的是哪一行，不能替你改另一行 */
  await click('[data-k="A-01"] > .hd .tools button', '编辑'); await sleep(300); await ev(`(()=>{const t=document.querySelector('.ed textarea');t.value=t.value.replace('| 甲 | 待定 |\\n| 乙','| 乙');t.dispatchEvent(new Event('input'))})()`); const w0 = await val();
  const dup = await b.api('/api/label', { f: fid(), unit: 'A-01', row: 5, value: '必抄' }); await ev('__mdnote.refresh()'); await sleep(400); check('两行一模一样：正在改的字不动', dup.ok && await val() === w0 && !w0.includes('必抄 |'), [dup.error, w0, await val()]);
  const f1 = b.read(); await click('.ed .row button', '保存'); await sleep(500); check('保存时照旧说有冲突，两份都给看', (await text('.ed .msg')).includes('刚刚被别处改过') && b.read() === f1, await text('.ed .msg')); await click('.ed button', '放弃我写的'); await sleep(200);
  /* 卡片上写了退回的原因，按的是下面那一条上的「退回」 */
  await load3('写着原因'); cli(['label', '--by', 'claude', b.file, 'L-02', '必抄', '--why', '主线']); await b.go(b.url); await click('.card.sug button', '退回'); await type('这条会给公式'); await openBar(); await click('#rv .rva button', '退回'); await sleep(600);
  check('原因跟着一起退回去，草稿收走了', cli(['todo', b.file]).includes('这条会给公式') && await ev(`Object.keys(__mdnote.S.drafts).length===0&&__mdnote.S.back===null`), [cli(['todo', b.file]), await ev('JSON.stringify(__mdnote.S.drafts)')]);
  /* 写了原因以后刷新过页面：框收起来了，字还在草稿里 */
  const ask = async n => { await load3(n); cli(['label', '--by', 'claude', b.file, 'L-02', '必抄', '--why', '主线']); await b.go(b.url); await click('.card.sug button', '退回'); await type('这条会给公式'); await sleep(200); };
  await ask('原因 刷新'); await b.go(b.url); await sleep(400); check('刷新以后，原因框是收着的', await ev(`!document.querySelector('.card.sug textarea')&&Object.keys(__mdnote.S.drafts).length===1`)); await openBar(); await click('#rv .rva button', '退回'); await sleep(600);
  check('刷新以后在那一条上退回：原因也带上，说了一声，草稿收走了', cli(['todo', b.file]).includes('这条会给公式') && (await toastInner()).includes('原因也带上了') && await ev(`Object.keys(__mdnote.S.drafts).length===0`), [cli(['todo', b.file]), await toastInner()]);
  await ask('原因 取消'); await click('.card.sug button', '取消'); await sleep(200); check('点「取消」：原因丢掉，能找回来', await ev(`Object.keys(__mdnote.S.drafts).length===0`) && (await toastInner()).includes('已放弃'), await toastInner());
  await click('#toast button', '找回来'); await sleep(200); check('找回来：框开着，字还在', await ev(`document.querySelector('.card.sug textarea')?.value`) === '这条会给公式'); await click('.card.sug button', '取消'); await openBar(); await click('#rv .rva button', '退回'); await sleep(600);
  check('取消过的原因不会带出去', !cli(['todo', b.file]).includes('这条会给公式') && (await b.doc()).suggestions.length === 0, cli(['todo', b.file]));
  await ask('原因 接受'); await b.go(b.url); await click('.card.sug button', '接受'); await sleep(500); check('在卡片上接受了：写过的原因不留着', await labOf('L-02') === '必抄' && await ev(`Object.keys(__mdnote.S.drafts).length===0`), await ev('JSON.stringify(__mdnote.S.drafts)'));
});
console.log(`${only ? '第 ' + only + ' 组：' : ''}${ok} 项通过，${bad} 项不对`); await b.end(); process.exit(bad ? 1 : 0);
