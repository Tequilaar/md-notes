/* 标签数量、逐条核对和冲突处理。 */
import fs from 'node:fs';
import { sleep } from './browser.mjs';

export async function labels({
  b, step, check, approveLabel, CMD, text, cli, deep, fid, loadText, labOf, counts, onPage, rv,
  ALT, CTRL, SHIFT, hit, openBar, toastInner, holdPolls,
}) {
  const { ev, click, select, shot } = b;

  /* ---- 第 15 组：数标签、过标签 ---- */
  const sampleText = f => fs.readFileSync(new URL('./' + f, import.meta.url), 'utf8');
  const tocN = t => ev(`(()=>{const e=[...document.querySelectorAll('#toc button')].find(e=>e.textContent.replace(/\\s+/g,'').includes(${JSON.stringify(t.replace(/\s+/g, ''))}));return e&&{n:e.dataset.n||'',drawn:getComputedStyle(e,'::after').content.replace(/"/g,''),title:e.title}})()`);
  const used = async () => { const x = await ev(`__kd.splice(0).join()`); return x; };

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
    await approveLabel(b); await sleep(500); s = await rv();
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
  const longSheet = () => '---\nformat: cheatsheet-v1\n---\n\n# 长的小抄\n\n' + [...'ABCDEFGH'].map(m => `## ${m} · 模块 ${m}\n\n` + [1, 2, 3].map(i => `### ${m}-0${i} ${m} 的第 ${i} 条\n标签：${['必抄', '待定', '可删'][i - 1]}\n\n` + [1, 2, 3, 4, 5, 6, 7, 8].map(j => `${m}${i} 的第 ${j} 段话。`).join('\n\n') + '\n').join('\n')).join('\n');
  const bring = async (k, y = 70) => { await ev(`scrollBy(0,document.querySelector('[data-k="${k}"]').getBoundingClientRect().top-${y})`); await sleep(300); };      /* 把这一段的标题滚到离窗口上边 y 的地方 */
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
    await b.api('/api/delete', { f: fid(), stamp:(await b.doc()).stamp, unit: 'G-02' }); await ev('__mdnote.refresh()'); await sleep(700); s = await rv();
    check('现在这一条被删了：接着看后面那一条', s.cur === 'H-02' && s.text === '待定 7 条 · 第 7 条' && s.seen, s);
    await b.api('/api/delete', { f: fid(), stamp:(await b.doc()).stamp, unit: 'H-02' }); await ev('__mdnote.refresh()'); await sleep(700); s = await rv();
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
    for (const k of (await docB()).parts.filter(p => p.id && !/e\d+$/.test(p.id)).map(p => p.key)) await b.api('/api/delete', { f: idB, stamp:(await docB()).stamp, unit: k });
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
}
