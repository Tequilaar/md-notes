/* node tests/reader-m9.mjs [截图目录]。每组从独立页面开始，只写临时自编稿。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep,HERE} from './browser.mjs';
const fixture = name => fs.readFileSync(HERE+'/fixtures/round2/'+name+'.md','utf8');

function course() {
  const parts = ['---\nformat: cheatsheet-v2\n---','# 灯环与路径'];
  for (const [i,name] of ['直线位移','坐标变换','环形路线','往返距离','周期编号','路线核验'].entries()) {
    const m='ABCDEF'[i];
    parts.push('## '+m+' · '+name);
    for(let n=1;n<=9;n++) {
      const t=m+n, p=t+'-01', q=t+'-02';
      const topic=['求终点','反向移动','起点反推','方向约定','多步合成','路程计算','检查零点','边界判断','起终点比较'][n-1];
      parts.push('### '+t+' · '+topic,'#### '+p+' '+(m==='E'?'周期编号':'有向位移'),
        m==='E' ? '> - 沿灯环正向移动一整圈，灯号不变。设灯数为 $n$，位置 $x$ 对应的灯号是 $x\\bmod n$。符号见[方向表](#APP-a1)。' :
        '> - 位移（displacement）有方向。向右为正，向左为负。起点为 $s$，向右移动七格，终点为 $s+7$。\n> - 相反方向的位移可以抵消。符号见[方向表](#APP-a1)。',
        '$$\nx_{\\mathrm{end}} = s + \\sum_{i=1}^{k}d_i\n$$',
        '##### '+p+'e1 Across the line',
        'A marker starts at position $s=3$. It moves eight steps to the right, then two steps to the left.',
        'Find the final position and the total distance travelled.',
        '###### 解答','$3+8-2=9$. The distance is $10$.','- 方法：'+t+'-m1',
        '##### '+p+'e2 Missing start','A move of $-4$ ends at 6. Find the starting position.',
        '##### '+t+'-m1 统一正方向','> - 把向左的移动写成负数，向右的移动写成正数。起点加上各段位移之和，就是终点。\n> - 求路程时分段取绝对值，再相加。',
        '- 方法：'+t+'-m2','##### '+t+'-m2 画出数轴','先画出零点，向右标出正方向。见[方向表](#APP-a1)。',
        '#### '+q+' 往返','> - 原路返回时，总位移为零。走过的路程可以大于零。',
        '##### '+q+'e1 Round trip','Move five places right and five left. Find the total displacement.',
        '###### 解答','$5-5=0$.','- 方法：'+t+'-m1');
    }
  }
  parts.push('## 综合题','### Q-e1 A walk around the ring',
    'Eight lamps form a circle, numbered from 0 to 7 clockwise. Begin at lamp 1. Treat clockwise motion as positive.',
    'First move five places counterclockwise, then two places clockwise. Identify the final lamp.',
    'Find the signed displacement. Would reversing the order change the final lamp?',
    '#### 我的做法','把每次移动记在数轴上，最后再取余数。',
    '#### 解答','The displacement is $-5+2=-3$. The final label is $(-2)\\bmod 8=6$. The order does not matter.',
    ...Array.from({length:12},(_,i)=>'Check '+(i+1)+'. Adding '+(i+1)+' full turn'+(i?'s':'')+' leaves the final label unchanged.'),
    '- 主知识点：A1-01\n- 关联：E1-01, F9-01\n- 方法：A1-m1',
    '### Q-e2 The return trip','Walk two steps to the right, then two to the left. Where do you stop?',
    '- 主知识点：A1-02\n- 关联：A1-01','## 附录','### APP-a1 方向表',
    '沿箭头为正。参照[零点约定](#APP-a2)。',
    ['| 起点位置 | 向右一格 | 向右两格 | 向右三格 | 向右四格 | 向左一格 | 向左两格 | 向左三格 | 向左四格 | 向左五格 |',
      '|'+ ' ---: |'.repeat(10),...Array.from({length:32},(_,i)=>
        '| '+[0,1,2,3,4,-1,-2,-3,-4,-5].map(x=>x ? '$x_{\\mathrm{end}} = '+i+(x<0?'':'+')+x+' = '+(i+x)+'$' :
          '$s='+i+'$').join(' | ')+' |')].join('\n'),
    '### APP-a2 零点约定','> - 零点取在第一个标记处。');
  return parts.join('\n\n')+'\n';
}
const book=course(), demo=fixture('complete');
const b=await boot({sheet:book,shots:process.argv[2]});
const {ev,send,click,key,shot}=b, S='__mdnote.S', D=S+'.doc', q=JSON.stringify;
const el=s=>'document.querySelector('+q(s)+')', see=s=>ev('!!'+el(s)+'?.getClientRects().length');
const body=s=>ev(el(s)+'.innerText'), count=s=>ev('document.querySelectorAll('+q(s)+').length');
const pt=k=>'[data-k="'+k+'"]', enter=k=>click(pt(k)+' > .hd .split-open'), exit=()=>click('.split-exit');
const fold=k=>click(pt(k)+' > .hd .fold'), left='.split-left', right='.split-right';
const app='a[data-href="#APP-a1"]', draft='半句待核对', pos=s=>ev(el(s)+'.scrollTop');
const seePoint=k=>see(left+' > '+pt(k)), seeQuestion=k=>see(right+' > '+pt(k));
const inspectDraft=async()=>assert.ok(await ev(`Object.values(${S}.drafts).some(d=>d.text===${q(draft)}) &&
  [...document.querySelectorAll('#side textarea')].some(x=>x.value===${q(draft)})`));
let seq=0, failed=0, file;
async function wait(expr) {
  for(let i=0;i<100;i++){ if(await ev(expr))return; await sleep(60); }
  throw Error('等待未完成 '+expr);
}
async function size(width=1536,height=960) {
  await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
  await sleep(150);
}
async function scene(name,check,source=book) {
  seq++;
  try {
    await size();
    await b.dark(seq===3 || seq===5);
    file=seq===1?b.file:b.course+'/'+(['','','直线位移','灯环上的位移','移动与坐标'][seq] || 'scene-'+seq)+'.md';
    if(seq!==1)fs.writeFileSync(file,source);
    await b.go(seq===1?b.url:b.cli(['open','--no-browser',file]).trim());
    await wait('!!window.__mdnote?.S.doc');
    if(source===book)assert.ok(await ev(D+'.structure.valid'),JSON.stringify(await ev(D+'.structure.diagnostics.slice(0,3)')));
    await check();
    assert.equal(fs.readFileSync(file,'utf8')===source,true,'原文字节不变');
    console.log('通过',name);
  }catch(e){ failed++; console.error('失败',name,e.stack.slice(0,650)); await shot('failed-'+seq); }
}
async function annotate(sel,word,k,text) {
  await b.select(sel,word);
  const x=await ev(S+'.sel');
  assert.equal(x?.unit,k); assert.ok(!x.more);
  const raw=await ev(D+'.parts.find(p=>p.key==='+q(k)+').raw');
  assert.equal(raw.slice(x.s,x.e),word);
  await click('#pop button','批注');await b.type(text);await key('Enter',4);
  const expr=D+'.comments.find(c=>c.text==='+q(text)+')';
  await wait(expr);
  const c=await ev(expr);
  assert.equal(c.anchor.quote,word);assert.equal(c.pos.unit,k);
  assert.equal([...raw].slice(c.pos.s,c.pos.e).join(''),word);
  return c.id;
}
async function checkLines(ids) {
  await ev('__mdnote.layout()');
  for(const id of ids) {
    assert.equal(await count('#wires path[data-c="'+id+'"]'),1);
    assert.ok(await count('#bands i[data-c="'+id+'"]'));
  }
}
async function freshDraft(unit) {
  await ev('__mdnote.compose({unit:'+q(unit)+'})');await b.type(draft); await inspectDraft();
}
const rect=s=>ev(el(s)+'.getBoundingClientRect().toJSON()');
async function drag(s,dx,dy) {
  const r=await rect(s), x=r.x+r.width/2,y=r.y+r.height/2;
  await b.drag({x,y},{x:x+dx,y:y+dy});
}
const perf=sel=>ev(`new Promise(resolve=>{const t=performance.now();${el(sel)}.click();
  requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(Math.round(performance.now()-t))))})`);
try {
  await send('Page.addScriptToEvaluateOnNewDocument',{source:`
    new MutationObserver((_,observer)=>{
      if(document.querySelector('.block-count')) {
        observer.disconnect();requestAnimationFrame(()=>requestAnimationFrame(()=>window.firstBlock=performance.now()));
      }
    }).observe(document,{subtree:true,childList:true})`});
  await scene('六模块、54 块逐块翻页与首屏计时',async()=>{
    await wait('!!window.firstBlock');
    const timings=[];
    for(let i=1;i<=54;i++) {
      assert.equal(await body('.block-count'),'第 '+i+' / 54 块');
      const code='ABCDEF'[Math.floor((i-1)/9)]+(1+(i-1)%9);
      for(const suffix of ['-01','-01e1','-01e2','-02','-02e1']) assert.ok(await see(pt(code+suffix)+' > .hd'),code+suffix);
      if(i<54) timings.push(await perf('.block-nav .next'));
    }
    assert.ok(await ev(el('.block-nav .next')+'.disabled'));
    timings.sort((a,b)=>a-b);
    console.log('毫秒，导航至首块两帧',Math.round(await ev('firstBlock')),'切块中位',timings[26],'P95',timings[50],'最大',timings[52]);
    assert.ok(await see(pt('F9-01')+' .split-open'));
    console.log('毫秒，进并排',await perf(pt('F9-01')+' .split-open'),'退并排',await perf('.split-exit'));
    assert.equal(await body('.block-count'),'第 54 / 54 块');
  });
  await scene('真实节点、两栏文字和公式批注、标记、切题与折叠归位',async()=>{
    await fold('A1-01e1/解答');
    await ev(`window.before=[...document.querySelectorAll('#doc .pt')].map(e=>[e,e.parentNode]);scrollTo(0,0)`);
    await enter('A1-01');
    assert.ok(await seePoint('A1-01') && await seeQuestion('A1-01e1'));
    assert.equal(await see('#toc'),false);
    assert.ok(!await see(pt('A1-01e1/解答')+' > .in'));
    assert.deepEqual(await ev("[...document.querySelectorAll('.split-numbers button')].map(x=>x.dataset.question)"),
      ['A1-01e1','A1-01e2','Q-e1','Q-e2']);
    const ids=[];
    ids.push(await annotate(left+' .bd','相反方向','A1-01','先确定正方向，再合并位移。'));
    ids.push(await annotate(right+' .bd','eight steps','A1-01e1','八格向右，记作正数。'));
    ids.push(await annotate(left+' .tex[data-t="s+7"]','7','A1-01','终点坐标需要加上起点。'));
    ids.push(await annotate(right+' .tex','3','A1-01e1','这是起点。'));
    await b.select(left+' .bd','起点为');await click('#pop button','标记');
    await wait("!!document.querySelector('#bands .key')");
    await checkLines(ids);await b.move(1,1);await shot('01-split');
    await click('[data-question="A1-01e2"]');assert.ok(await seeQuestion('A1-01e2'));
    await click('.split-next');assert.ok(await seeQuestion('Q-e1'));
    assert.ok(!await see(pt('Q-e1/解答')+' > .in'));
    await click('.split-prev');assert.ok(await seeQuestion('A1-01e2'));
    await exit();
    assert.ok(await ev(`(()=>{const all=document.querySelectorAll('#doc .pt');return before.length===all.length &&
      before.every(([e,p],i)=>e.parentNode===p && e===all[i])})()`));
    assert.ok(await see(pt('A1-01e1/解答')+' > .in'));
    assert.equal(await count('.split-view'),0);await checkLines(ids);
  });
  await scene('锁定综合题、跨 36 块与目录切换，原节点未卸载，滚动与草稿不变',async()=>{
    await click('#toc [data-special="combined"]');await enter('Q-e1');
    assert.ok(await seePoint('A1-01') && await seeQuestion('Q-e1'));
    await click('.split-lock');await fold('Q-e1/解答');
    if(!await see(pt('Q-e1/我的做法')+' > .in')) await fold('Q-e1/我的做法');
    const id=await annotate(right+' .bd','Eight lamps','Q-e1','先检查灯号，再核对方向。');
    await ev(`window.cardNode=__mdnote.cards.get(${q(id)}).el;cardNode.querySelector('.bd,p')?.dispatchEvent(new MouseEvent('mouseup',{bubbles:true}))`);
    await click('#side .card textarea');await b.type(draft);
    await ev(`window.removed=0;window.qa=${el(right+' > .pt')};
      window.ob=new MutationObserver(rs=>{for(const r of rs)for(const e of r.removedNodes)
        if(e===qa||e.contains(qa))removed++});ob.observe(document.body,{childList:true,subtree:true});
      ${el(right)}.scrollTop=72`);
    const y=await pos(right);
    assert.ok(y>0);
    async function intact(k) {
      assert.ok(await seePoint(k) && await seeQuestion('Q-e1'));await inspectDraft();
      assert.equal(await ev('removed'),0);
      assert.ok(await ev(`qa===${el(right+' > .pt')} && cardNode===__mdnote.cards.get(${q(id)}).el`));
      assert.equal(await pos(right),y);
      assert.ok(await see(pt('Q-e1/解答')+' > .in') && await see(pt('Q-e1/我的做法')+' > .in'));
    }
    await click('.split-points [data-point="E1-01"]'); await intact('E1-01');
    await b.move(1,1);await shot('02-locked');
    const width=(await rect(left)).width;
    await click('.tocb');assert.equal(await ev('getComputedStyle('+el('#toc')+').position'),'fixed');
    assert.ok(await see('#toc .on[data-go="E1-01"]'));
    const active=await rect('#toc .on[data-go="E1-01"]');
    assert.ok(active.top>50 && active.bottom<960);
    assert.equal((await rect(left)).width,width);await shot('03-directory');
    await click('#toc [data-go="F9-01"]');
    assert.ok(!await see('#toc'));await intact('F9-01');
    await click('.tocb');await key('Escape');assert.ok(!await see('#toc'));
    await click('.tocb');await b.at(500,100);assert.ok(!await see('#toc'));await intact('F9-01');
    await click('.tocb');await click('#toc [data-block]');await intact('A1-01');
    await ev(el(right)+'.scrollTop=2000');await sleep(200);
    assert.equal(await count('#bands i[data-c="'+id+'"],#wires path[data-c="'+id+'"]'),0);
    await click('.split-lock');await click('.tocb');await click('#toc [data-go="B2-01"]');
    assert.ok(await seePoint('B2-01') && await seeQuestion('B2-01e1'));
    await exit();assert.ok(await see('.region-head'));
  });
  await scene('原位附录、宽表、拖高、浮窗移动缩放、边界钳制与窄屏',async()=>{
    await enter('A1-01e1');await freshDraft('A1-01e1');
    await click(left+' '+app);assert.ok(await see('#peek.docked'));
    await inspectDraft();assert.ok(await seeQuestion('A1-01e1'));
    assert.equal(await count('#peek .pt,#peek [data-k]'),0);
    assert.ok(await ev(el('#peek .tw')+'.scrollWidth>'+el('#peek .tw')+'.clientWidth'));
    assert.ok(await see('#peek .katex'));assert.match(await body('#peek'),/被 \d+ 处引用/);
    assert.doesNotMatch(await body('#doc'),/被 \d+ 处引用/);
    const h=(await rect('#peek')).height;
    await drag('.peek-grip',0,-70);assert.ok((await rect('#peek')).height>h+50);
    assert.ok((await rect(left)).bottom<=(await rect('#peek')).top+1);
    await b.move(2,2);await shot('04-drawer');
    await click('#peek button','浮动窗口');
    let r=await rect('#peek');assert.ok(await see('#peek.floating'));
    await drag('.peek-title',-110,55);
    const moved=await rect('#peek');assert.ok(moved.x<r.x-80 && moved.y>r.y+40);
    await drag('.peek-size',70,50);r=await rect('#peek');
    assert.ok(r.width>moved.width+55 && r.height>moved.height+35);
    await drag('.peek-title',-1800,-1400);r=await rect('#peek');
    assert.ok(r.left>=0 && r.top>=(await rect('#bar')).bottom-1);
    await drag('.peek-title',1900,1500);r=await rect('#peek');assert.ok(r.right<=1537 && r.bottom<=961);
    await drag('.peek-title',-180,-50);await b.move(2,2);await shot('05-floating');
    r=await rect('#peek');await click('#peek button','关闭');await click(left+' '+app);
    assert.ok(await see('#peek.floating'));assert.equal((await rect('#peek')).width,r.width);
    await size(760,1024);assert.ok(await see('#peek.docked'));
    assert.ok((await rect(left)).bottom<=(await rect(right)).top);
    assert.ok(await ev('document.documentElement.scrollWidth<=innerWidth+1'));
    await inspectDraft();
    assert.ok((await rect(right)).bottom<=(await rect('#side .card.on')).top+1);
    assert.ok((await rect('#side .card.on')).bottom<=(await rect('#peek')).top+1);
    await shot('06-narrow');
    await size();await exit();await inspectDraft();
  });
  await scene('普通阅读与题内前置方法、只读选区、内部历史、跳原文、查找和输入法',async()=>{
    const page=await ev(S+'.study.page');
    await click('#doc '+app);assert.ok(await see('#peek'));
    assert.equal(await ev(S+'.study.page'),page);
    await b.select('#peek .bd','沿箭头'); assert.ok(!await see('#pop'));
    await ev('getSelection().removeAllRanges()');await click('#peek a[data-href="#APP-a2"]');
    assert.match(await body('#peek'),/第一个标记/);await click('#peek button','返回');
    assert.match(await body('#peek'),/方向表/);
    await click('#bar input');await b.type('画出数轴');await wait("!!document.querySelector('.menu[data-find]')");
    assert.doesNotMatch(await body('.menu[data-find]'),/没有找到/);
    await key('Escape');assert.ok(await see('#peek'));
    await ev(`document.activeElement.blur();document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',isComposing:true}))`);
    assert.ok(await see('#peek'));await key('Escape');assert.ok(!await see('#peek'));
    await enter('A1-01');
    await click(right+' .method-embed a[data-href="#A1-m2"]');
    assert.match(await body('#peek'),/通用解法.*|画出数轴/);
    await click('#peek '+app);await click('#peek button','返回');assert.match(await body('#peek'),/画出数轴/);
    await click('#peek button','跳到原文');
    assert.ok(!await see('#peek') && !await see('.split-view') && await see(pt('A1-01/A1-m2 画出数轴')+'.flash'));
  });
  await scene('无焦点接收外部回复，保留并排、展开的解答、预览与草稿',async()=>{
    const f=await ev(S+'.id'),c=await b.api('/api/comment',{f,unit:'A1-01',text:'坐标正方向'});
    assert.ok(c.ok);await ev('__mdnote.refresh()');
    // CDP 派发鼠标后无头窗口会持续持有焦点。本组只点 DOM，另开窗口实测失焦，不改 hasFocus。
    await ev(el(pt('A1-01')+' .split-open')+'.click()');
    await ev(el(pt('A1-01e1/解答')+' .fold')+'.click()');
    await ev('__mdnote.compose({unit:"A1-01e1"},'+q(draft)+')');
    await ev(el(left+' '+app)+'.click()');await ev(el('.peek-switch')+'.click()');
    await inspectDraft();
    await ev(el('.peek-body')+'.scrollTop=245;'+el('#peek .tw')+'.scrollLeft=80');
    const r=await rect('#peek'),y=await pos('.peek-body'),x=await ev(el('#peek .tw')+'.scrollLeft');
    assert.ok(y>0 && x>0);
    const other=await send('Target.createTarget',{url:'about:blank',newWindow:true});
    try{
      if(other.error)throw Error(other.error.message);
      await wait('!document.hasFocus()');
      assert.deepEqual(await ev('[document.visibilityState,document.hasFocus()]'),['visible',false]);
      b.cli(['reply','--by','codex',file,c.id],'右移为正');
      await wait(D+'.comments.some(c=>c.replies.some(r=>r.text==="右移为正"))');
      assert.ok(!await ev('document.hasFocus()'));
      assert.ok(await seeQuestion('A1-01e1') && await see(pt('A1-01e1/解答')+' > .in'));
      assert.ok(await see('#peek.floating'));assert.deepEqual(await rect('#peek'),r);
      assert.equal(await pos('.peek-body'),y);assert.equal(await ev(el('#peek .tw')+'.scrollLeft'),x);
      await inspectDraft();
    } finally {await send('Target.closeTarget',{targetId:other.result.targetId});}
  });
  await scene('待认可的附录和综合题撤销展示，正文草稿不丢',async()=>{
    await enter('A1-01');await click('[data-question="Q-e1"]');await click('.split-lock');
    await freshDraft('Q-e1');await click(left+' '+app);assert.ok(await see('#peek'));
    try {
      fs.writeFileSync(file,book.replace('沿箭头为正','待认可内容').replace('Eight lamps','Nine lamps'));
      await ev('__mdnote.refresh()');await wait(D+'.pending.length>0');
      assert.ok(!await see('#peek') && !await see('.split-lock[aria-pressed=true]'));
      assert.match(await body('#toast'),/核对|改动|锁定/);await inspectDraft();
      await click('#doc '+app);assert.ok(!await see('#peek'));assert.match(await body('#toast'),/核对|改动|锁定/);
    }finally{ fs.writeFileSync(file,book); }
  });
  await scene('重号方法拒绝猜测',async()=>{
    await click('#doc a[data-href="#A1-m1"]');assert.match(await body('#toast'),/编号重复/);assert.ok(!await see('#peek'));
  },fixture('conflicting'));
  await scene('缺失附录不跳页',async()=>{
    await click('#doc a[data-href="#APP-a9"]');assert.match(await body('#toast'),/找不到/);assert.ok(!await see('#peek'));
  },fixture('damaged'));
  await scene('同一引用数只出现在提示、预览详情与删除建议，批注也能原位调取',async()=>{
    const k=await ev(D+'.structure.by_id["A1-m1"]');
    const c=await b.api('/api/comment',{f:await ev(S+'.id'),unit:'A1-01',text:'回看[方法](#A1-m1)'});
    assert.ok(c.ok);
    b.cli(['suggest','--by','codex',file,k,'--delete','--why','核对方法引用']);
    await ev('__mdnote.refresh()');
    const refs=await ev(D+'.structure.ref_by["A1-m1"].length');
    assert.equal(refs,4);
    const label='被 '+refs+' 处引用';
    assert.ok((await ev(el(pt(k)+' > .hd h5')+'.title')).includes(label));
    assert.ok(!(await body('#doc')).includes(label));
    const check=async()=>assert.equal(await body('.card.sug details.compare .ref-count'),label);
    await check();
    await click('.card.sug .who');await check();
    await click('.card.com a[data-href="#A1-m1"]');
    assert.equal(await body('#peek summary'),label);
    await click('#peek summary');assert.match(await body('#peek details'),/Q-e1/);
    assert.equal(await ev(S+'.armed'),null);
    await click('#peek button','关闭');
    assert.equal(await ev(D+'.suggestions[0].state'),'open');
  },demo);
  await scene('题内方法的批注和高亮回到同一份原文，折叠记忆与进入位置恢复',async()=>{
    const host=pt('A1-01e1')+' .method-embed';
    await click(host+' .method-toggle');
    await ev('scrollTo(0,100)');await sleep(180);
    const y=await ev('scrollY');
    assert.ok(y>0);
    await enter('A1-01e1');await click(right+' .method-toggle');
    const k=await ev(D+'.structure.by_id["A1-m1"]');
    const id=await annotate(right+' .method-text .bd','求路程时',k,'区分路程与位移。');
    await checkLines([id]);await exit();
    assert.ok(!await see(host+' .method-text'));
    assert.ok(Math.abs((await ev('scrollY'))-y)<=2);
    assert.equal(await count('.card.com'),1);
    await click(host+' .method-toggle');
    assert.equal(await count('#bands i[data-c="'+id+'"]'),2);
    assert.equal(await count('#wires path[data-c="'+id+'"]'),1);
  });
  await scene('全文折叠记忆、闭卷与换稿清理',async()=>{
    await click('#bar button','更多');await click('.menu button','启用二轮');
    await wait("!!document.querySelector('#toc .mask-toggle')");
    if(await see('.block-head'))await click('.block-head button','回全文');
    await fold('A1-02');await enter('A1-01');await exit();
    assert.ok(!await see('.block-head') && !await see(pt('A1-02')+' > .in'));
    await enter('A1-01');await click(left+' '+app);await click('.tocb');await click('#toc .mask-toggle');
    await wait(S+'.masked');assert.equal(await count('#peek,.split-view,.split-open'),0);
    assert.doesNotMatch(await ev('document.body.innerText'),/方向表|统一正方向/);
    await click('#bar button','揭开并核对');await wait('!'+S+'.masked');
    await enter('A1-01');await click(left+' '+app);
    const id=new URL(b.url).searchParams.get('f');
    await ev('__mdnote.open('+q(id)+')');await wait(S+'.id==='+q(id));
    assert.equal(await count('#peek,.split-view'),0);assert.ok(await see('#toc'));
  },demo);
  for(const name of ['legacy','plain'])await scene(name+' 无新版控件，原目录与标签不变',async()=>{
    assert.equal(await count('.split-open,.split-view,#peek'),0);
    assert.ok(await see('#toc [data-go]'));assert.equal(await see('.chip'),name==='legacy');
  },fixture(name));
  assert.deepEqual(b.errs,[]);
  console.log('并排与预览共 '+seq+' 组，失败 '+failed+'，跳过 0');
  if(failed)process.exitCode=1;
} finally { await b.end(); }
