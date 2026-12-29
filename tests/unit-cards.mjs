/* 旧格式把方法也编了号。一个题型保留一页，按编号分卡时不能把相邻卡折走。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep} from './browser.mjs';
const sheet = [
  '---','format: cheatsheet-v1','---','','# 复习册','## D · 函数','### D1 · 判断区间内的极值',
  '先看区间是否包含端点。','#### 知识点',
  '##### D1-01 定义域','标签：待定','','求出函数有定义的范围。',
  '##### D1-02 驻点','标签：必抄','','导数为零的点是候选点。',
  '##### D1-03 端点','标签：待定','','检查端点是否在定义域内。',
  '###### 解答方法','','只代入属于区间的端点。','###### 易错','','开区间可能没有最大值。',
  '#### 解答方法','##### D1-04 合并候选点','标签：待定','','比较所有候选点的函数值。',
  '#### 题目','##### D1-e1 例一','','求 $x^2$ 在 $[-1,2]$ 上的最大值。','###### 解答','','最大值为 4。',
  '##### D1-e2 例二','','求 $x^2$ 在 $(-1,2)$ 上的最大值。','###### 解答','','不存在最大值。',
  '#### 易错','##### D1-05 **范围**与最值','标签：可删','','注意区间。',
  ...Array.from({length:53},(_,i)=>'### D'+(i+2)+' · 拓展练习\n#### 知识点\n##### D'+(i+2)+'-01 样例\n标签：'+(i===1?'必抄':'待定')+'\n\n内容。')
].join('\n');
const b = await boot({sheet, shots:process.argv[2]});
const {ev,click} = b;
const q = k => '[data-k="'+k+'"]';
const seen = s => ev('!!document.querySelector('+JSON.stringify(s)+')?.getClientRects().length');
const visibleText = s => ev('document.querySelector('+JSON.stringify(s)+').innerText');
const fold = k => click(q(k)+' > .hd > .fold');
const headings = ['D1-01','D1-02','D1-03','D1-04','D1-e1','D1-e2','D1-05'];
async function shown() {
  assert.equal(await visibleText('.block-count'),'第 1 / 54 块');
  for(const k of headings) assert.ok(await seen(q(k)+' > .hd'), k+' 标题不应消失');
}
try {
  await b.size(1440,1080);
  await shown();
  for(const group of ['知识点','解答方法','题目','易错']) {
    const sel = '[data-k$="D1 · 判断区间内的极值/'+group+'"] > .hd';
    assert.ok(!await seen(sel+' > .fold'),group+' 不能单击收掉整组');
    await click(sel+' h4'); await shown();
  }
  for(const k of headings) assert.ok(await seen(q(k)+'.unit-card'),k+' 应单独成卡');
  for(const [k,word] of [['D1-04','解答方法'],['D1-05','易错'],['D1-e1','题 1']]) {
    const title = await visibleText(q(k)+' > .hd');
    assert.ok(!title.includes(k) && title.includes(word),title);
    const label = await visibleText('#toc [data-go="'+k+'"]');
    assert.ok(!label.includes(k) && label.includes(word),label);
  }
  assert.ok((await visibleText(q('D1-03')+' > .hd')).includes('D1-03'));
  await fold('D1-03/解答方法');
  assert.ok(!await seen(q('D1-03/解答方法')+' > .in'));
  assert.ok(await seen(q('D1-03/易错')+' > .in'));
  assert.ok(await seen(q('D1-04')+' > .in'));
  await shown();
  await fold('D1-03'); await shown();
  assert.ok(!await seen(q('D1-03/解答方法')));
  await click('#toc [data-go="D1-03"]');
  assert.ok(await seen(q('D1-03/解答方法')));
  assert.ok(!await seen(q('D1-03/解答方法')+' > .in'));
  await fold('D1-03/解答方法');
  await click('#toc [data-go="D1-e1"]');
  assert.ok(await seen(q('D1-e1')+' > .in'));
  assert.ok(!await seen(q('D1-e1/解答')+' > .in'));
  await fold('D1-e1/解答');
  await fold('D1-e2');
  await fold('D1-e1');
  assert.ok(await seen(q('D1-e2')+' > .in'));
  await fold('D1-e1');
  assert.ok(!await seen(q('D1-e1/解答')+' > .in'));
  await shown();
  await click('#bar button','更多'); await click('.menu button','全部收起');
  await shown();
  assert.ok(!await seen(q('D1-02')+' > .in'));
  await click('.block-nav .next');assert.ok(await seen(q('D2-01')+' > .in'));
  await click('.block-nav .prev');await shown();
  await click('#bar button','更多');await click('.menu button','全部展开');await shown();
  await b.select(q('D1-04')+' > .hd h5','合并候选点');
  const sel=await ev('(()=>{let s=__mdnote.S.sel; return [s?.unit,s?.quote,__mdnote.S.doc.parts.find(p=>p.key===s?.unit)?.raw.slice(s.s,s.e)]})()');
  assert.deepEqual([sel[0],sel[2]],['D1-04','合并候选点']);
  await click('#pop button','标记');await sleep(450);
  assert.equal((await b.doc()).comments[0].anchor.quote,'合并候选点');
  await click('#bar button','更多');await click('.menu button','启用二轮');
  await sleep(400);
  const old = (await b.doc()).practice;
  assert.equal(old.topics.length,54);assert.ok(old.units['D1-04']);
  assert.ok(!old.units['D1-03/解答方法']);
  await shown();
  await b.shot('cards-preview');
  await click('.seg button','必抄');
  assert.ok(!await seen(q('D1-04')) && await seen(q('D1-02')));
  await click('.block-nav .next');
  assert.equal(await visibleText('.block-count'),'第 3 / 54 块');
  assert.equal(await ev('__mdnote.S.filter'),'必抄');
  assert.ok(await seen(q('D3-01')));
  assert.ok(await ev("document.querySelector('.block-nav .next').disabled"));
  await click('.block-nav .prev');
  assert.equal(await visibleText('.block-count'),'第 1 / 54 块');
  await click('.seg button','全部');
  await click('.block-nav .next');assert.ok(await seen(q('D2-01')));
  await click('.block-nav .prev');
  await click('#toc .mask-toggle');await sleep(220);
  assert.doesNotMatch(await visibleText('#doc'),/合并候选点|最大值为 4|开区间可能/);
  await click('#bar button','揭开');await sleep(450);await shown();
  for(const width of [1240,640,390]) {
    await b.size(width,850);await sleep(140);
    assert.ok(await ev("document.documentElement.scrollWidth <= innerWidth+1"),'窄屏 '+width);
    await shown();
  }
  assert.equal(b.read(),sheet);
  const plain=b.course+'/普通.md';
  fs.writeFileSync(plain,'# 练习\n## 章节\n### 解答方法\n#### 说明\n一段文字。\n');
  await b.go(b.cli(['open','--no-browser',plain]).trim());
  assert.equal(await ev("document.querySelectorAll('.unit-card').length"),0);
  await click('.lv3 > .hd .fold');assert.ok(!await seen('.lv4'));
  assert.deepEqual(b.errs,[]);
  console.log('知识点卡片通过，54 块、分类、单卡、题解、目录、选择、标记、二轮、筛选、遮挡、窄屏与普通文档');
} finally { await b.end(); }
