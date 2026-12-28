/* 复审里容易遗漏的切块路径。鼠标和键盘事件只发往临时的无头页面。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep} from './browser.mjs';

const header = '---\nformat: cheatsheet-v1\n---\n# 练习\n';
const sheet = header+'## A1 · 入口\n### A1-01 启动\n标签：待定\n\n[接着读](#A2-01)\n\n'+
  '开始练习。\n\n'+'第一块示例。\n\n'.repeat(36)+'## A2 · 核对\n### A2-01 复核\n标签：待定\n\n第二块示例。\n';
const b = await boot({sheet, shots:process.argv[2]});
const {ev,click,key} = b;
let passed = 0;
const failed = [];
const post = async (name, data) => {
  const f = new URL(b.url).searchParams.get('f');
  const result = await b.api('/api/'+name,{f,...data});
  assert.ok(result.ok,result.error);
  return result;
};
const refresh = () => ev('__mdnote.refresh()');
async function test(name, fn) {
  try {
    await fn();
    passed++;
    console.log('通过',name);
  } catch (e) {
    failed.push(name);
    console.error('不对',name,e.message.slice(0,250));
  }
}
async function load(text=sheet) {
  await b.size(1280,820);
  b.file = b.course+'/试读'+(passed+failed.length)+'.md';
  fs.writeFileSync(b.file,text);
  b.url = b.cli(['open','--no-browser',b.file]).trim();
  await b.go(b.url);
  assert.ok(await ev('!!window.__mdnote?.S.doc'));
}
async function reply() {
  await post('comment',{unit:'A1-01',text:'换页前的批注'});
  await refresh();
  await click('.card.com .who span');
  await click('.card.com textarea');
  await b.type('只写了半句');
}
try {
  for (const [name,text,first,count] of [
    ['编号模块下两个题型','# 练习\n## M1 · 模块\n### T1 · 正题\n甲\n### T2 · 练习\n乙\n','T1',2],
    ['空格分隔的字母题型','# 练习\n## AE 起步\n甲\n## A2 核对\n乙\n','AE',2],
    ['带概述的题型',header+'## 概述\n甲\n## A2 核对\n### A2-01 示例\n标签：待定\n\n乙\n','概述',2],
    ['前言和两个编号题型','# 练习\n## 概述\n甲\n## A1 记录\n乙\n## A2 核对\n','概述',3],
    ['普通文档的孤立编号','# 备忘\n## 前言\n甲\n## A1 核对\n乙\n## 附记\n','',0],
  ]) {
    await test(name,async()=>{
      await load(text);
      const page = await ev('__mdnote.S.study.page');
      assert.equal(await ev("document.querySelectorAll('#toc [data-block]').length"),count);
      if (first) assert.ok(page.includes(first),page);
      else assert.equal(page,'');
      const body = await ev("document.querySelector('#doc').innerText");
      assert.ok(body.includes('甲'));
      assert.equal(body.includes('乙'), !first);
      assert.equal(b.read(),text);
    });
  }
  for (const method of ['链接','菜单']) await test(method+'切块保留回复',async()=>{
    await load();
    await reply();
    if (method==='链接') {
      await click('#doc a[data-href="#A2-01"]');
      assert.match(await ev('__mdnote.S.study.page'),/A2/);
      await click('#toc [data-block]','A1');
    } else {
      await click('#bar button','更多');
      await click('.menu button','回全文');
      assert.equal(await ev('__mdnote.S.study.page'),'');
    }
    await sleep(250);
    assert.deepEqual((await b.doc()).comments[0].replies,[]);
    assert.equal(await ev("document.querySelector('.card.com textarea')?.value"),'只写了半句');
    assert.equal(b.read(),sheet);
  });
  await test('窄窗口开卡时能点页底',async()=>{
    await load();
    await reply();
    for (const width of [960,640,390]) {
      await b.size(width,780);
      await sleep(140);
      await ev('scrollTo(0,document.documentElement.scrollHeight)');
      await sleep(230);
      assert.ok(await ev("!!document.querySelector('#side .card.on')?.offsetHeight"));
      assert.ok(await ev(`(()=>{const e=document.querySelector('.block-nav .next'),r=e.getBoundingClientRect();
        return r.bottom<=innerHeight && r.top>=0 && e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))})()`),'页底按钮被遮住 '+width);
      assert.ok(await ev('document.documentElement.scrollWidth <= innerWidth+1'));
      const gap = await ev("document.querySelector('.card.on').getBoundingClientRect().top-document.querySelector('.block-nav').getBoundingClientRect().bottom");
      assert.ok(gap>=0 && gap<120,'开卡后页底留白 '+gap);
    }
    await b.shot('窄屏开卡换块');
    await click('.block-nav .next');
    assert.match(await ev('__mdnote.S.study.page'),/A2/);
    assert.deepEqual((await b.doc()).comments[0].replies,[]);
  });
  await test('全篇标签与当前块统计分开',async()=>{
    await load();
    await post('practice/start',{});
    b.cli(['r2-attempt','--by','codex',b.file],JSON.stringify({attempt_id:'one',mode:'closed_book',
      source:'toy',units:[{unit:'A2-01',result:'wrong'}],causes:[{cause_id:'err',unit:'A2-01'}]}));
    await post('delete',{stamp:(await b.doc()).stamp,unit:'A2-01'});
    await refresh();
    assert.equal((await b.doc()).practice.score,1);
    assert.equal((await b.doc()).practice.topics[0].score,0);
    assert.ok(await ev("!!document.querySelector('#toc [data-block]')"));
    assert.equal(await ev("!!document.querySelector('#toc .detached')"),false);
    assert.match(await ev("document.querySelector('#live').innerText"),/全文/);
    assert.match(await ev("document.querySelector('.rvb').title"),/全文/);
    await b.shot('本块和全文');
    await click('#toc .switch-page');
    assert.ok(await ev("!!document.querySelector('#toc .detached')"));
  });
  await test('刷新后继续写退回理由',async()=>{
    await load();
    b.cli(['suggest','--by','codex',b.file,'A1-01','--why','再试'],
      '<<<<<<< 原文\n开始练习。\n=======\n换个例子。\n>>>>>>> 改成\n');
    await refresh();
    await click('.card.sug .act button','退回');
    await b.type('再换一个方向');
    await b.go(b.url);
    assert.doesNotMatch(await ev("document.querySelector('#notice').innerText"),/原卡片已变动/);
    assert.equal(await ev("!!document.querySelector('.card.sug textarea')"),false);
    await click('.card.sug .act button','退回（有草稿）');
    assert.equal(await ev("document.querySelector('.card.sug textarea')?.value"),'再换一个方向');
    assert.equal((await b.doc()).suggestions[0].state,'open');
    assert.equal(b.read(),sheet);
  });
  await test('删除提示消失后仍先撤销批注删除',async()=>{
    await load();
    await post('label',{unit:'A1-01',value:'必抄'});
    const saved=b.read();
    const c=await post('comment',{unit:'A1-01',text:'这条可以找回'});
    await refresh();
    await click('.card.com .who span');
    await key('Backspace');
    assert.ok(await ev("!!document.querySelector('#toast [data-removed]')"));
    assert.equal((await b.doc()).comments.length,0);
    await sleep(9200);
    assert.equal(await ev("!!document.querySelector('#toast [data-removed]')"),false);
    await key('z',4,'KeyZ');
    assert.equal(b.read(),saved);
    assert.equal((await b.doc()).comments[0]?.id,c.id);
  });
  assert.deepEqual(b.errs,[]);
  assert.deepEqual(failed,[]);
  console.log('切块与撤销复审通过 '+passed+' 项');
} finally { await b.end(); }
