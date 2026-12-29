/* 只在自编临时稿上测。node tests/reader-m11.mjs [截图目录] */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep,HERE} from './browser.mjs';
const fixture=name=>fs.readFileSync(HERE+'/fixtures/round2/'+name+'.md','utf8');
const book=fixture('complete').replace('起点为','🧭 起点为').replace('## B · 圆环',`### A2 · 求距离

#### A2-01 距离

> - 两点之间的距离为 $|b-a|$。

## B · 圆环`);
const b=await boot({sheet:book,shots:process.argv[2]});
const {ev,click,shot}=b, S='__mdnote.S', D=S+'.doc', C=D+'.collect', q=JSON.stringify;
const P='A1-01', Q=P+'e1', A=Q+'/解答';
const el=s=>'document.querySelector('+q(s)+')', see=s=>ev(`!!${el(s)}?.getClientRects().length && getComputedStyle(${el(s)}).visibility!=='hidden'`);
const body=s=>ev(el(s)+'.innerText'), pt=k=>'.pt[data-k="'+k+'"]', bd=k=>pt(k)+' > .in > .bd';
const badge=k=>pt(k)+' > .hd .collect-badge', brush=k=>click('[data-brush="'+k+'"]');
const filter=k=>click('[data-collect-filter="'+k+'"]'), enter=()=>click('#collect-toggle');
const card=k=>ev(C+'.cards['+q(k)+']'), next=()=>click('.block-nav .next'), refresh=()=>ev('__mdnote.refresh()');
const wait=async exp=>{
  for(let i=0;i<48;i++){if(await ev(exp))return;await sleep(60);}
  throw Error('等待 '+exp);
};
let file,n=0,failed=0;
function log(){
  const p=file.replace(/\.md$/,'.批注.jsonl');
  return fs.existsSync(p)?fs.readFileSync(p,'utf8'):'';
}
const events=()=>log().trim().split('\n').filter(Boolean).map(x=>JSON.parse(x)).filter(x=>x.t==='collect');
async function scene(name,fn,source=book){
  n++;
  try {
    await b.send('Emulation.setDeviceMetricsOverride',{width:1480,height:940,deviceScaleFactor:1,mobile:false});
    await b.dark(false);
    file=b.course+'/灯带手册-'+n+'.md';
    fs.writeFileSync(file,source);
    await b.go(b.cli(['open','--no-browser',file]).trim());
    await wait('!!window.__mdnote?.S.doc');
    if(source===book) assert.ok(await ev(D+'.structure.valid'),JSON.stringify(await ev(D+'.structure.diagnostics')));
    const expected=await fn();
    assert.equal(fs.readFileSync(file,'utf8'),expected??source,'原文逐字节不变');
    console.log('通过',name);
  }catch(e){
    failed++; console.error('失败',name,e.stack.slice(0,600));
    if(process.env.M11_DEBUG)await shot('failed-'+n);
  }
}
async function practice(){
  await click('#bar button','更多');await click('.menu button','启用二轮');
  await wait('!!'+D+'.practice');
  b.cli(['r2-attempt','--by','codex',file],JSON.stringify({
    attempt_id:'demo',mode:'closed_book',source:'demo@1',units:[{unit:P,result:'wrong'}],
    causes:[{cause_id:'err',unit:P,parts:['a'],reason:'漏看方向'}]}));
  await refresh();
  assert.equal(await ev(D+'.practice.score'),1);
}
async function picture(){
  // 浏览器里自绘作答图，直接走图片与批注接口，不用剪贴板。
  const path=await ev(`(async()=>{
    const canvas=document.createElement('canvas'), g=canvas.getContext('2d');
    canvas.width=460;canvas.height=170;
    g.fillStyle='#f3f6fb';g.fillRect(0,0,460,170);
    g.strokeStyle='#294a82';g.lineWidth=3;
    g.beginPath();g.moveTo(40,74);g.lineTo(420,74);
    for(let i=0;i<5;i++){g.moveTo(70+78*i,64);g.lineTo(70+78*i,84);}
    g.stroke();g.strokeStyle='#bd5631';g.beginPath();g.moveTo(304,35);g.lineTo(148,35);
    g.lineTo(165,24);g.moveTo(148,35);g.lineTo(165,46);g.stroke();
    g.font='24px sans-serif';g.fillStyle='#294a82';
    for(let i=0;i<5;i++)g.fillText(i,62+78*i,112);
    g.fillText('s = 3      d = −2      s + d = 1',64,148);
    const r=await fetch('/api/image?f='+${S}.id,{method:'POST',headers:{'X-Mdnote-Token':document.querySelector('meta[name=mdnote-token]').content,'Content-Type':'application/octet-stream'},body:await new Promise(r=>canvas.toBlob(r))});
    return (await r.json()).path;
  })()`);
  assert.ok(path);
  const r=await b.api('/api/comment',{f:await ev(S+'.id'),unit:P,text:'向左两格，别漏掉负号。\n\n![位移图]('+path+')'});
  assert.ok(r.ok,r.error);await refresh();
  await wait('document.querySelector("#side .card img")?.naturalWidth>0');
  return r.id;
}
async function formula(){
  await ev(`(()=>{const t=[...document.querySelectorAll(${q(bd(P)+' .tex')})].find(x=>x.dataset.t.includes('s+d'));
    const r=document.createRange(), s=getSelection();r.selectNodeContents(t);s.removeAllRanges();s.addRange(r);
    const rect=t.getBoundingClientRect();
    t.dispatchEvent(new MouseEvent('mouseup',{bubbles:true,clientX:rect.left+2,clientY:rect.top+2}));})()`);
  await wait('!!document.querySelector("#collect-pick")');
  await click('#collect-pick');
  assert.equal(await ev(C+'.spans[0]?.quote'),'$s+d$');
}
async function photo(name){
  await ev('scrollTo(0,0)');await b.move(20,25);await sleep(340);await shot(name);
}
try {
  await scene('连续整卡、取消、重开与单次写入',async()=>{
    await enter();
    // 并发运行时保存可能慢于鼠标间隔，等本次写入结束再读状态或取下一张卡的坐标。
    const paint=async selector=>{
      await click(selector);
      await wait('!'+S+'.study.collect.pending');
    };
    for(const [ch,value] of [['must','must'],['maybe','maybe'],['skip','skip'],['clear','none']]){
      await brush(ch);await paint(badge(P));
      assert.equal((await card(P)).effective,value);
      assert.ok(await see('#collect-tools'));
    }
    await brush('maybe');await paint(bd(P)+' li');
    assert.equal((await card(P)).choice,'maybe');
    await paint(badge('A1-02'));
    assert.equal((await card('A1-02')).effective,'maybe');
    assert.deepEqual(events().map(e=>e.choice),['must','maybe','skip',null,'maybe','maybe']);
    await b.go(b.cli(['open','--no-browser',file]).trim());
    assert.equal((await card(P)).choice,'maybe');
  });
  await scene('父卡不抄，仅公式和图片批注必抄',async()=>{
    const id=await picture();
    await enter();await brush('skip');await click(badge(P));
    await brush('must');await formula();await click('#side .card img');
    assert.equal(await ev(C+'.comments['+q(id)+'].choice'),'must');
    assert.equal((await card(P)).effective,'skip');
    assert.equal(await ev(C+'.totals.must'),2);
    await photo('01-cards');
    await filter('must');
    assert.ok(await see(pt(P)+'.collect-dim'));
    assert.ok(await see(bd(P)+' .tex.collect-hit'));
    assert.ok(await see('#side .card.collect-hit img'));
    assert.ok(!await see(pt(Q)));assert.ok(!await see(pt('A1-02')));
    await photo('02-formula-picture');
    await filter('all');await brush('clear');await click('.collect-span');
    assert.equal(await ev(C+'.spans.length'),0);
    await click('#side .card .collect-badge');
    assert.equal(await ev(C+'.comments['+q(id)+'].effective'),'skip');
  });
  await scene('父必抄和解答不抄，继承与取消',async()=>{
    await enter();await click(badge(Q));await brush('skip');await click(badge(A));
    assert.equal((await card(A)).effective,'skip');
    await filter('must');assert.ok(await see(pt(Q)));assert.ok(!await see(pt(A)));
    await filter('skip');assert.ok(await see(bd(A)));assert.ok(await see(pt(Q)+'.collect-dim'));
    await photo('03-override');
    await filter('all');await brush('clear');await click(badge(A));
    assert.deepEqual([(await card(A)).choice,(await card(A)).effective],[null,'must']);
    await filter('none');
    // 题干和解答都是必抄，但其中还有一个独立的未判方法。保留宿主直到它也判完。
    assert.ok(await see(pt(Q)+'.collect-dim'));
    assert.ok(!await see(pt(A)));
    await brush('maybe');await click(pt(Q)+' .method-embed .collect-badge');
    assert.ok(!await see(pt(Q)));
  });
  await scene('空结果与一键复位',async()=>{
    await enter();await filter('maybe');
    assert.match(await body('.collect-empty'),/没有/);
    assert.ok(!await see(pt(P)));await photo('04-empty');
    await click('.collect-empty button','查看全部');assert.ok(await see(pt(P)));
  });
  await scene('跳过空块，原块号、总数、全轮统计与全部顺序',async()=>{
    await practice();
    b.cli(['r2-attempt','--by','codex',file],JSON.stringify({
      attempt_id:'extra',mode:'closed_book',source:'demo@2',units:[{unit:'B1-01',result:'wrong'}],
      causes:[{cause_id:'r',unit:'B1-01',parts:['a'],reason:'忘记取余'}]}));
    await refresh();
    await click('.study-switch button','统计总览');
    const before=await ev(D+'.practice');
    assert.equal(before.score,2);
    await enter();await click(badge(P));await next();
    assert.equal(await body('.block-count'),'第 2 / 3 块');
    await next();await click(badge('B1-01'));
    const summary=await body('.study-summary');
    assert.match(summary,/错分 1/);
    await filter('must');
    await click('.block-nav .prev');assert.equal(await body('.block-count'),'第 1 / 3 块');
    await next();assert.equal(await body('.block-count'),'第 3 / 3 块');
    assert.ok(await ev(el('.block-nav .next')+'.disabled'));
    assert.deepEqual(await ev(D+'.practice'),before);
    assert.equal(await body('.study-summary'),summary);
    await photo('05-filtered-page');
    await filter('all');await click('.block-nav .prev');
    assert.equal(await body('.block-count'),'第 2 / 3 块');
    await filter('must');assert.equal(await body('.block-count'),'第 1 / 3 块');
  });
  await scene('共享方法单一决定、原位及跨题引用，综合与附录独立',async()=>{
    await b.dark(true);
    await click(pt(Q)+' .method-toggle');
    assert.ok(!await see(pt(Q)+' .method-text'));
    await enter();await brush('skip');await click(badge(Q));await brush('must');
    const mirror='.method-embed .collect-badge', method=await ev(D+'.structure.by_id["A1-m1"]');
    await click(pt(Q)+' '+mirror);
    assert.equal((await card(method)).choice,'must');
    assert.equal((await card(Q)).effective,'skip');
    assert.equal(await ev(C+'.totals.must'),1);
    await filter('must');
    assert.ok(await see(pt(Q)+' .method-text'));
    await photo('06-shared-method');
    await filter('all');
    assert.ok(!await see(pt(Q)+' .method-text'),'恢复用户折叠');
    await filter('must');
    assert.ok(await see(pt(Q)+' '+mirror));assert.ok(await see(pt('A1-02e1')+' '+mirror));
    assert.ok(await see(bd(method)));
    await next();assert.equal(await body('.block-count'),'第 3 / 3 块');
    assert.ok(await see(pt('B1-01e1')+' '+mirror));
    await click('#toc [data-special="combined"]');
    assert.ok(await see(pt('Q-e1')+' '+mirror));assert.ok(!await see(pt('Q-e2')));
    assert.ok(!await see('.block-nav'));
    await filter('all');await brush('maybe');await click(badge('Q-e2'));
    assert.equal((await card('Q-e2')).choice,'maybe');
    await click('#toc [data-special="appendix"]');
    const entry=await ev(D+'.structure.by_id["APP-a1"]');
    await b.select(bd(entry),'取正整数');await click('#collect-pick');
    await filter('maybe');assert.ok(await see(bd(entry)));assert.ok(!await see('.block-nav'));
    assert.equal(await ev(C+'.spans[0].quote'),'取正整数');
    await click('.region-head button','返回 B1');
    assert.equal(await body('.block-count'),'第 3 / 3 块');
    await filter('must');await brush('clear');await click(pt('B1-01e1')+' '+mirror);
    assert.equal((await card(method)).effective,'none');
    assert.equal(await ev(C+'.totals.must'),0);
  });
  await scene('拒写和断网均不乐观改变已选项',async()=>{
    await enter();await click(badge(P));await brush('maybe');
    const before=log();
    for(const mode of ['failure','offline']){
      await ev('document.querySelector("#toast").replaceChildren()');
      await ev(`(()=>{const send=window.fetch;window.fetch=async (path,opts)=>{
        if(path!='/api/v2/collect')return send(path,opts);
        window.fetch=send;
        if('${mode}'==='offline')throw new Error('test');
        return new Response(JSON.stringify({ok:false,error:'文件已变化'}),{status:409});
      }})()`);
      await click(badge(P));
      await wait('document.querySelector("#toast").innerText.includes("收录")');
      assert.equal((await card(P)).choice,'must');
      assert.equal(log(),before);
    }
  });
  await scene('输入与组字、闭卷无收录内容和误触',async()=>{
    await practice();await enter();
    await ev(`document.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}))`);
    await click(badge(Q));
    await ev(`document.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}))`);
    await click('#bar input');await b.type('移动');await b.key('Escape');
    assert.equal(events().length,0);
    await click(badge(P));assert.equal(events().length,1);
    await click('#toc .mask-toggle');await wait(S+'.masked');
    assert.ok(!await see('#collect-tools'));assert.ok(!await see('#collect-toggle'));
    assert.equal(await ev("document.querySelectorAll('.collect-badge,.collect-span').length"),0);
    assert.doesNotMatch(await body('body'),/必抄|可抄|收录|起点为/);
    await click('#bar input');
    await b.type('move');assert.equal(events().length,1);
    await click('#toc .mask-toggle');await wait('!'+S+'.masked');
    assert.equal((await card(P)).choice,'must');
  });
  await scene('局部选区失联后保留原摘录并可取消',async()=>{
    await enter();await formula();await enter();await click('#bar .edb');
    await b.select(bd(P),'一次移动','后位置是');
    const p=await ev(D+'.parts.find(p=>p.key==="A1-01")');
    const r=await b.api('/api/save',{f:await ev(S+'.id'),unit:P,base:p.hash,text:p.raw.replace('$s+d$','$d+s$')});
    assert.ok(r.ok,r.error);
    await ev('getSelection().removeAllRanges()');await refresh();await click('#bar .edb');await enter();
    assert.equal(await ev(C+'.stale[0].quote'),'$s+d$');
    await click('.collect-stale summary');assert.match(await body('.collect-stale'),/\$s\+d\$/);
    await click('.collect-stale button','取消判定');
    assert.equal(await ev(C+'.stale.length'),0);
    assert.equal(events().at(-1).choice,null);
    return book.replace('$s+d$','$d+s$');
  });
  await scene('局部不抄覆盖必抄正文，搜索跳转和退出不残留筛选',async()=>{
    await enter();await click(badge(P));await brush('skip');
    await formula();await filter('must');
    assert.ok(await see(pt(P)));
    assert.ok(await see(bd(P)+' .tex.collect-except'));
    await filter('skip');
    assert.ok(await see(bd(P)+' .tex.collect-hit'));
    await click('#toc [data-go="A1-02"]');
    assert.ok(await see(pt('A1-02')));
    assert.ok(await see('[data-collect-filter="all"][aria-pressed=true]'));
    await enter();
    assert.equal(await ev("document.querySelectorAll('.collect-out,.collect-dim,.collect-badge,.collect-excerpts,[data-tint]').length"),0);
    assert.equal(events().length,2);
  });
  await scene('输入框、真实拖选、收录按原文码点贴合，筛选全文可复位',async()=>{
    await enter();
    await click(pt(P)+' > .hd .tools button','批注');
    await b.type('暂存的文字');
    await click('#side textarea');
    assert.equal(events().length,0);
    await b.key('Escape');
    await b.select(bd(P),'一次移动');
    await click('#collect-pick');
    assert.equal(await ev(C+'.spans[0].quote'),'一次移动');
    assert.equal(await ev("CSS.highlights.get('collect-must').size"),1);
    await click('.block-head button','回全文');await filter('maybe');
    assert.ok(await see('.collect-empty'));await filter('must');
    assert.ok(await see(bd(P)));assert.ok(!await see(pt('B1-01')));
    await enter();assert.ok(await see(pt('B1-01')));
    assert.equal(await ev("CSS.highlights.has('collect-must')"),false);
  });
  for (const name of ['plain','legacy']) await scene(name+' 无收录及新事件',async()=>{
    assert.ok(!await see('#collect-toggle'));assert.equal(events().length,0);
    assert.equal(await see('#bar .seg'),name==='legacy');
  },fixture(name));
  assert.deepEqual(b.errs,[]);
  console.log('总计',n,'项，通过',n-failed,'失败',failed);
  if(failed)process.exitCode=1;
}finally{await b.end();}
