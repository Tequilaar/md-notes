/* 复核副屏常驻、失焦输入、遮挡与审批。只在自编临时文件中操作。 */
import assert from 'node:assert/strict';
import {boot,sleep} from './browser.mjs';
import fs from 'node:fs';

const sheet=[
  '---','format: cheatsheet-v1','---','','# 样本','',
  '## T · 第一组','### T1 · 前一类','#### 知识点',
  '##### T1-01 第一条','标签：待定','','[下一类](#U1-01)','',
  '##### T1-02 第二条','标签：必抄','','另一项','',
  '#### 题目','##### T1-e1 例一','','Find the solution.','![](images/q.png)','',
  '```python','answer = 2','```','','###### 我的做法','','不能偷看甲','','###### 解答','','不能偷看乙','',
  '##### T1-e2 例二','','可见题干。','','###### 解答','','标准内容丙。','',
  '##### T1-e3 例三','','另一问。**答案：**不能偷看丁。','','###### 解答','','不能偷看戊','',
  '## U · 第二组','### U1 · 后一类','#### 知识点','##### U1-01 第三条','标签：待定','','其他项','',
  '#### 题目','##### U1-e1 例四','','越界词','','###### 解答','','另一类解答',''
].join('\n');
const b=await boot({sheet});
const {ev,send,click,cli,key}=b;
const id=new URL(b.url).searchParams.get('f');
const post=async(name,args={})=>{const r=await b.api('/api/'+name,{f:id,...args}); assert.ok(r.ok,r.error);return r;};
const wait=async(test,ms=3600)=>{
  const end=Date.now()+ms;
  while(Date.now()<end){if(await ev(test))return;await sleep(50);}
  throw Error('等待超时 '+test+' '+JSON.stringify(b.errs));
};
const check=async(test,msg)=>assert.ok(await ev(test),msg);
const update=()=>ev('__mdnote.refresh()');
const tests=[];
async function probe(name, job){
  try {await job(); console.log('通过',name);}
  catch(e){tests.push(name);console.log('不对',name,e.message.slice(0,300));}
}
const secondary=async job=>{
  const {result:{targetId}}=await send('Target.createTarget',{url:'about:blank',newWindow:true});
  // 无头模式在发生输入后不会稳定转移窗口焦点。只模拟失焦信号，编辑框、选区和网络保持真实。
  await ev("Object.defineProperty(document,'hasFocus',{value:()=>false,configurable:true});window.dispatchEvent(new Event('blur'))");
  try {await wait("!document.hasFocus() && document.visibilityState==='visible'");await job();}
  finally {
    await send('Target.closeTarget',{targetId});
    await ev("delete document.hasFocus;window.dispatchEvent(new Event('focus'))");
  }
};
try {
  fs.mkdirSync(b.course+'/images',{recursive:true});
  fs.writeFileSync(b.course+'/images/q.png',Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=','base64'));
  await post('practice/start');
  const cid=(await post('comment',{unit:'T1-01',text:'个人提醒标记'})).id;
  function score(n){
    cli(['r2-attempt','--by','codex',b.file],JSON.stringify({attempt_id:'try'+n,mode:'closed_book',source:'q'+n,
      units:[{unit:'T1-01',result:n===1?'wrong':'correct'}],
      causes:n===1?[{cause_id:'err',unit:'T1-01',comment_id:cid,parts:['a']}]:[]}));
  }
  await update();
  await wait("!!document.querySelector('.score')");
  await probe('双窗口的真实失焦输入仍能看到记分',async()=>{
    // 无头浏览器还没有收到指针事件时，可以切换焦点模拟并直接检查原生 hasFocus。
    const {result:{targetId}}=await send('Target.createTarget',{url:'about:blank',newWindow:true});
    try {
      await send('Emulation.setFocusEmulationEnabled',{enabled:true});
      await ev("const searchBox=document.querySelector('#bar input');searchBox.focus();searchBox.value='保留查询'");
      await send('Emulation.setFocusEmulationEnabled',{enabled:false});
      await wait("!document.hasFocus() && document.visibilityState==='visible' && document.activeElement===searchBox");
      score(1);
      await wait("document.querySelector('.score').textContent==='100%'");
      await check("!document.hasFocus() && document.activeElement===searchBox && searchBox.value==='保留查询'",'焦点或搜索改变');
      await ev("searchBox.value='';searchBox.blur()");
    } finally {await send('Target.closeTarget',{targetId});}
  });
  await click('#toc .switch-page','回全文');
  await probe('例题不占二轮目录',async()=>check("!document.querySelector('#toc [data-go=\"T1-e1\"]')",'目录出现题目'));
  await click('.seg button','必抄');
  await probe('筛选后各行保留标题和分数',async()=>check("[...document.querySelectorAll('.score')].every(e=>e.previousElementSibling.offsetWidth>0 && e.previousElementSibling.offsetHeight>0)",'标题丢失'));
  await click('.seg button','全部');
  await probe('跨题型链接',async()=>{
    await click('#toc .switch-page');
    await click('#doc a[data-href="#U1-01"]');
    await check("document.querySelector('[data-k=\"U1-01\"]').offsetHeight>0 && document.querySelectorAll('#toc [data-block]')[1]?.getAttribute('aria-current')==='page'",'跳转后仍在原题型');
  });
  if(await ev("!!__mdnote.S.study.page"))await click('#toc .switch-page');
  await probe('模块标题就近进入题型',async()=>{
    await ev("__mdnote.S.at=__mdnote.S.doc.parts.find(p=>p.title.includes('第二组')).key");
    await click('#toc .switch-page');
    await check("document.querySelectorAll('#toc [data-block]')[1]?.getAttribute('aria-current')==='page'",'跳回第一组');
  });
  if(await ev("!!__mdnote.S.study.page"))await click('#toc .switch-page');
  await ev("scrollTo(0,0);__mdnote.S.hold=null;__mdnote.S.at='T1-01'");
  await click('#toc .switch-page');
  await click('#toc .mask-toggle');
  await probe('英文、代码、题图和已有做法',async()=>{
    await check("document.querySelector('.stem img')?.naturalWidth===1 && document.querySelector('.stem code')?.textContent.includes('answer') && document.querySelector('.stem').textContent.includes('Find the solution')",'题干被误遮');
  });
  assert.doesNotMatch(await ev('document.body.innerText'),/不能偷看|个人提醒|标准内容丙/);
  await probe('遮挡目录编号一致',async()=>check("[...document.querySelectorAll('.score')].every(e=>e.title.startsWith(e.previousElementSibling.textContent+'，'))",'读屏编号不符'));
  await click('#bar input');await b.type('越界词');
  await probe('题型范围搜索和上下题',async()=>check("!document.querySelector('#safe-hits button') && __mdnote.S.study.page",'看见其他题型'));
  await ev("document.querySelector('#bar input').blur()");
  await update();
  await probe('同步保留遮挡搜索词',async()=>check("document.querySelector('#bar input').value==='越界词'",'搜索被清空'));
  await click('.blind-nav button','下一题');
  await click('#answer');await b.type('本次思路供核对');
  await probe('失焦的作答框仍同步且选区还在',async()=>{
    await ev("window.originalAnswer=document.querySelector('#answer');originalAnswer.setSelectionRange(1,3)");
    await secondary(async()=>{
      score(2);await wait("document.querySelector('.score').textContent==='50%'");
      await check("originalAnswer===document.querySelector('#answer') && originalAnswer.selectionStart===1 && originalAnswer.selectionEnd===3 && !document.hasFocus()","作答框或选区被换掉");
    });
  });
  await click('#bar button','揭开');
  await wait('!__mdnote.S.masked');
  await probe('揭开后同时看思路与答案',async()=>check("document.body.innerText.includes('本次思路供核对') && document.body.innerText.includes('标准内容丙')",'思路或解答不可见'));
  await click('#toc .mask-toggle');
  await click('.blind-nav button','下一题');
  assert.doesNotMatch(await ev('document.body.innerText'),/不能偷看|本次思路供核对|标准内容丙/);
  await probe('切题不越过题型末尾',async()=>check("[...document.querySelectorAll('.blind-nav button')].find(x=>x.textContent==='下一题').disabled",'下一题越界'));
  await click('#bar button','揭开');await wait('!__mdnote.S.masked');
  await click('#toc .switch-page');await ev('scrollTo(0,0)');
  await probe('关联批注与统计详情',async()=>{
    await ev("document.querySelector('.score').click()");
    await check("document.querySelector('.score-detail').textContent.includes('最右') && document.querySelector('.score-detail').textContent.includes('查表')",'缺方向或条件');
    await ev("document.querySelector('.score-detail details').open=true");
    await check("document.querySelector('.score-detail button')?.textContent.includes('个人提醒标记')",'未关联到批注');
    await ev("document.querySelector('.score-detail button').click()");
    await check("!!document.querySelector('.card.on.com') && !__mdnote.S.armed",'定位误选');
  });
  await ev("scrollTo(0,0);getSelection().removeAllRanges()");
  await click('.card.com .who span');
  await click('.card.com textarea');await b.type('写了一半');
  await click('.card.com .who span');
  await probe('有回复草稿时不武装删除',async()=>{
    await check("!__mdnote.S.armed",'误选退格目标');
    await key('Backspace');assert.equal((await b.doc()).comments[0].id,cid);
  });
  await probe('失焦回复框同步',async()=>{
    await click('.card.com textarea');
    await secondary(async()=>{
      score(3);await wait("document.querySelector('.score').textContent==='33.3%'");
      await check("document.querySelector('.card.com textarea').value==='写了一半' && !document.hasFocus()",'回复丢失或抢焦点');
    });
  });
  await ev("document.activeElement?.blur();getSelection().removeAllRanges();scrollTo(0,0)");
  await click('#bar input');await b.type('查询保留');
  await probe('失焦搜索栏接收新增',async()=>{
    await secondary(async()=>{
      cli(['example','--by','codex',b.file,'T1','--title','另一例'],'新增题干\n--- 解答 ---\n新答案');
      await wait("!!document.querySelector('#bar .todo')");
      await check("document.querySelector('#bar input').value==='查询保留' && !document.hasFocus()",'搜索词丢失或抢焦点');
    });
  });
  await ev("document.activeElement?.blur();getSelection().removeAllRanges()");await update();
  await probe('顶栏待审跳转与键盘防误拒',async()=>{
    await click('#bar .todo');
    await check("document.querySelector('[data-proposal]').open && !__mdnote.S.armed",'没有跳转');
    await ev("document.querySelector('.proposal button.refuse').focus()");
    await key(' ',0,'Space');
    assert.equal((await b.doc()).proposals.length,1);
  });
  await probe('展开不武装',async()=>{
    await ev("document.querySelector('[data-proposal]').open=false;scrollTo(0,0)");
    await click('[data-proposal] > summary');
    await check("!__mdnote.S.armed",'展开即选中');
  });
  await probe('新增失效后可拒绝',async()=>{
    b.write(sheet.replace('### T1 ·','### V1 ·')+'\n### U2 · 外部新增\n');
    await update();await ev('scrollTo(0,0)');
    await click('[data-proposal] > summary');
    await check("document.querySelector('[data-proposal] .approve')?.disabled && !!document.querySelector('[data-proposal] .refuse')",'失效后无法退回');
    await click('[data-proposal] button.refuse');
    await wait("!document.querySelector('[data-proposal]')");
    await check("!!document.querySelector('#bar .todo')",'漏外部新增提醒');
  });
  await probe('外部新增可以从顶栏定位',async()=>{
    const count = await ev("Number(document.querySelector('#bar .todo').textContent.match(/[0-9]+/)[0])");
    for (let i=0; i<count && !await ev("document.querySelector('.external')?.open"); i++) await click('#bar .todo');
    await check("document.querySelector('.external')?.open && !__mdnote.S.armed",'没有定位到外部新增');
  });
  assert.deepEqual(b.errs,[]);
  assert.deepEqual(tests,[]);
} finally { await b.end(); }
