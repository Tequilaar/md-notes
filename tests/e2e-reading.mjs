/* 基础阅读、批注、建议和编辑。 */
import fs from 'node:fs';
import { sleep } from './browser.mjs';

export async function reading({
  b, step, check, approveNew, editing, CMD, cards, text, cli, orig, last,
}) {
  const { ev, click, select, type, key, shot } = b;

  const overlap = `(()=>{const c=[...document.querySelectorAll('.card')].filter(e=>e.offsetHeight&&getComputedStyle(e).visibility!=='hidden').map(e=>e.getBoundingClientRect()).sort((a,b)=>a.top-b.top);for(let i=1;i<c.length;i++)if(c[i].top<c[i-1].bottom-.5)return i;return 0})()`;
  const bandH = `[...document.querySelectorAll('#bands i')].map(e=>Math.round(e.getBoundingClientRect().height*10)/10)`;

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
    cli(['example', '--by', 'codex', b.file, 'L-01', '--title', '例'], '题目 $y$\n--- 解答 ---\n答案'); await b.move(30, 500); await sleep(2700); check('审批前正文不变', !b.read().includes('L-01e1 例')); await approveNew(); check('批准例题后进来，标「新」', b.read().includes('#### L-01e1 例\n\n题目 $y$\n\n##### 解答\n\n答案') && (await ev(`!!document.querySelector('[data-k="L-01e1"] .new')`)));
    await click('[data-k="L-01"] > .in .exh'); await b.ev(`document.querySelector('[data-k="L-01e1"]').scrollIntoView({block:'center'})`); await click('[data-k="L-01e1"] > .hd .tools button', '⋯'); await click('.menu button', '删除这一段'); await sleep(400); check('删除连同解答', !b.read().includes('答案')); await click('#toast button', '撤销'); await sleep(400); check('撤销删除', b.read().includes('答案'));
  });
  await step('lost', async () => {
    const id = (await b.doc()).comments.find(c => c.anchor.quote === '变量前面').id; await click('.card', '我'); await b.write(b.read().replace('不能写在变量前面', '')); await b.move(30, 500); await sleep(2700); await click('.card.pend button', '保留新的'); await sleep(400);
    check('原文删掉了：批注还在，说明找不到', (await text('#side')).includes('重新选位置'), (await b.doc()).comments.find(c => c.id === id).pos); await click('.card button', '重新选位置'); await select('[data-k="L-02"] .bd', '贴着谓词'); await click('#pop button', '连到这里'); await sleep(400); check('重新连上', (await b.doc()).comments.find(c => c.id === id).pos.st === 'ok');
  });
  await step('ime', async () => {
    await select('[data-k="L-02"] .bd', '拆蕴含'); await click('#pop button', '批注'); await b.send('Input.imeSetComposition', { text: 'zhe li', selectionStart: 6, selectionEnd: 6 }); cli(['add', '--by', 'claude', b.file, 'P', '--title', '边打字边来的'], '正文'); await sleep(2700); check('拼音没打完时页面不动', await ev(`document.activeElement.value`) === 'zhe li'); await b.send('Input.insertText', { text: '这里' }); await sleep(100); check('拼音能正常上屏', await ev(`document.activeElement.value`) === '这里', await ev(`document.activeElement.value`)); await key('Enter', CMD); await sleep(500); check('保存后能看到提议，正文仍然不变', (await text('#notice')).includes('边打字边来的') && !b.read().includes('边打字边来的')); await approveNew(); check('同意后写入', b.read().includes('边打字边来的') || (await sleep(2500), b.read().includes('边打字边来的')));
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
    cli(['suggest', '--by', 'codex', b.file, 'L-02', '--why', '换符号'], '<<<<<<< 原文\nA\\land\\neg\n=======\nA\\,\\lor\\,\\neg\n>>>>>>> 改成'); await b.move(30, 500); await sleep(2600); check('公式里改一小截：卡片上画整条公式', await ev(`[...document.querySelectorAll('.card.sug')].some(c=>c.innerText.includes('换符号')&&c.querySelectorAll('.katex').length===2&&[...c.querySelectorAll('.tx')].every(e=>!e.innerText.includes('\\\\')))`), await text('.card.sug'));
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
}
