/* 自编题目。只用隔离服务和无头浏览器的输入、渲染事件。 */
import assert from 'node:assert/strict';
import {boot,sleep} from './browser.mjs';

const sheet = [
  '---','format: cheatsheet-v1','---','','# 复习册','',
  '## T · 练习','### T1 · 不应剧透','#### 知识点',
  '##### T1-01 非常长的知识点名字 $p_1+q_2+r_3+s_4$', '标签：待定','','隐蔽词甲。','',
  '##### T1-02 第二条','标签：必抄','','一行文字。','',
  '##### T1-03 第三条','标签：可删','','不要提前看。','',
  '#### 题目','##### T1-e1 题名里也有答案','','第一问的题干。','','###### 解答','','暗号甲。','',
  '##### T1-e2 另一题','','第二问的题干。','','###### 解答','','暗号乙。','',
  '### T2 · 其他','#### 知识点','##### T2-01 零错','标签：待定','','另一节。','',
  '#### 题目','##### T2-e1 混排','','这是边界不清的题。答案是暗号丙。',''
].join('\n');

const b = await boot({sheet, shots:process.argv[2]});
const {ev,click,key,cli,go} = b;
const id = new URL(b.url).searchParams.get('f');
const wait = async (js,ms=6500) => {
  const end = Date.now()+ms;
  while (Date.now()<end) { if (await ev(js)) return; await sleep(45); }
  throw Error('等待超时 '+js+' '+JSON.stringify(b.errs)+' '+await ev('document.body.innerText.slice(0,320)'));
};
const run = async (name, body) => {
  const r = await b.api('/api/'+name,{f:id,...body});
  assert.equal(r.ok,true,JSON.stringify(r).slice(0,300));
  return r;
};
const attempt = (n,mode='closed_book') => cli(['r2-attempt','--by','codex',b.file], JSON.stringify({
  attempt_id:'a'+n, mode, source:'source'+n, units:[
    {unit:'T1-01',result:n<=2?'wrong':'correct'},
    {unit:'T1-02',result:'assisted'}, {unit:'T2-01',result:'correct'}],
  causes:n<=2?[{cause_id:'err',unit:'T1-01',parts:['a','b'],reason:'错因关键词'}]:[]
}));
const noAnswers = async () => {
  const data = await ev(`[document.title,document.body.innerText,...[...document.body.querySelectorAll('*')].flatMap(e=>['title','alt','aria-label','data-k','data-go','value'].map(k=>e.getAttribute(k)||''))].join(' ')`);
  assert.doesNotMatch(data,/暗号|错因关键词|隐蔽词甲|题名里|不应剧透|旧批注|建议里的字|混排|边界不清/);
  assert.equal(await ev("document.querySelectorAll('.card,#rv button,#doc img,ins[data-g],.compare,.menu').length"),0);
};
try {
  assert.equal(await ev('!!__mdnote.S.doc.practice'),false);
  await click('#bar button','更多');
  await click('.menu button','启用二轮');
  await wait("!!document.querySelector('.score')");
  assert.equal(await ev("document.querySelectorAll('.score').length"),3);
  await click('#toc .switch-page','回全文');
  for (let i=1;i<=3;i++) attempt(i);
  attempt(4,'open_sheet');
  await wait("document.querySelector('.score').textContent==='66.7%'");
  assert.equal(await ev("__mdnote.S.doc.practice.score"),2);
  assert.equal(await ev("document.querySelectorAll('.card').length"),0);
  for (const width of [1240,1181,1180,640,390]) {
    await b.size(width,850); await sleep(110);
    if (await ev("document.querySelector('#toc').hidden")) await click('.tocb');
    const boxes = await ev(`[...document.querySelectorAll('.score')].map(e=>{
      const r=e.getBoundingClientRect(), l=e.previousElementSibling.getBoundingClientRect();
      return [r.width,r.height,r.left-l.right,e.offsetWidth>=e.scrollWidth,r.right<innerWidth]})`);
    assert.equal(boxes.length,4);
    for(const [w,h,gap,fit,inside] of boxes) assert.ok(w===60 && h>=24 && gap===4 && fit && inside,JSON.stringify(boxes));
    assert.ok(await ev("document.documentElement.scrollWidth <= innerWidth+1"),'窄窗口溢出 '+width);
    if(width===1181) assert.equal(await ev('document.querySelector("#toc").offsetWidth'),236);
  }
  await b.size(1280,920); await sleep(200);
  const y = await ev('scrollY');
  await ev("document.querySelector('.score').focus()");
  assert.ok(await ev("document.activeElement.matches('.score')"));
  for (const type of ['keyDown','keyUp']) {
    await b.send('Input.dispatchKeyEvent',{type,key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:type==='keyDown'?'\r':''});
  }
  assert.equal(await ev('scrollY'),y);
  assert.equal(await ev("document.querySelector('.score').getAttribute('aria-expanded')"),'true');
  await ev("document.querySelectorAll('.score')[1].click()");
  assert.equal(await ev("document.querySelectorAll('.score-detail:not([hidden])').length"),2);
  assert.ok(await ev("document.querySelector('.score-detail').innerText.includes('核对 3 次')"));
  await click('#toc button','查表');
  assert.equal(await ev("document.querySelector('.score').textContent"),'0%');
  assert.equal(await ev("document.querySelector('.score').classList.contains('neutral')"),false);
  await click('#toc button','统计总览');
  assert.ok(await ev("document.querySelector('#toc').classList.contains('stripes')"));
  await click('#toc button','细条'); await click('#toc button','练习'); await click('#toc button','统计总览');
  assert.ok(await ev("document.querySelector('#toc').classList.contains('stripes')"));
  await click('.study-switch button','闭卷');
  await b.dark(false); await b.shot('practice-light');
  await b.dark(true); await b.shot('practice-dark');
  await click('.seg button','必抄');
  assert.equal(await ev("document.querySelectorAll('.score').length"),4);
  await click('.seg button','全部');
  await click('#toc button','按题型');
  await wait("document.querySelectorAll('#toc [data-block]').length===2 && document.querySelector('#toc [data-block]').getAttribute('aria-current')==='page'");
  assert.equal(await ev("document.querySelectorAll('.score').length"),3);
  assert.equal(await ev("document.querySelector('[data-k=\"T2-01\"]').getBoundingClientRect().height"),0);
  await click('#toc button','回全文');
  const root = (await run('comment',{unit:'T1-01',text:'旧批注'})).id;
  await run('reply',{to:root,text:'回复也要保留'});
  cli(['suggest','--by','codex',b.file,'T1-01','--why','建议里的字'],'<<<<<<< 原文\n隐蔽词甲。\n=======\n换句话。\n>>>>>>> 改成\n');
  await ev('__mdnote.refresh()');
  await wait("!!document.querySelector('.card.sug')");
  const suggestion = (await b.doc()).suggestions[0];
  const missing = await b.api('/api/decide',{f:id,to:suggestion.id,ok:true,confirm:true});
  assert.equal(missing.ok,false);
  await click('#toc .mask-toggle'); await noAnswers();
  assert.equal(await ev("document.querySelector('.stem').textContent.trim()"),'第一问的题干。');
  const result = async q => ev(`(()=>{const e=document.querySelector('#bar input');e.value=${JSON.stringify(q)};
    e.dispatchEvent(new Event('input'));return document.querySelector('#safe-hits').innerText})()`);
  assert.equal(await result('暗号'),await result('从未出现的词'));
  await result(''); await noAnswers(); await b.shot('practice-blind');
  await click('#answer'); await b.type('只留本次作答');
  await click('.blind-nav button','下一题');
  assert.equal(await ev("document.querySelector('#answer').value"),'');
  await click('.blind-nav button','下一题');
  assert.match(await ev("document.querySelector('.stem').textContent"),/整题遮住/);
  await noAnswers();
  await click('#safe-hits button','第 1 题');
  await go(b.url); await noAnswers();
  assert.equal(await ev("document.querySelector('#answer').value"),'只留本次作答');
  // 旧的揭开请求正在返回时换题。它不能把下一题的答案摊开。
  await ev(`(()=>{
    const f=window.fetch;
    window.fetch=async (u,o)=>{
      const r=await f(u,o);
      if(String(u).startsWith('/api/doc?')) {
        window.fetch=f;
        await new Promise(resolve=>window.releaseOld=resolve);
      }
      return r;
    };
    document.querySelector('#bar button.main').click();
  })()`);
  await wait("!!window.releaseOld");
  await click('.blind-nav button','下一题');
  await ev("window.releaseOld()");
  await sleep(350);
  assert.match(await ev("document.querySelector('.stem').textContent"),/第二问/);
  await noAnswers();
  await click('#answer');
  await ev("document.querySelector('#answer').dispatchEvent(new Event('compositionstart',{bubbles:true}))");
  await b.type('组字期间');
  await click('.blind-nav button','上一题');
  assert.equal(await ev("document.querySelector('#answer').value"),'组字期间');
  await ev("document.querySelector('#answer').dispatchEvent(new Event('compositionend',{bubbles:true}))");
  await wait("document.querySelector('#answer').value==='只留本次作答'");
  await noAnswers();
  for (const poll of [false,true]) {
    await ev(`__mdnote.S.pollOnly=${poll};window.dispatchEvent(new Event('focus'))`);
    const rev = await ev("__mdnote.S.doc.rev");
    await click('#answer');
    await ev("window.keepAnswer = document.querySelector('#answer'); keepAnswer.setSelectionRange(1,3)");
    attempt(poll ? 6 : 5);
    await wait("__mdnote.S.held");
    assert.ok(await ev("document.activeElement===keepAnswer && keepAnswer.selectionStart===1 && keepAnswer.selectionEnd===3"));
    await ev("keepAnswer.setSelectionRange(1,1);keepAnswer.blur();getSelection().removeAllRanges()");
    await wait(`__mdnote.S.doc.rev!==${JSON.stringify(rev)}`);
    await key('Enter'); await key('Backspace'); await noAnswers();
    assert.equal((await b.doc()).suggestions.length,1);
    assert.equal(await ev("document.querySelector('#answer').value"),'只留本次作答');
  }
  await click('#bar button','揭开');
  await wait("!__mdnote.S.masked && !!document.querySelector('.card.sug')");
  await key('Enter');
  assert.equal((await b.doc()).suggestions.length,1);
  await click('.card.sug .who');
  await key('Enter');
  await wait("__mdnote.S.doc.suggestions.length===0");
  assert.equal(b.read(),sheet.replace('隐蔽词甲。','换句话。'));
  await click('.card.com .who span');
  await ev("document.dispatchEvent(new Event('compositionend',{bubbles:true}))");
  await key('Backspace');
  assert.equal((await b.doc()).comments[0].deleted_root,undefined);
  await sleep(150);
  await click('.card.com .who span');
  await key('Backspace');
  await wait("!!__mdnote.S.doc.comments[0].deleted_root");
  assert.match(await ev("document.querySelector('.card.com').innerText"),/回复也要保留/);
  await click('.card.com button','找回来');
  await wait("!__mdnote.S.doc.comments[0].deleted_root");
  b.write(b.read()+'\n### T3 · 外部\n\n#### 新段\n\n文字。\n');
  await wait("!!document.querySelector('.external')");
  await click('.external summary'); await click('.external button','认可本批');
  await wait("__mdnote.S.doc.external.length===0");
  await click('#toc .study-switch button','统计总览');
  await click('#toc .freeze summary');
  await click('#toc .freeze button','确认封存');
  await wait("__mdnote.S.doc.practice.closed");
  const frozen = JSON.parse(cli(['r2-stats','--json',b.file]));
  await go(b.url);
  assert.deepEqual(await ev('__mdnote.S.doc.practice'),frozen);
  assert.equal(frozen.score,2);
  const old = await b.doc();
  assert.ok((await run('delete',{unit:'T1-01',stamp:old.stamp})).ok);
  await ev('__mdnote.refresh()');
  assert.match(await ev("document.querySelector('#toc .freeze')?.textContent || ''"),/仅在封存中.*2 分/);
  assert.match(await ev("document.querySelector('#toc .freeze details')?.textContent || ''"),/近五次/);
  assert.equal(await ev("__mdnote.S.doc.practice.score"),frozen.score);
  assert.equal(b.errs.filter(x=>!/409/.test(x)).length,0,b.errs.join('\n'));
  console.log('二轮、目录、题型、条件、闭卷防剧透、审批快捷键、占位恢复、外部新增及两条同步路径通过');
} finally { await b.end(); }
