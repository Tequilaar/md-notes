/* 跨组回归。保留原有顺序，最后模拟输入法和延迟答复。 */
import fs from 'node:fs';
import { sleep } from './browser.mjs';

export async function regressions({
  b, step, check, approveNew, editing, cards, text, cli, last, deep, fid, val, load3, log,
  toastText, tagsOn, loadText, labOf, onPage, rv, hit, openBar, toastInner, holdPolls,
}) {
  const { ev, click, select, type, key, shot } = b;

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
      await load3('独立编号' + bad.slice(0,3));
      const c = 'c-9"]<b id="pwn">'; fs.writeFileSync(b.file.replace(/\.md$/, '.批注.jsonl'), JSON.stringify({ ...e, id: bad }) + '\n' + JSON.stringify({ id: c, at, by: 'user', t: 'comment', unit: 'L-03', text: '一句话' }) + '\n' + JSON.stringify({ id: 'r-"><b id="pwn">', at, by: 'codex', t: 'reply', to: c, text: '一句回答' }) + '\n'); b.errs.length = 0; b.reqs.length = 0; await b.go(b.url); await sleep(1200);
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
    cli(['add', '--by', 'claude', b.file, 'L', '--title', '新来的一条'], '正文一句'); await ev('__mdnote.refresh()'); await approveNew(); await sleep(500); let p = await ev(onPage);
    check('按「待定」看的时候 AI 加了一条：它也显示出来，和按钮上的数一样', p0.items === 1 && p.btn[2] === 2 && p.items === 2 && await ev(`document.querySelector('[data-k="L-04"]').offsetHeight>0`), [p0, p]);
    await click('[data-k="L-02"] > .hd .chip'); await click('.menu button', '必抄'); await sleep(400); check('改了标签的照旧先变灰，不马上消失', await ev(`(e=>e.offsetHeight>0&&e.classList.contains('stale'))(document.querySelector('[data-k="L-02"]'))`));
    await click('#live .seg button', '可删'); await sleep(200); const n = (await ev(onPage)).items; cli(['add', '--by', 'claude', b.file, 'L', '--title', '又一条'], '正文'); await ev('__mdnote.refresh()'); await approveNew(); await sleep(500); p = await ev(onPage); check('对不上现在这个标签的新条目，不显示', p.items === n && p.btn[2] === 2, p);
    /* 标签整个没了：按钮不画了，就不能还藏着一部分 */
    await load3('筛选 没标签了'); await b.api('/api/mode', { stamp:(await b.doc()).stamp, f: fid(), strict: false }); await b.go(b.url); await click('#live .seg button', '必抄'); await sleep(200); check('先筛掉了一些', await ev(`document.querySelectorAll('.pt.off').length`) > 0);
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
}
