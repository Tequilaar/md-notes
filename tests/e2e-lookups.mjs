/* 查阅次数和快捷标签。 */
import fs from 'node:fs';
import { sleep } from './browser.mjs';

export async function lookups({
  b, step, check, editing, CMD, text, cli, last, load5, load3, log, toastText, tagsOn,
}) {
  const { ev, click, select, type, key, shot } = b;

  /* ---- 「查过」和批注上的快捷标签（第 14 组）：点一下记一次、数字、撤销、表格的一行、卡片上的标签 ---- */
  const today = (() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; })();
  const lk = k => ev(`(()=>{const e=document.querySelector('[data-k="${k}"] > .hd > .lk');return e&&{t:e.textContent,o:getComputedStyle(e).opacity,has:e.classList.contains('has'),tip:e.title}})()`);
  const rect = `e=>{const r=e.getBoundingClientRect();return[r.left+scrollX,r.top+scrollY,r.width,r.height].map(x=>Math.round(x*100)/100)}`;
  const hdGeo = k => ev(`(()=>{const R=${rect},p=document.querySelector('[data-k="${k}"]'),hd=p.querySelector(':scope > .hd');return JSON.stringify({hd:R(hd),title:R(hd.querySelector('h1,h2,h3,h4,h5,h6')),chip:R(hd.querySelector('.chip')),lk:R(hd.querySelector('.lk')),tools:R(hd.querySelector('.tools')),body:R(p.querySelector('.bd')),first:R(p.querySelector('.bd > *'))})})()`);
  const heights = sel => ev(`JSON.stringify([...document.querySelectorAll(${JSON.stringify(sel)})].filter(e=>e.offsetParent).map(e=>Math.round(e.getBoundingClientRect().height*100)/100))`);
  const without = async f => { await ev(`document.head.append(Object.assign(document.createElement('style'),{id:'nolk',textContent:'.lk{display:none!important}'}))`); const r = await f(); await ev(`document.getElementById('nolk').remove()`); return r; };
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
    check('开着「先同意再改」：先问我', (await b.doc()).strict && (await b.doc()).pending.length >= 2, (await b.doc()).pending.map(x => x.key)); for (let i = 0; i < 6 && (await b.doc()).pending.length; i++) await b.api('/api/pending', { f, stamp:(await b.doc()).stamp, seen:Object.fromEntries((await b.doc()).pending.map(x=>[x.key,x.v])), unit: (await b.doc()).pending[0].key, keep: true }); await b.go(b.url); await sleep(400);      /* 用户把这些改动都留下 */
    const d2 = await b.doc(); check('工具外面：D5-01 现在是新插进来的一条，原来的那一条改成了 D5-02', d2.pending.length === 0 && d2.parts.find(p => p.key === 'D5-01').title === 'D5-01 新插进来的一条' && d2.parts.find(p => p.key === 'D5-02').title === 'D5-02 量词的否定', d2.pending);
    s = await lk('D5-01'); check('新的 D5-01 上不显示别人的次数，悬停时说有对不上的', s.t === '查过' && !s.has && s.tip.includes('另有 2 次是以前记在这个编号下面的'), s);
    check('表格跟着原来那一条去了 D5-02：那里的行也不冒领次数', await ev(`[...document.querySelectorAll('[data-k="D5-02"] td.lc .lk')].length===3&&[...document.querySelectorAll('[data-k="D5-02"] td.lc .lk')].every(e=>e.textContent==='查过')`));
    const out2 = cli(['lookups', b.file]); check('命令行里列在「原处已经不在的」，写着记的时候的标题和现在的标题', out2.includes('D5-01 量词的否定（编号还在，标题换了，现在是「新插进来的一条」）  查过 1 次') && out2.includes('D5-01 量词的否定「全称的否定」这一行（编号还在，标题换了，现在是「新插进来的一条」）  查过 1 次') && !out2.includes('D5-01 新插进来的一条  查过'), out2);
    const e = b.errs.filter(x => !/409|422|ERR_|404/.test(x)); check('控制台没有报错', e.length === 0, e.slice(0, 4));
  });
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
}
