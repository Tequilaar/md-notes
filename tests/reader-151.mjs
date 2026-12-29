/* 自编稿。鼠标按下、放开交给无头 Chrome，记录完整点击链。可选参数为截图目录。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot, HERE, sleep} from './browser.mjs';

const sheet = fs.readFileSync(HERE+'/fixtures/round2/complete.md','utf8')
  .replace(/^> - /gm,'- ')
  .replace('一次移动后位置是 $s+d$。',()=>'终点记为 $x$。\n\n$$\nx=s+d\n$$\n')
  .replace('相反方向的位移可以抵消。','向左移动时，$d<0$。等距往返后，位移为零。');
const b = await boot({sheet, shots:process.argv[2]});
const {ev, click, send} = b;
const point = '[data-k="A1-01"]', question = '[data-k="A1-01e1"]';
const toggle = '#collect-toggle', edit = '#bar .edb', name = '#bar .name', more = '#bar [aria-haspopup=menu]';
const query = s => 'document.querySelector('+JSON.stringify(s)+')';
const visible = s => ev('!!'+query(s)+'?.offsetHeight');
const state = s => ev('__mdnote.S.'+s);
const startIME = s => ev(query(s)+".dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}))");
const blur = () => ev("window.dispatchEvent(new Event('blur'))");
const sequence = ['mousedown','mouseup','click'];
let passed = 0, failed = 0;

async function scene(title, run) {
  try {
    await b.size(1380,900);
    await b.go(b.url);
    for (let i=0;i<80 && !await ev('!!window.__mdnote?.S.doc');i++) await sleep(60);
    assert.ok(await state('doc.structure.valid'));
    await ev(`window.events=[]; for (const k of ${JSON.stringify(sequence)})
      addEventListener(k,e=>{if (e.target.closest?.('#collect-toggle')) events.push(k)},true)`);
    await run();
    assert.equal(b.read(),sheet);
    console.log('通过',title);
    passed++;
  } catch (e) {
    console.error('失败',title,e.stack.slice(0,460));
    failed++;
  }
}

async function enabled() {
  const status = await ev(`(()=>{
    const b=document.querySelector('#collect-toggle'), t=document.querySelector('#collect-tools');
    return [b?.innerText,b?.getAttribute('aria-pressed'),!!t?.querySelector('[data-brush=must]')?.offsetHeight,
      !!t?.querySelector('[data-collect-filter=none]')?.offsetHeight,
      t?.getBoundingClientRect().top>=b?.getBoundingClientRect().bottom];
  })()`);
  assert.deepEqual(status,['结束收录','true',true,true,true]);
  assert.deepEqual(await ev('events.slice(-3)'),sequence);
}
async function cycle() {
  const color = () => ev("getComputedStyle(document.querySelector('#collect-toggle')).backgroundColor");
  const old = await color();
  await click(toggle);
  await enabled();
  assert.notEqual(await color(),old);
  await click(toggle);
  assert.ok(!await visible('#collect-tools'));
}
async function mouse(type, x, y, count=1) {
  await send('Input.dispatchMouseEvent',{type, x, y, button:'left', buttons:type==='mousePressed'?1:0, clickCount:count});
}
async function doubleClick(selector) {
  const [x,y] = await ev(`(()=>{const e=${query(selector)}; e.scrollIntoView({block:'center'});
    const r=e.getBoundingClientRect();return [r.left+16,r.top+r.height/2]})()`);
  for (const n of [1,2]) {
    await mouse('mousePressed',x,y,n);
    await mouse('mouseReleased',x,y,n);
  }
  await sleep(120);
}

try {
  await b.dark(false);
  await scene('并排隐藏入口，退出恢复',async()=>{
    await click(point+' .split-open');
    assert.ok(await visible('.split-view'));
    if (await visible(toggle)) {
      await click(toggle);
      console.log('并排时残留按钮',await ev(query(toggle)+'.innerText'),await visible('#collect-tools'));
      assert.fail('并排没有隐藏收录');
    }
    await click('.split-exit');
    await cycle();
  });
  await scene('原位编辑组字中取消，退出编辑仍可收录',async()=>{
    await click(edit);
    await click(question+' .m-edit');
    await startIME('.live-editor .cm-content');
    assert.ok(await state('ime'));
    await click('.live-cancel');
    await click(edit);
    console.log('取消后组字标志',await state('ime'));
    await cycle();
    assert.equal(await state('ime'),false);
  });
  await scene('失焦结束组字，等候的刷新只用一次',async()=>{
    await click('#bar input');
    await startIME('#bar input');
    await ev('__mdnote.refresh()');
    assert.ok(await state('wait!=null'));
    await blur();
    await sleep(80);
    assert.equal(await state('ime || !!__mdnote.S.wait'),false);
    await cycle();
  });
  for (const s of [name,more]) await scene(s+' 再点同一按钮关闭',async()=>{
    await click(s);
    assert.ok(await visible('.menu'));
    await click(s);
    assert.ok(!await visible('.menu'));
  });
  await scene('失焦收回菜单',async()=>{
    await click(name);
    await blur();
    assert.ok(!await visible('.menu'));
  });
  await scene('文件列表迟到不写回旧菜单，也不污染更多',async()=>{
    await ev(`window.fetch=(f=> (url,...args)=>url==='/api/files'?
      new Promise(resolve=>window.releaseFiles=()=>resolve(Response.json({ok:true,files:[{id:'later',state:'ok',name:'迟到文件'}]}))):
      f(url,...args))(fetch)`);
    await click(name);
    await ev("window.oldMenu=document.querySelector('.menu');void 0");
    await click(more);
    await ev('releaseFiles()');
    await sleep(100);
    assert.ok(await visible('.menu'));
    assert.equal(await ev("oldMenu.textContent.includes('迟到文件')||document.querySelector('.menu').textContent.includes('迟到文件')"),false);
  });
  await scene('临时不能收录时说明原因',async()=>{
    for (const key of ['ime','tray','move']) {
      await ev(`__mdnote.S.${key}=true; document.querySelector('#toast').replaceChildren()`);
      await click(toggle);
      assert.ok(!await visible('#collect-tools'));
      assert.match(await ev("document.querySelector('#toast').innerText"),/收录/,key);
      await ev(`__mdnote.S.${key}=null`);
    }
    await cycle();
  });
  await scene('鼠标按住收录期间同文档刷新不丢点击',async()=>{
    const [x,y] = await ev(`(()=>{const r=${query(toggle)}.getBoundingClientRect();
      return [r.left+r.width/2,r.top+r.height/2]})()`);
    await mouse('mousePressed',x,y);
    await ev('window.oldButton='+query(toggle)+'; __mdnote.refresh()');
    await mouse('mouseReleased',x,y);
    await sleep(120);
    console.log('刷新时原按钮仍在、事件序列',await ev('[oldButton.isConnected,events]'));
    await enabled();
  });
  await scene('编辑、菜单、搜索、翻块、缩放与窄窗口',async()=>{
    await click(edit);
    await click(question+' .m-edit');
    await click('.live-cancel');
    await click(edit);
    await click(name);
    await click('#bar input');
    await b.type('位移');
    await cycle();
    await click('.block-nav .next');
    assert.match(await ev(query('.block-count')+'.innerText'),/第 2/);
    await b.size(760);
    await ev("document.body.style.zoom='1.15'");
    await cycle();
    await ev("document.body.style.zoom=''");
    await b.size(1380,900);
    await click('.block-nav .prev');
    await click(toggle);
    await enabled();
    assert.ok(await visible(point+' > .in > .bd .tex.disp .katex'));
    await b.shot('01-collect');
  });
  await scene('整段编辑和实时渲染在卡片内同一框',async()=>{
    await b.dark(true);
    await click(edit);
    await click(point+' > .hd .m-edit');
    assert.ok(!await visible('#maintain') && !await visible('.m-source'));
    assert.ok(await visible(point+' > .in > .live-editor .cm-content'));
    assert.ok(await visible('.live-editor .katex'));
    assert.ok(await visible('.live-editor .katex-display .katex'));
    await b.shot('02-edit');
  });
  await scene('双击正文直达整段，未开编辑、链接及锁定段不响应',async()=>{
    const p = question+' > .in > .bd p';
    await doubleClick(p);
    assert.ok(!await visible('#maintain')&&!await visible('.live-editor'));
    await click(edit);
    await ev(`${query(point+' a[data-href]')}.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}))`);
    assert.ok(!await visible('#maintain')&&!await visible('.live-editor'));
    await doubleClick(p);
    assert.match(await b.buffer(),/Start at 3/);
    assert.ok(!await visible('#pop'));
    await click('.live-cancel');
    await ev("__mdnote.S.doc.parts.find(p=>p.key==='A1-01e1').locked=true");
    await doubleClick(p);
    assert.ok(!await visible('#maintain')&&!await visible('.live-editor'));
  });
  await scene('普通浏览器选择文件有即时反馈，重复点击只发一次',async()=>{
    await ev(`window.picks=0;window.fetch=(f=>(url,...args)=>{
      if(url!=='/api/open')return f(url,...args)
      picks++;return new Promise(r=>window.finishPick=()=>r(Response.json({ok:true,id:null})))
    })(fetch)`);
    for (let i=0;i<2;i++) {
      await click(name);
      await click('.menu button','打开别的');
    }
    assert.equal(await ev('picks'),1);
    assert.match(await ev("document.querySelector('#toast').innerText"),/选择文件/);
    await ev('finishPick()');
    await sleep(60);
    await click(name);
    await click('.menu button','回到首页');
    await click('.home .main');
    assert.equal(await ev('picks'),2);
    assert.ok(await ev(query('.home .main')+'.disabled'));
    await ev('finishPick()');
  });
  assert.deepEqual(b.errs,[]);
  console.log('交互检查',passed,'通过',failed,'失败，页面异常 0');
  if (failed) process.exitCode = 1;
} finally { await b.end(); }
