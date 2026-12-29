/* 只延迟答复。先核对服务器确实收到了甲，再继续写乙。 */
import assert from 'node:assert/strict';
import {boot,sleep} from './browser.mjs';
const b = await boot();
const {ev,click,key,go} = b;
const wait = async (js,ms=5500) => {
  const end=Date.now()+ms;
  while (Date.now()<end) { if (await ev(js)) return; await sleep(40); }
  throw Error(js+' '+JSON.stringify(b.errs)+' '+await ev("JSON.stringify(__mdnote.S.drafts).slice(-260)"));
};
const hold = route => ev(`(()=>{
  const original=window.fetch;
  window.released=null;
  window.fetch=async (u,o)=>{
    const r=await original(u,o);
    if(u===${JSON.stringify(route)}) {
      window.fetch=original;
      await new Promise(resolve=>window.released=resolve);
    }
    return r;
  };
})()`);
const append = (selector,s) => ev(`(()=>{
  const t=document.querySelector(${JSON.stringify(selector)});
  if(t.editor){
    const v=t.editor.view,from=v.state.doc.length,insert=${JSON.stringify(s)};
    v.focus();v.dispatch({changes:{from,insert},selection:{anchor:from+insert.length}});
    return;
  }
  t.focus();
  t.value+=${JSON.stringify(s)};
  t.setSelectionRange(t.value.length,t.value.length);
  t.dispatchEvent(new Event('input',{bubbles:true}));
})()`);
const release = async () => {
  await ev('window.released()');
  await sleep(450);
};
try {
  await click('.edb');
  await click('[data-k="L-02"] > .hd .tools button','编辑');
  const target='[data-k="L-02"] > .in > .bd .live-editor';
  await b.readyEditor(target);
  await append(target,'保存的甲');
  await hold('/api/save');
  await key('Enter',4);
  await wait('!!window.released');
  assert.match(b.read(),/保存的甲/);
  await append(target,'续写的乙');
  await b.paste();
  await wait(`__mdnote.S.drafts['p:L-02'].text.includes('images/')`);
  await release();
  await wait(`__mdnote.S.drafts['p:L-02']?.base===__mdnote.S.doc.parts.find(p=>p.key==='L-02').hash`);
  assert.doesNotMatch(b.read(), /续写的乙/);
  await sleep(1200);
  const x = (await b.doc()).drafts['p:L-02'].v;
  assert.match(x.text,/保存的甲续写的乙/);
  assert.match(x.text,/images\//);
  await go(b.url);
  await wait(`document.querySelector('${target}')?.editor.value.includes('续写的乙')`);
  await click('[data-k="L-02"] .ed .row button','保存');
  await wait("!__mdnote.S.drafts['p:L-02']");
  assert.match(b.read(),/续写的乙/);
  // 接到新增成功回执时，没发出的新字属于已新增的那一条。
  await click('[data-k="Test Cheat Sheet/L · Logic"] > .hd .tools button','＋条目');
  await b.type('测试新增');
  await append('[data-form] textarea','第一句');
  await hold('/api/add');
  await key('Enter',4);
  await wait('!!window.released');
  await append('[data-form] textarea','第二句');
  await release();
  await wait(`__mdnote.S.drafts['p:L-04']?.text.endsWith('第一句第二句')`);
  assert.equal(b.read().split('测试新增').length,2);
  assert.doesNotMatch(b.read(),/第二句/);
  await go(b.url);
  await click('[data-k="L-04"] .ed .row button','保存');
  await wait("!__mdnote.S.drafts['p:L-04']");
  assert.match(b.read(),/第一句第二句/);
  assert.equal(b.read().split('测试新增').length,2);
  // 批注和回复采用各自的修订，不能相互清空。
  await click('[data-k="L-01"] > .hd .tools button','批注');
  await append('.card.new textarea','原批注');
  await hold('/api/comment');
  await key('Enter',4);
  await wait('!!window.released');
  await append('.card.new textarea','还在写');
  await release();
  const comment = (await b.doc()).comments[0];
  assert.equal(comment.text,'原批注');
  await wait(`__mdnote.S.drafts['e:${comment.id}']?.text==='原批注还在写'`);
  await go(b.url);
  const edit = `textarea[data-d="e:${comment.id}"]`;
  await wait(`!!document.querySelector('${edit}')`);
  await ev(`document.querySelector('${edit}').focus()`);
  await key('Enter',4);
  await wait(`!__mdnote.S.drafts['e:${comment.id}']`);
  await click('.card.com .who span');
  const reply=`textarea[data-d="r:${comment.id}"]`;
  await append(reply,'回复甲');
  await hold('/api/reply');
  await key('Enter',4);
  await wait('!!window.released');
  await append(reply,'续写乙');
  await release();
  const saved = (await b.doc()).comments[0];
  assert.equal(saved.text,'原批注还在写');
  assert.equal(saved.replies[0].text,'回复甲');
  await go(b.url);
  assert.equal(await ev(`document.querySelector('${reply}').value`),'回复甲续写乙');
  assert.deepEqual(b.errs,[]);
  console.log('正文、图片、手动新增、批注和回复的迟到答复通过');
} finally { await b.end(); }
