/* 复审后的页面验收。静默浏览器只读写自己生成的临时笔记。 */
import assert from 'node:assert/strict';
import {boot,sleep} from './browser.mjs';
const sheet = [
  '---','format: cheatsheet-v1','---','','# 样本','## L · 第一组',
  '### L-01 甲','标签：待定','','待修改的字。','',
  '### L-02 乙','标签：待定','','保留原文。','',
  '#### L-02e1 题目','','一加一等于几？','','##### 解答','','这里才是答案。','',
  '## M · 第二组','### M-01 丙','标签：待定','','另一个知识点。',''
].join('\n');
const b = await boot({sheet});
const {ev,click,key,cli} = b;
const id = new URL(b.url).searchParams.get('f');
const post = async (name,args={}) => {
  const r = await b.api('/api/'+name,{f:id,...args});
  assert.ok(r.ok,r.error);
  return r;
};
const wait = async code => {
  const until = Date.now()+4500;
  while (Date.now()<until) {
    if (await ev(code)) return;
    await sleep(50);
  }
  throw Error('未看到 '+code);
};
const update = () => ev('document.activeElement?.blur();__mdnote.refresh()');
const failures = [];
let passed = 0;
async function probe(name,fn) {
  try { await fn(); passed++; console.log('通过',name); }
  catch(e) { failures.push(name); console.error('不对',name,e.message.slice(0,320)); }
}
try {
  await probe('过标签时副屏已同步，第一次按键不改当前条或下一条', async () => {
    await click('#live button','过标签');
    await wait("__mdnote.S.rv.cur?.k==='L-01'");
    try {
      await post('label',{unit:'L-01',value:'可删'});
      await wait("__mdnote.S.doc.parts.find(p=>p.key==='L-01').label==='可删'");
      const changed = b.read();
      await key('1',0,'Digit1');
      assert.equal(b.read(),changed);
      assert.equal(await ev('__mdnote.S.rv.cur?.k'),'L-01');
      await key('1',0,'Digit1');
      await wait("__mdnote.S.rv.cur?.k==='L-02'");
      const doc = await b.doc();
      assert.equal(doc.parts.find(p=>p.key==='L-01').label,'必抄');
      const second = doc.parts.find(p=>p.key==='L-02');
      assert.equal(second.label,'待定');
      await post('save',{unit:'L-02',base:second.hash,text:second.raw.replace('保留原文。','另一窗口修改了这段。')});
      await wait("__mdnote.S.doc.parts.find(p=>p.key==='L-02').raw.includes('另一窗口修改了这段。')");
      const edited = b.read();
      await key('3',0,'Digit3');
      assert.equal(b.read(),edited);
      assert.equal(await ev('__mdnote.S.rv.cur?.k'),'L-02');
      const current = (await b.doc()).parts.find(p=>p.key==='L-02');
      await post('save',{unit:'L-02',base:current.hash,text:second.raw});
    } finally {
      await click('#rv button','关');
      for (const unit of ['L-01','L-02']) await post('label',{unit,value:'待定'});
      await update();
    }
  });
  await post('practice/start');
  const c = await post('comment',{unit:'L-02',text:'个人批注'});
  const p = (await b.doc()).parts.find(p => p.key==='L-01');
  await post('save',{unit:'L-01',base:p.hash,text:p.raw.replace('待修改的字。','保存过的正文。')});
  await update();
  const saved = b.read();
  await probe('退格删除再按撤销不会回退正文',async()=>{
    await click('.card.com .who span');
    await key('Backspace');
    await wait('!__mdnote.S.doc.comments.length');
    await key('z',4,'KeyZ');
    assert.equal(b.read(),saved);
    assert.equal((await b.doc()).comments[0]?.id,c.id);
  });
  if (b.read()!==saved) { b.write(saved);await update(); }
  await probe('作答重开需要确认并能找回',async()=>{
    await click('#toc .mask-toggle');
    await click('#answer');
    await b.type('第一份答案草稿');
    await click('.blind-nav button','重新作答');
    assert.equal(await ev("document.querySelector('#answer').value"),'第一份答案草稿');
    await click('.blind-nav button','开始新作答');
    assert.equal(await ev("document.querySelector('#answer').value"),'');
    await click('#answer');await b.type('第二份尝试');
    await b.go(b.url);
    await wait('!!document.querySelector("#answer")');
    await click('.previous-answers summary');
    await click('.previous-answers button','找回');
    assert.equal(await ev("document.querySelector('#answer').value"),'第一份答案草稿');
    assert.doesNotMatch(await ev("document.body.innerText"),/第二份尝试|这里才是答案/);
    await click('#bar button','揭开');
    await wait('!__mdnote.S.masked');
    assert.match(await ev("document.body.innerText"),/第一份答案草稿/);
    assert.equal(b.read(),saved);
  });
  if (await ev('__mdnote.S.masked')) {await click('#bar button','揭开');await wait('!__mdnote.S.masked');}
  const submit = text => cli(['suggest','--by','codex',b.file,'L-02','--why','再试'],
    '<<<<<<< 原文\n保留原文。\n=======\n'+text+'\n>>>>>>> 改成\n');
  await probe('新建议替换旧卡片后仍能看到半句回复',async()=>{
    submit('改成第一句');
    const s = (await b.doc()).suggestions[0];
    await post('decide',{to:s.id,ok:false,...s.preview});
    cli(['reply','--by','codex',b.file,s.id],'还有一个解释');
    await update();
    await click('.card.sug .who');
    await click('.card.sug textarea'); await b.type('这半句话还没发');
    await ev('document.activeElement.blur()');
    submit('重新提出');
    await update();
    assert.match(await ev("document.querySelector('#notice').textContent"),/这半句话还没发/);
    await b.go(b.url);
    assert.match(await ev("document.querySelector('#notice').textContent"),/这半句话还没发/);
    assert.equal((await b.doc()).suggestions.length,1);
  });
  await probe('被删除知识点的记录单独展示且不乱挂',async()=>{
    cli(['r2-attempt','--by','codex',b.file],JSON.stringify({attempt_id:'q1',mode:'closed_book',
      source:'toy',units:[{unit:'M-01',result:'wrong'}],causes:[{cause_id:'err',unit:'M-01'}]}));
    await post('delete',{stamp:(await b.doc()).stamp,unit:'M-01'});
    await update();
    await click('#toc .detached summary');
    assert.match(await ev("document.querySelector('#toc .detached').innerText"),/M-01 丙/);
    assert.equal((await b.doc()).practice.score,1);
    await click('#toc .mask-toggle');
    assert.doesNotMatch(await ev("document.body.innerText"),/这半句话还没发|M-01 丙/);
    await click('#bar button','揭开'); await wait('!__mdnote.S.masked');
  });
  await probe('大范围缺失时可以看两份原文再认可',async()=>{
    b.write('# 确认只剩这里\n');
    await update();
    assert.ok((await b.doc()).danger);
    await click('details.whole > summary');
    assert.match(await ev("document.querySelector('details.whole pre.before').textContent"),/保留原文/);
    assert.match(await ev("document.querySelector('details.whole pre.after').textContent"),/确认只剩这里/);
    await click('details.whole button','就用现在的');
    await wait('!__mdnote.S.doc.danger && !__mdnote.S.doc.pending.length');
    assert.equal(b.read(),'# 确认只剩这里\n');
  });
  assert.deepEqual(b.errs,[]);
  assert.deepEqual(failures,[]);
  console.log('页面复审通过 '+passed+' 项');
} finally { await b.end(); }
