/* 单文件复习稿。每个场景用不同的临时文件，某一项失败不妨碍核查其他边界。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep,HERE} from './browser.mjs';
const fixture = name => fs.readFileSync(HERE+'/fixtures/round2/'+name+'.md','utf8');
const book = fixture('complete'), two = 'On a ring labelled 0 through 6';
const mine = book.replace('##### A1-m1','###### 我的做法\n\n自行列式。\n\n##### A1-m1')
  .replace('###### 解答','###### 我的做法\n\n手写办法。\n\n###### 解答');
const unicode = book.replace('Q-e2 Return','Q-e2 🛠 Return').replace(two,'🎯 先沿外圈移动 $x+7$。 '+two)
  .replace('$-5+2=-3$.',()=>'🛠 沿途位移如下。\n\n$$\nx+9=12\n$$\n\n$-5+2=-3$.');
const b = await boot({sheet:book, shots:process.argv[2]});
const {ev,click,key,shot} = b;
const q = k => '[data-k="'+k+'"]', point = q('A1-01'), ex = q('A1-01e1'), method=q('A1-01/A1-m1 统一正方向');
const e = 'document.querySelector', el = sel => e+'('+JSON.stringify(sel)+')';
const see = sel => ev('!!'+el(sel)+'?.getClientRects().length');
const body = sel => ev(el(sel)+'.innerText');
const count = sel => ev('document.querySelectorAll('+JSON.stringify(sel)+').length');
const fold = k => click(q(k)+' > .hd .fold');
const later = async expression => {
  for (let i=0;i<80;i++) {if(await ev(expression)) return; await sleep(60);}
  throw Error('等待未完成 '+expression);
};
const state = '__mdnote.S';
let file, url, n=0, failed=0;
async function scenario(name, source, check) {
  n++;
  try {
    await b.size(1440,1000); await b.dark(false);
    file = n===1 ? b.file : b.course+'/demo-'+n+'.md';
    if(n===1) url = b.url;
    else {
      fs.writeFileSync(file,source);
      url=b.cli(['open','--no-browser',file]).trim();
      await b.go(url);
    }
    await later('!!window.__mdnote?.S.doc');
    await check();
    assert.equal(fs.readFileSync(file,'utf8'),source,'原文应逐字保持不变');
    console.log('通过',name);
  } catch(err) {
    failed++;
    console.error('失败',name,err.stack.slice(0,600));
    await shot('failed-'+n);
  }
}
async function practice() {
  await click('#bar button','更多'); await click('.menu button','启用二轮');
  await later("!!document.querySelector('#toc .mask-toggle')");
}
async function full() {
  if(await see('.block-head')) await click('.block-head button','回全文');
}
async function enter(all=true) {
  await practice();
  if(all) await full();
  await click('#toc .mask-toggle'); await later(state+'.masked');
}
async function choose(index) {
  await ev("document.querySelector('#bar input').value='';document.querySelector('#bar input').dispatchEvent(new Event('input'))");
  await click('#safe-hits button','第 '+index+' 题');
}
const noLeaks = async () => {
  const exposed = await ev("document.title+' '+document.body.innerText+' '+[...document.querySelectorAll('[title],[aria-label]')].map(e=>[e.title,e.getAttribute('aria-label')].join(' ')).join(' ')");
  assert.doesNotMatch(exposed,/主知识点|关联：|A1-0|B1-0|Q-e|A1-m|APP-a|题源|答案：|demo-7|灯带|自行列式|手写办法|统一正方向|signed displacement and final label.*解答/);
  assert.equal(await ev('document.title'),'闭卷练习');
};
async function leave(label='退出闭卷') {
  await click('#bar button',label);
  await later('!'+state+'.masked');
}
const oneRegion = id => click('#toc [data-special="'+id+'"]');
const returnA = async () => {
  await click('.region-head button','返回 A1');
  assert.equal(await body('.block-count'),'第 1 / 2 块');
  assert.ok(await see(point+' > .hd'));
};
async function openSolution(k) {
  if(!await see(q(k)+' > .in')) await fold(k);
}
async function search(term) {
  await click('#bar input'); await ev("document.querySelector('#bar input').select()");
  await b.type(term);
  await later("!!document.querySelector('.menu[data-find]')");
  return body('.menu[data-find]');
}
try {
  await scenario('旧标签、目录和导出隔离',book, async()=>{
    assert.deepEqual(await ev('[__mdnote.S.doc.sheet,__mdnote.S.doc.counts]'),[false,null]);
    assert.equal(await count('#doc .chip, #bar .seg, #bar .rvb'),0);
    assert.equal(await count('#toc [data-block]'),2);
    assert.equal(await count('#toc [data-special]'),2);
    assert.equal(await count('#doc .bad'),0);
    assert.ok(await count('#doc .katex')>0);
    await click('#bar button','更多'); await click('.menu button','导出');
    assert.doesNotMatch(await body('.menu.form'),/必抄|待定|可删/);
  });
  await scenario('含旧标签的表格和条目仍无可点标签',book.replace('有向位移\n','有向位移\n标签：待定\n\n| 量 | 标签 |\n|---|---|\n| 甲 | 必抄 |\n'),async()=>{
    assert.equal(await count('.chip, #bar .seg, #bar .rvb'),0);
    assert.match(await body('#notice'),/问题 001/);
    await click('.read-warning summary'); assert.match(await body('#notice'),/第 .*行/);
  });
  await scenario('卡片、题目、方法及两种子段独立折叠',mine,async()=>{
    assert.ok(await see(point+'.unit-card') && await see(method+'.unit-card') && await see(ex+'.unit-card'));
    assert.equal(await see(q('A1-01e1/解答')+' > .in'),false);
    assert.ok(await see(q('A1-01e1/我的做法')+' > .in'));
    await fold('A1-01e1/解答'); await fold('A1-01e1/我的做法');
    assert.ok(await see(q('A1-01e1/解答')+' > .in'));
    await fold('A1-01e1'); assert.ok(await see(method) && await see(q('A1-01e2')));
    await fold('A1-01e1'); assert.ok(!await see(q('A1-01e1/解答')+' > .in'));
    assert.equal(await count(q('A1-01e2/解答')),0);
    await fold('A1-01'); assert.ok(await see(q('A1-02')) && await see(method));
    assert.ok(!await see(ex)); await fold('A1-01');
    await fold('A1-01/A1-m1 统一正方向');
    assert.ok(await see(q('A1-02')+' > .in'));
    await fold('A1-01/A1-m1 统一正方向');
    await oneRegion('combined');
    assert.ok(!await see(q('Q-e1/解答')+' > .in'));
    assert.equal(await count(q('Q-e2/解答')),0);
  });
  await scenario('综合题、附录、恢复和块计数',book,async()=>{
    assert.equal(await body('.block-count'),'第 1 / 2 块');
    await shot('01-reading');
    await click('.block-nav .next'); assert.equal(await body('.block-count'),'第 2 / 2 块');
    assert.ok(await ev(el('.block-nav .next')+'.disabled'));
    assert.ok(await see(q('B1-01')+' [data-ref="Q-e1"]'));
    await click('.block-nav .prev');
    await click(point+' [data-ref="Q-e1"]');
    assert.equal(await count(q('Q-e1')),1);
    assert.ok(await see(q('Q-e1')) && !await see(point));
    assert.equal(await count('.block-count,.block-nav'),0);
    assert.doesNotMatch(await body('#doc'),/主知识点：|关联：/);
    await fold('Q-e1/解答');
    assert.ok(await see(q('Q-e1')+' [data-ref="A1-m1"]'));
    assert.match(await body('#doc'),/demo-7/);
    await click(q('Q-e1')+' a[data-ref="Q-e1"]');
    assert.ok(await see(q('Q-e1')+' > .hd'));
    await ev('scrollTo(0,0)'); await sleep(180); await shot('02-combined'); await returnA();
    await click('#doc a[data-href="#APP-a1"]');
    assert.ok(await see('#peek'));assert.equal(await body('.block-count'),'第 1 / 2 块');
    await click('#peek button','跳到原文');
    assert.ok(await see(q('灯带手册/附录/APP-a1 方向表')));
    assert.equal(await count('.block-nav'),0);
    await shot('03-appendix'); await returnA(); await shot('04-return');
    await oneRegion('appendix'); await returnA();
    await oneRegion('combined'); await returnA();
    for(const w of [1200,768,390]) {
      await b.size(w,900); await sleep(200);
      assert.ok(await ev('document.documentElement.scrollWidth<=innerWidth+1'),'窗口宽度 '+w);
    }
    await shot('05-narrow');
    await b.size(1440,1000); await b.dark(true); await sleep(180); await shot('06-dark');
  });
  await scenario('闭卷单点题、我的做法与全文综合题',mine, async()=>{
    await enter(false);
    assert.equal(await count('#safe-hits button'),3);
    await choose(2); assert.match(await body('.stem'),/Find the starting position/);
    await noLeaks(); assert.doesNotMatch(await body('body'),/揭开|揭晓/);
    await click('.blind-nav button','查看全文题目');
    assert.equal(await count('#safe-hits button'),6);
    await choose(6); assert.match(await body('.stem'),/retrace/);
    await noLeaks();
    await click('#bar input'); await b.type('主知识点');
    assert.equal(await count('#safe-hits button'),0);
    await choose(6); await click('.blind-tools button','文字草稿'); await click('#answer'); await b.type('回到起点');
    await ev("window.keep=document.querySelector('#answer');keep.setSelectionRange(1,2);__mdnote.refresh()");
    assert.ok(await ev("keep===document.querySelector('#answer') && keep.selectionStart===1 && keep.value==='回到起点'"));
    assert.ok(await ev("parseFloat(getComputedStyle(document.querySelector('#stage'),'::before').width)>=document.querySelector('#answer').offsetWidth"));
    await shot('07-blind-no-answer');
    await b.go(url); await later(state+'.masked && !!document.querySelector("#answer")');
    await noLeaks(); assert.match(await body('.stem'),/retrace/);
    assert.ok(!await see('#answer')); await click('.blind-tools button','找回文字草稿');
    assert.equal(await ev("document.querySelector('#answer').value"),'回到起点');
    assert.ok(await see('#doc.reader-v2 .blind-page'));
    await leave();
    assert.ok(await see(q('Q-e2')+' .my-attempt'));
    assert.match(await body(q('Q-e2')+' .my-attempt'),/回到起点/);
    await shot('08-draft');
  });
  await scenario('标准解答与纯无解答题',book,async()=>{
    await enter(); await choose(2); assert.match(await body('.stem'),/starting position/);
    await choose(6); assert.match(await body('.stem'),/through 6/);
    await noLeaks(); await choose(5); await noLeaks();
    await leave('揭开并核对');
    assert.ok(await see(q('Q-e1/解答')+' > .in'));
  });
  await scenario('码点换算与安全搜索',unicode,async()=>{
    await enter(); await choose(6);
    assert.match(await body('.stem'),/^🎯 先沿外圈移动/);
    assert.match(await body('.stem'),/final label\.$/);
    await noLeaks();
    for(const word of ['A1-02','关联','B1-01','主知识点']) {
      await ev("(()=>{const s=document.querySelector('#bar input');s.value="+JSON.stringify(word)+";s.dispatchEvent(new Event('input'))})()");
      assert.equal(await count('#safe-hits button'),0);
    }
  });
  await scenario('半残关系、正文诊断、闭卷局部拒绝',book.replace('主知识点：A1-02','主知识点: A1-02'),async()=>{
    await full(); await ev("document.querySelector('[data-k=\"Q-e2\"]').scrollIntoView({block:'center'})");
    assert.match(await body(q('Q-e2')),/主知识点: A1-02/);
    assert.match(await body('#notice'),/问题 001/);
    await click('.read-warning summary'); assert.match(await body('#notice'),/第 .*行/);
    await ev('scrollTo(0,0)'); await sleep(180); await shot('09-diagnostic',true);
    await enter(); await choose(5); await click('.blind-nav button','下一题');
    assert.match(await body('.stem'),/遮住|核对/);
    assert.doesNotMatch(await body('#doc'),/through 6/);
    await noLeaks(); await shot('10-blocked');
    await click('.blind-nav button','上一题'); assert.match(await body('.stem'),/through 7/);
  });
  await scenario('混排答案、链接与原始标签逐题拒绝',book.replace('Start at 3','答案：6 Start at 3')
    .replace('A move','[查表](#APP-a1) A move').replace('Move five places right','<b>test</b> Move five places right'),async()=>{
    await enter();
    for(let i=0;i<3;i++) {
      assert.match(await body('.stem'),/遮住|核对/); await noLeaks();
      await click('.blind-nav button','下一题');
    }
    assert.match(await body('.stem'),/Start at 6/);
  });
  await scenario('字面引用的考点与题源不进入闭卷题干',book.replace('Start at 3','`关联：B1-01` Start at 3')
    .replace('A move','`A1-01` A move').replace('through 7','through 7 (demo-7@1)'),async()=>{
    await enter();
    for (const i of [1,2,5]) {
      if(i===2) await click('.blind-nav button','下一题');
      if(i===5) { await choose(4); await click('.blind-nav button','下一题'); }
      assert.match(await body('.stem'),/核对/);
      await noLeaks();
    }
    await choose(6); assert.match(await body('.stem'),/retrace/);
  });
  await scenario('待认可题干、解答和我的做法均禁用，其他题可用',mine,async()=>{
    await practice(); await full();
    fs.writeFileSync(file,mine.replace('$3-2=1$.','待认可新解答').replace('自行列式。','改动我的做法。')
      .replace('Move five places right','未认可的题干'));
    await ev('__mdnote.refresh()'); await later(state+'.doc.pending.length===3');
    await click('#toc .mask-toggle');
    for(let i=0;i<3;i++){
      assert.match(await body('.stem'),/遮住|核对/); await noLeaks();
      await click('.blind-nav button','下一题');
    }
    assert.match(await body('.stem'),/Start at 6/);
    fs.writeFileSync(file,mine);
  });
  await scenario('正文和解答的字、行内及块级公式在重开后位置一致',unicode,async()=>{
    await full();
    await openSolution('Q-e1/解答');
    const items=[['Q-e2','.bd','沿外圈移动'],['Q-e2','.tex','7'],['Q-e1/解答','.bd','沿途位移'],['Q-e1/解答','.tex.disp','9']];
    for (const [k,selector,token] of items) {
      const area=q(k)+' > .in > .bd';
      assert.doesNotMatch(await body(area),/主知识点|关联|题源/);
      assert.equal(await count(area+' .read-links'),0);
      await b.select(selector==='.bd'?area:area+' '+selector,token);
      const selection = await ev("(()=>{const s=__mdnote.S.sel; return s && [s.unit,__mdnote.S.doc.parts.find(p=>p.key===s.unit).raw.slice(s.s,s.e)]})()");
      assert.deepEqual(selection,[k,token]);
      await click('#pop button','批注'); await b.type('核对 '+token); await key('Enter',4);
      await later(state+'.doc.comments.some(c=>c.text==='+JSON.stringify('核对 '+token)+')');
    }
    await b.go(url); await full(); await openSolution('Q-e1/解答'); await sleep(350);
    const comments=await ev(state+'.doc.comments');
    assert.equal(comments.length,4);
    for(const [k,,token] of items) {
      const c=comments.find(c=>c.text==='核对 '+token);
      assert.equal(c.anchor.quote,token);
      assert.equal(c.pos.st,'ok');
      const raw=await ev(state+'.doc.parts.find(p=>p.key==='+JSON.stringify(k)+').raw');
      assert.equal([...raw].slice(c.pos.s,c.pos.e).join(''),token);
    }
    assert.ok(await count('#bands i')>=4);
    await ev(el(q('Q-e1'))+".scrollIntoView({block:'center'})"); await sleep(230);
    await shot('11-annotations');
  });
  await scenario('方法跨块精确跳转并可返回',book.replace('Start at 6','[统一正方向](#A1-m1) Start at 6'),async()=>{
    await click('.block-nav .next'); await click('#doc a[data-href="#A1-m1"]');
    assert.ok(await see('#peek'));assert.equal(await body('.block-count'),'第 2 / 2 块');
    await click('#peek button','跳到原文');
    assert.ok(await see(method));
    assert.equal(await body('.block-count'),'第 1 / 2 块');
    await click('.block-head button','返回 B1');
    assert.equal(await body('.block-count'),'第 2 / 2 块');
  });
  await scenario('方法重号不猜测',fixture('conflicting'),async()=>{
    await click('#doc a[data-href="#A1-m1"]');
    assert.match(await body('#toast'),/编号重复/);
    assert.ok(!await count('#doc .flash'));
  });
  await scenario('知识点重号与缺失附录',fixture('damaged').replace('参见','[重号](#A1-01) 参见'),async()=>{
    await click('#doc a[data-href="#A1-01"]'); assert.match(await body('#toast'),/编号重复/);
    await click('#doc a[data-href="#APP-a9"]'); assert.match(await body('#toast'),/找不到这个编号或标题/);
    assert.ok(!await count('#doc .flash'));
    await shot('12-damaged');
  });
  await scenario('查找方法、附录、综合题与收起的解答',book,async()=>{
    for(const term of ['统一正方向','小灯环','Two moves','final label is']) {
      const label=await search(term);
      assert.doesNotMatch(label,/没有找到/);
      if(term==='final label is') {
        assert.match(label,/在解答里（没有显示出来）/); assert.doesNotMatch(label,/final label is/);
        await key('Enter'); assert.ok(await see(q('Q-e1/解答')+' > .in'));
      } else {
        await key('Enter'); assert.match(await body('#doc'),new RegExp(term));
      }
    }
  });
  const legacy=fixture('legacy');
  await scenario('旧样例原标签和闭卷',legacy,async()=>{
    assert.ok(await see('#doc .chip') && await see('#bar .seg') && await see('#bar .rvb'));
    await enter(); assert.match(await body('.stem'),/One box holds/); await leave('揭开并核对');
    assert.ok(await see(q('A1-e1/解答')+' > .in'));
  });
  await scenario('旧稿按标签跨空块保持序号',legacy+['A2','A3'].map((k,i)=>
    '\n### '+k+' · 计数\n#### 知识点\n##### '+k+'-01 计数\n标签：'+(i?'待定':'必抄')+'\n\n请核对。\n').join(''),async()=>{
    await click('.seg button','待定');await click('.block-nav .next');
    assert.equal(await body('.block-count'),'第 3 / 3 块');
    await click('.block-nav .prev');assert.equal(await body('.block-count'),'第 1 / 3 块');
    await click('#bar .rvb'); assert.ok(await ev(state+'.rv.on'));
  });
  await scenario('普通文档保留目录、折叠记忆与标题跳转',fixture('plain'),async()=>{
    assert.equal(await count('.unit-card, .chip, [data-special]'),0);
    assert.ok(await see('#toc [data-go]')); await click('.lv3 > .hd .fold');
    await b.go(url); assert.ok(!await see('.lv3 > .in'));
    await click('#doc a[data-href]'); assert.ok(await see('.lv3 > .in'));
  });
  assert.deepEqual(b.errs,[]);
  console.log('阅读验收 '+n+' 组，失败 '+failed+'，跳过 0');
  if(failed) process.exitCode=1;
} finally { await b.end(); }
