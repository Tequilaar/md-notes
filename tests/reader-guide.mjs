/* 只在自编临时文件与浏览器内操作，不打开系统选文件窗口。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep,HERE} from './browser.mjs';
const b=await boot({shots:process.argv[2],sheet:fs.readFileSync(HERE+'/fixtures/round2/complete.md','utf8')});
const {click,key,ev,go,shot}=b;
const wait=async exp=>{
  for(let i=0;i<80;i++){if(await ev(exp))return;await sleep(50);}
  throw Error('未看到 '+exp);
};
const show=s=>ev(`!!document.querySelector(${JSON.stringify(s)})?.getClientRects().length`);
const step=i=>click('[data-lesson="'+i+'"]');
const paper=()=>fs.readdirSync(b.course).map(n=>[n,fs.readFileSync(b.course+'/'+n,'hex')]);
const track=()=>ev(`window.writes=[];window.fetch=(send=>async(u,o)=>{
  if(o?.method==='POST'||u.startsWith('/img?')) writes.push(u);
  return send(u,o);
})(window.fetch);true`);
const clean=async()=>assert.deepEqual(await ev('writes'),[]);
try {
  const home=new URL('/',b.url).href;
  await b.send('Network.enable');
  await go(home);
  assert.ok(await show('.home .guide-toggle'),'首页能再次打开新手导览');
  assert.ok(await show('.home li button'));
  assert.ok(!await show('.guide-page'));
  await click('.home .guide-toggle');
  assert.ok(await show('.guide-page'));
  await click('.home .guide-toggle');
  await click('.home li button','移出');
  await go(home);
  await wait('!!document.querySelector(".guide-page")');
  assert.equal(await ev('document.querySelectorAll(".home button.main").length'),1);
  assert.equal(await ev('document.querySelectorAll("[data-lesson]").length'),4);
  console.log('通过 新手首页自动展开，已有记录时保留最近文件');
  const files=paper();
  await track();
  await b.dark(false);await b.size(1280,854);await sleep(250);await shot('01-guide');
  await click('.guide-sentence mark');
  assert.ok(await show('.guide-note textarea'));
  await click('.guide-demo button','取消');
  await b.select('.guide-sentence','向东骑行');
  await click('.guide-demo button','批注');
  await b.type('先看方向 🧭');
  await click('.guide-demo button','保存');
  assert.match(await ev('document.querySelector(".guide-demo").innerText'),/先看方向 🧭/);
  assert.equal(await ev('document.querySelector(".guide-quote").textContent'),'向东骑行');
  await shot('02-note');
  await click('.guide-next');
  await click('.guide-demo button','编辑');
  const editor='.guide-page .live-editor';
  await b.readyEditor(editor);
  await b.editText('**只在这里试写**\n\n$d = 3 - 1$');
  await ev('document.querySelector(".guide-page .live-editor").editor.focus(0)');
  assert.ok(await show(editor+' .katex'));
  await b.paste();await clean();
  await key('Enter',4);
  assert.ok(!await show(editor));
  assert.match(await ev('document.querySelector(".guide-demo").innerText'),/只在这里试写/);
  await shot('03-edit');
  console.log('通过 选区、批注、单窗公式、保存和图片不入盘');
  await step(3);await click('.guide-demo button','退回');
  assert.ok(await show('.guide-again'));
  await click('.guide-again');await click('.guide-demo button','接受');
  assert.match(await ev('document.querySelector(".guide-demo").innerText'),/已接受/);
  await step(4);await click('.guide-demo button','查看解答');
  await click('.guide-demo button','必抄');
  assert.equal(await ev('document.querySelector(".guide-demo [aria-pressed=true]").textContent'),'必抄');
  await b.dark(true);await sleep(180);await shot('04-review');
  await step(1);
  assert.match(await ev('document.querySelector(".guide-demo").innerText'),/先看方向/);
  await b.size(390,844);await sleep(140);
  for (const n of [1,2,3,4]) {
    await step(n);
    assert.ok(await ev('document.documentElement.scrollWidth<=innerWidth'),n);
  }
  await clean();assert.deepEqual(paper(),files);
  assert.deepEqual((await b.api('/api/files')).files,[]);
  console.log('通过 建议接受与拒绝、复习收录、深色、窄屏、四步零写入');
  await b.dark(false);await b.size(1280,854);
  await ev('window.picks=0;window.webkit={messageHandlers:{mdnotePick:{postMessage:()=>picks++}}};true');
  await click('.guide-next');
  assert.equal(await ev('picks'),1);
  const reopened=b.cli(['open','--no-browser',b.file]).trim();
  await go(reopened);await wait('!!window.__mdnote?.S.doc');
  const before=await ev('[__mdnote.S.id,__mdnote.S.doc.rev,document.title,location.href]');
  await track();
  for(let k=0;k<2;k++){
    await click('#bar button','更多');await click('.menu button','新手导览');
    assert.ok(await show('#guide-window .guide-page'));
    await step(3);await click('.guide-demo button','接受');await b.paste();await clean();
    await step(2);await click('.guide-demo button','编辑');await b.readyEditor(editor);
    await b.editText('![](images/test.png)\n\n导览');
    await ev('document.querySelector(".guide-page .live-editor").editor.focus(23)');
    await b.paste();
    await key('Escape');await key('Escape');
    assert.ok(!await show('#guide-window'));
    assert.deepEqual(await ev('[__mdnote.S.id,__mdnote.S.doc.rev,document.title,location.href]'),before);
  }
  await clean();assert.deepEqual(paper(),files);
  assert.deepEqual(b.errs,[]);
  assert.deepEqual(b.reqs.filter(u=>/^https?:/.test(u)&&new URL(u).origin!==new URL(b.url).origin),[]);
  console.log('通过 文件入口只调用一次，文中重复打开关闭保留原页，零外联');
} finally {await b.end();}
