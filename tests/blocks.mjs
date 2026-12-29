/* 题型按块阅读。选择另一块只改变视图，临时样本始终是一份 Markdown。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep} from './browser.mjs';
const sheet = [
  '---','format: cheatsheet-v1','---','','# 练习册','这句话只放在卷首。','',
  '## A · 基础','### A1 · 表达式','#### 知识点',
  '##### A1-01 识别条件','标签：待定','','第一块的独立正文。 [跳到第二块](#A2-01)','',
  '##### A1-02 代入顺序','标签：必抄','','先列条件，再做代入。','',
  ...Array.from({length:34},(_,i)=>'第 '+(i+1)+' 行本块的练习内容。\n'),
  '#### 题目','##### A1-e1 例题一','','先自己作答。','','###### 解答','','第一块的解法。','',
  '### A2 · 换元法','#### 知识点','##### A2-01 变量范围','标签：可删','','第二块的独立正文。','',
  '#### 题目','##### A2-e1 例题二','','第二个题干。','','###### 解答','','第二块的解法。','',
  '## B · 提高','### B1 · 边界条件','#### 知识点','##### B1-01 端点','标签：待定','','第三块的独立正文。',''
].join('\n');
const b = await boot({sheet, shots:process.argv[2]});
const {ev,click,key,go} = b;
const id = new URL(b.url).searchParams.get('f');
const wait = async code => {
  const end=Date.now()+5000;
  while (Date.now()<end) { if (await ev(code)) return; await sleep(50); }
  throw Error('等待超时 '+code+' '+JSON.stringify(b.errs));
};
const current = async k => {
  const names = ['第一','第二','第三'];
  await wait("!!document.querySelector('.block-nav') && __mdnote.S.study.page.includes('"+k+" ·')");
  const body = await ev("document.querySelector('#doc').innerText");
  for (const [i,code] of ['A1','A2','B1'].entries()) assert.equal(body.includes(names[i]+'块的独立正文。'),code===k);
  assert.doesNotMatch(body,/这句话只放在卷首/);
  assert.equal(await ev("document.querySelectorAll('#toc [data-block]').length"),3);
  assert.equal(await ev("document.querySelector('#toc [data-block][aria-current=page]').dataset.block.includes('"+k+" ·')"),true);
  assert.equal(b.read(),sheet);
};
try {
  if (process.argv[2]) {
    b.size = (width,height=820) => b.send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
    await b.size(1260);
    await b.dark(false);
  }
  assert.equal((await b.doc()).practice,null);
  await current('A1');
  assert.match(await ev("document.querySelector('#doc').innerText"),/代入顺序/);
  assert.match(await ev("document.querySelector('#doc').innerText"),/例题一/);
  assert.ok(await ev("document.querySelector('.block-nav .prev').disabled"));
  assert.equal(await ev("document.querySelectorAll('#toc [data-go=\"A2-01\"]').length"),0);
  await ev("scrollTo(0,document.documentElement.scrollHeight)");
  await sleep(250);
  assert.ok(await ev("document.querySelector('.block-nav .next').getBoundingClientRect().bottom<=innerHeight+1"));
  // 页底按筛选跳过无关块，但保留整本的顺序和总数。
  await click('.seg button','待定');
  assert.match(await ev("document.querySelector('.block-nav .next').innerText"),/B1/);
  await click('.block-nav .next'); await current('B1');
  assert.equal(await ev("__mdnote.S.filter"),'待定');
  assert.equal(await ev("document.querySelector('.block-count').textContent"),'第 3 / 3 块');
  assert.ok(await ev("document.querySelector('.block-nav .next').disabled"));
  await click('.block-nav .prev'); await current('A1');
  await click('.seg button','必抄');
  assert.ok(await ev("document.querySelector('.block-nav .next').disabled"));
  assert.ok(await ev("document.querySelector('.block-nav .prev').disabled"));
  await click('.seg button','全部');
  await ev("scrollTo(0,document.documentElement.scrollHeight)");
  await sleep(250);
  const gap = await ev("innerHeight-document.querySelector('#doc').getBoundingClientRect().bottom");
  await b.shot('01-一块到底');
  await click('.block-nav .next');
  await current('A2');
  assert.ok(await ev("scrollY<90"));
  await b.shot('02-第二块');
  await go(b.url); await current('A2');
  await click('#toc [data-block]','B1'); await current('B1');
  assert.ok(await ev("document.querySelector('.block-nav .next').disabled"));
  await click('.block-nav .prev');await current('A2');
  await click('#toc [data-block]','A1');
  await click('#doc a[data-href="#A2-01"]'); await current('A2');
  await click('#bar button','更多');await click('.menu button','启用二轮');
  await wait("!!document.querySelector('#toc .score')");
  await current('A2');
  await click('#toc [data-block]','A1');await current('A1');
  const r = await b.api('/api/comment',{f:id,unit:'A1-01',text:'只在第一块可见的批注'});
  assert.ok(r.ok,r.error);
  await ev('__mdnote.refresh()');
  await click('.card.com .who span');
  await click('.card.com textarea');await b.type('未发的回复草稿');
  await click('#toc [data-block]','A2');
  await current('A2');
  assert.doesNotMatch(await ev("document.body.innerText"),/只在第一块可见的批注/);
  await click('#toc [data-block]','A1');
  assert.equal(await ev("document.querySelector('.card.com textarea').value"),'未发的回复草稿');
  await b.shot('03-二轮分块');
  await click('#toc [data-block]','A2');
  await click('#toc .mask-toggle');
  assert.match(await ev("document.body.innerText"),/第二个题干/);
  assert.doesNotMatch(await ev("document.body.innerText"),/第一块的|换元法|第一块可见|第二块的解法|边界条件/);
  assert.equal(await ev("document.querySelectorAll('[data-block],.block-nav').length"),0);
  await click('#bar button','揭开');await wait("!__mdnote.S.masked");
  await current('A2');
  for(const width of [1181,640,390]) {
    await b.size(width,850);await sleep(130);
    assert.ok(await ev("document.documentElement.scrollWidth<=innerWidth+1"),'窄窗口溢出 '+width);
    assert.ok(await ev("document.querySelector('.block-nav .next').getBoundingClientRect().right<=innerWidth+1"));
  }
  await b.shot('04-窄窗口');
  await b.size(1280);await sleep(200);
  if(await ev("document.querySelector('#toc').hidden"))await click('.tocb');
  await click('#toc .switch-page');
  const full = await ev("document.querySelector('#doc').innerText");
  assert.match(full,/第一块的独立正文/);assert.match(full,/第三块的独立正文/);assert.match(full,/这句话只放在卷首/);
  assert.equal(await ev("document.querySelectorAll('.block-nav').length"),0);
  assert.deepEqual(b.errs,[]);
  assert.equal(b.read(),sheet);
  const path = b.course+'/并列题型.md';
  fs.writeFileSync(path,'# 练习\n## AE · 起步\n首块内容。\n## A2 · 核对\n次块内容。\n');
  await go(b.cli(['open','--no-browser',path]).trim());
  const first = await ev("document.querySelector('#doc').innerText");
  assert.ok(first.includes('首块内容') && !first.includes('次块内容') && gap<72,
    '并列题型应按原文顺序打开，页底余量 '+gap+' 像素，当前内容 '+first);
  await click('.block-nav .next');
  assert.match(await ev("document.querySelector('#doc').innerText"),/次块内容/);
  assert.deepEqual(b.errs,[]);
  console.log('题型分块通过，覆盖未记分、二轮、换页、重开、草稿、遮挡、全文和窄窗口');
} finally { await b.end(); }
