/* 题内解法和闭卷留图。隔离资料，图片由本页合成，复制只检查内存替身。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep,HERE} from './browser.mjs';
const book=fs.readFileSync(HERE+'/fixtures/round2/complete.md','utf8');
const example='A1-01e1', other='A1-02e1', method='A1-01/A1-m1 统一正方向';
const p=k=>'[data-k="'+k+'"]', m=k=>'[data-embed-for="'+k+'"]';
const marked=book.replace('先约定','🧭 先约定').replace('未折返的位置。',()=>
  '未折返的位置。记作 $u+7$。\n\n$$\nz+9=12\n$$');
const b=await boot({sheet:book,shots:process.argv[2]});
const {click,ev,key,shot}=b, S='__mdnote.S', D=S+'.doc', q=JSON.stringify;
const el=s=>'document.querySelector('+q(s)+')';
const see=s=>ev('!!'+el(s)+'?.getClientRects().length');
const body=s=>ev(el(s)+'.innerText');
const count=s=>ev('document.querySelectorAll('+q(s)+').length');
const wait=async exp=>{
  for(let i=0;i<80;i++){if(await ev(exp)) return; await sleep(60);}
  throw Error('等待 '+exp);
};
let file,url,num=0,fail=0;
const refresh=()=>ev('__mdnote.refresh()');
const region=()=>click('[data-special="combined"]');
const fold=k=>click(p(k)+' > .hd .fold');
const next=()=>click('.blind-nav button','下一题');
const exit=()=>click('#bar .main');
const tool=name=>click('.blind-tools button',name);
const save=()=>click('.blind-note button','保存批注');
const cancel=()=>click('.blind-note button','取消');
const here=async s=>{await ev(el(s)+".scrollIntoView({block:'center'})");await sleep(300);};
async function scene(name,fn,source=book) {
  num++;
  try {
    await b.size(1440,1000);await b.dark(false);
    file=num===1?b.file:b.course+'/reader-'+num+'.md';
    if(num===1) url=b.url;
    else {
      fs.writeFileSync(file,source);
      url=b.cli(['open','--no-browser',file]).trim();
      await b.go(url);
    }
    await wait('!!window.__mdnote?.S.doc');
    await fn();
    assert.equal(fs.readFileSync(file,'utf8'),source,'原文未变');
    console.log('通过',name);
  } catch(e) {
    fail++;
    console.error('失败',name,e.stack.slice(0,480));
    await shot('failed-'+num);
  }
}
async function blind(combined=false) {
  await click('#bar button','更多'); await click('.menu button','启用二轮');
  await wait('!!document.querySelector("#toc .mask-toggle")');
  if(combined) await region();
  await click('#toc .mask-toggle'); await wait(S+'.masked');
}
async function clean(){
  assert.equal(await count('.method-embed,.card,.read-warning,.read-links,#bands i'),0);
  assert.doesNotMatch(await ev("document.body.innerText+' '+document.title+' '+[...document.querySelectorAll('[title],[aria-label]')].map(e=>[e.title,e.getAttribute('aria-label')]).join(' ')"),
    /单点题|统一正方向|主知识点|A1-|Q-e|B1-|demo-7|final label is|先画数轴|方向表|DANGLING|RELATION|上次的笔记/);
}
async function comment(selector,token,unit,text){
  await b.select(selector,token);
  const x=await ev(S+'.sel');
  assert.equal(x?.unit,unit);assert.equal(x.more,false);
  const raw=await ev(D+'.parts.find(x=>x.key==='+q(unit)+').raw');
  assert.equal(raw.slice(x.s,x.e),token);
  await click('#pop button','批注');await b.type(text);await key('Enter',4);
  await wait(D+'.comments.some(c=>c.text==='+q(text)+')');
  const c=await ev(D+'.comments.find(c=>c.text==='+q(text)+')');
  assert.equal(c.unit,unit); assert.equal(c.pos.unit,unit);
  assert.equal(c.anchor.quote,token);
  assert.equal(c.pos.s,[...raw.slice(0,x.s)].length);
  assert.equal([...raw].slice(c.pos.s,c.pos.e).join(''),token);
  return c.id;
}
async function bands(id,hosts) {
  await ev('__mdnote.layout()');
  assert.equal(await count('#wires path[data-c="'+id+'"]'),1);
  assert.equal(await count('#bands i[data-c="'+id+'"]'),hosts.length);
  for (const k of hosts) assert.ok(await ev(`(()=>{
    const r=${el(m(k)+' .bd')}.getBoundingClientRect();
    return [...document.querySelectorAll('#bands i[data-c="${id}"]')].some(i=>{
      const y=i.getBoundingClientRect().top;return r.top-3<=y && y<=r.bottom;});
  })()`),k);
}
async function lineAt(id,k) {
  assert.ok(await ev(`(()=>{
    const r=${el(m(k)+' .bd')}.getBoundingClientRect();
    const y=document.querySelector('#wires path[data-c="${id}"]').getPointAtLength(0).y+document.querySelector('#stage').getBoundingClientRect().top;
    return y>=r.top && y<=r.bottom+3;})()`),'连线宿主 '+k);
}
async function trace(delay='') {
  await ev(`(()=>{
    const fetch0=window.fetch;window.calls=[];
    window.fetch=async (url,opt)=>{
      const path=String(url).split('?')[0];
      if(opt?.method==='POST')calls.push([path,path==='/api/comment'?JSON.parse(opt.body):null]);
      const res=await fetch0(url,opt);
      if(path===${q(delay)} && !window.late){
        await new Promise(resolve=>window.late=resolve);
        window.returned=true;
      }
      return res;
    };
  })()`);
}
const reads=async(doc)=> {
  const d=doc || await ev('({log:'+D+'.log,id:'+S+'.id})');
  const read=f=>fs.existsSync(f)?fs.readFileSync(f,'utf8'):'';
  return {accepted:read(b.env.MDNOTE_DATA+'/docs/'+d.id+'/accepted.md'),log:read(b.course+'/'+d.log)};
};
async function paste(how='paste') {
  await ev(`(async()=>{
    const c=document.createElement('canvas');c.width=500;c.height=154;
    const g=c.getContext('2d'); g.fillStyle='white';g.fillRect(0,0,c.width,c.height);
    g.strokeStyle='#c9d6ec';for(let i=0;i<5;i++){g.beginPath();g.moveTo(0,32*i);g.lineTo(c.width,32*i);g.stroke();}
    g.fillStyle='#203e71';g.font='italic 29px serif';g.fillText('d = −5 + 2 = −3',24,53);
    g.fillText('1 + d = −2   ≡   6   (mod 8)',24,110);
    const data=new DataTransfer();
    data.items.add(new File([await new Promise(r=>c.toBlob(r))],'note.png',{type:'image/png'}));
    const box=document.querySelector('.blind-note textarea')||document.body;
    if('${how}'==='pick'){
      const input=document.querySelector('.blind-note input[type=file]');
      input.files=data.files;input.dispatchEvent(new Event('change'));
    } else box.dispatchEvent('${how}'==='paste'?new ClipboardEvent('paste',{clipboardData:data,bubbles:true,cancelable:true}):
      new DragEvent('drop',{dataTransfer:data,bubbles:true,cancelable:true}));
  })()`);
}
async function attach(how) {
  await tool('贴作答图');
  await paste(how);
  // 图片解码会把保存按钮下移。等预览有实际尺寸后，再让浏览器按坐标点。
  await wait('document.querySelector(".blind-note img")?.naturalWidth===500');
  assert.deepEqual(await ev('calls'),[],'预览时不得上传');
}
try {
  await scene('例题的正文、目录与搜索名称',async()=>{
    assert.match(await body(p(example)+' > .hd'),/例题/);
    assert.match(await body('#toc'),/例题/);
    await click('#bar input');await b.type('One move');
    assert.match(await body('.menu[data-find]'),/例题/);
    assert.doesNotMatch(await ev("document.body.outerHTML"),/单点题/);
  });
  await scene('整卡批注从右边框引出，保存、折叠和换宽度后仍贴边',async()=>{
    const root=p('A1-01'), tools=root+' > .hd .tools button';
    const edge=async()=>{
      const gap=await ev(`(()=>{
        const card=${el(root)}.getBoundingClientRect();
        const line=document.querySelector('#wires path');
        const a=line.getPointAtLength(0).matrixTransform(line.getScreenCTM());
        return {dx:a.x-card.right,inside:a.y>card.top && a.y<card.bottom};
      })()`);
      assert.ok(Math.abs(gap.dx)<1 && gap.inside,JSON.stringify(gap));
      assert.equal(await count('#bands i[data-c]'),0);
    };
    await click(tools,'批注');
    await edge();
    assert.equal(await body('.card.new .who'),'批注整卡');
    await b.type('整张卡片的备注');await click('.card.new button','保存');
    await wait(D+'.comments.length===1');
    assert.equal(await ev(D+'.comments[0].pos.st'),'whole');
    await edge();
    await b.go(url); await wait('!!document.querySelector("#wires path")');
    await edge();
    await fold('A1-01');await edge();
    await fold('A1-01');await b.size(1210,910);await sleep(250);await edge();
    await b.size(800,800);await sleep(200);assert.ok(!await see('#wires'));
  });
  await scene('单独选标题或正文中的同一串字，不用按键就能批注到各自位置',async()=>{
    const k='A1-01', root=p(k), title=root+' > .hd h4', bodyText=root+' > .in > .bd';
    const first=await comment(title,'有向位移',k,'只说标题');
    const second=await comment(bodyText,'有向位移',k,'只说正文');
    await b.go(url);await wait('document.querySelectorAll("#wires path").length===2');
    for (const [id,sel] of [[first,title],[second,bodyText]]) {
      assert.ok(await ev(`(()=>{
        const r=${el(sel)}.getBoundingClientRect();
        const b=${el('#bands i[data-c="'+id+'"]')}.getBoundingClientRect();
        const line=${el('#wires path[data-c="'+id+'"]')};
        const a=line.getPointAtLength(0).matrixTransform(line.getScreenCTM());
        return b.top+b.height/2>=r.top && b.top+b.height/2<=r.bottom &&
          a.x>=b.left-1 && a.x<=b.right+1 && Math.abs(a.y-b.bottom)<2;
      })()`),sel);
    }
  },book.replace('位移（displacement）','有向位移（displacement）'));
  const paragraph=p('A1-01')+' > .in > .bd';
  const selectBody=()=>ev(`(()=>{
    const w=document.createTreeWalker(${el(paragraph)},NodeFilter.SHOW_TEXT);
    let n;while((n=w.nextNode())&&!n.data.includes('相反方向')) {}
    const start=n.data.indexOf('相反方向');
    getSelection().setBaseAndExtent(n,start,n,start+4);
  })()`);
  await scene('松手后才收到正文选区，也能直接点批注',async()=>{
    const text='相反方向';
    await click(paragraph);
    // 模拟松手检查已经结束后，浏览器才给出最终的文字范围。不派发按键或第二次鼠标事件。
    await selectBody();
    await wait('!document.getElementById("pop").hidden');
    assert.equal(await ev(S+'.sel?.view'),text);
    await click('#pop button','批注');
    assert.equal(await ev(S+'.active.data.quote'),text);
    await click('.card.new button','放弃');
  });
  await scene('收录筛掉首条解法，整卡连线仍停在可见解法上方',async()=>{
    assert.ok(await ev(D+'.structure.valid'));
    const root=p(example), first=m(example)+'[data-embed-unit*="A1-m2"]', second=m(example)+'[data-embed-unit*="A1-m1"]';
    await click('#collect-toggle');
    await click(second+' .collect-badge');await wait('!'+S+'.study.collect.pending');
    await click('[data-collect-filter="must"]');
    assert.ok(await count(first+'.collect-out')===1 && !await see(first) && await see(second));
    await click(root+' > .hd .tools button','批注');
    await wait('!!document.querySelector("#wires path")');
    const gap=await ev(`(()=>{
      const card=${el(root)}.getBoundingClientRect(), end=${el(second)}.getBoundingClientRect().top;
      const line=document.querySelector('#wires path');
      const a=line.getPointAtLength(0).matrixTransform(line.getScreenCTM());
      return {dx:a.x-card.right,dy:a.y-card.top,height:end-card.top};
    })()`);
    assert.ok(Math.abs(gap.dx)<1 && gap.dy>0 && gap.dy<gap.height,JSON.stringify(gap));
  },book.replace('方法：A1-m1','方法：A1-m2,A1-m1').replace('#### A1-02',
    '##### A1-m2 再检查\n\n核算次数。\n\n#### A1-02').replace('先约定','先核对符号和各段位移。'.repeat(30)+'先约定'));
  for (const field of ['#bar input','#side textarea']) await scene(field+' 保留焦点时只对正文划词弹出浮条',async()=>{
    if(field==='#side textarea') await click(p('A1-01')+' > .hd .tools button','批注');
    await ev(el(field)+'.focus()');await b.type('输入中的字');await ev(el(field)+'.select()');
    await sleep(100);
    assert.equal(await ev(el(field)+'.selectionEnd'),5);
    assert.ok(!await see('#pop'));
    await ev(el(field)+'.setSelectionRange(0,0)');
    await selectBody();await sleep(150);
    assert.ok(await ev('document.activeElement==='+el(field)));
    assert.ok(await see('#pop'));
    assert.equal(await ev(S+'.sel?.view'),'相反方向');
    await key('Escape');
    assert.ok(!await see('#pop'));
    assert.equal(await ev(el(field)+'.value'),'输入中的字');
  });
  await scene('原位编辑器内选择文字不弹批注浮条',async()=>{
    await click('#bar .edb');await click(p('A1-01')+' > .hd .m-edit');
    await b.readyEditor();
    await ev(el('.live-editor')+'.editor.view.dispatch({selection:{anchor:2,head:6}})');
    await sleep(120);
    assert.ok(await ev('!getSelection().isCollapsed'));
    assert.ok(!await see('#pop'));
    await click('.live-cancel');
  });
  await scene('Esc 收起后同一选区不重弹，换选区仍可批注',async()=>{
    await selectBody();await wait('!document.getElementById("pop").hidden');
    await key('Escape');assert.ok(!await see('#pop'));
    assert.equal(await ev('getSelection().toString()'),'相反方向');
    await ev('document.dispatchEvent(new Event("selectionchange"))');
    assert.ok(!await see('#pop'));
    await ev('getSelection().extend(getSelection().focusNode,getSelection().focusOffset-2)');
    await wait('!document.getElementById("pop").hidden');
    assert.equal(await ev(S+'.sel.view'),'相反');
  });
  await scene('子元素拦截松手事件也能结束拖选',async()=>{
    await ev(`(()=>{
      const target=${el(paragraph)};
      target.addEventListener('mouseup',e=>e.stopPropagation(),{once:true});
      for (const type of ['mousedown','mouseup']) target.dispatchEvent(new MouseEvent(type,{bubbles:true}));
    })()`);
    assert.equal(await ev(S+'.down'),false);
    await ev(el(paragraph)+'.dispatchEvent(new MouseEvent("mousedown",{bubbles:true}))');
    assert.equal(await ev(S+'.down'),true);
    await ev(el(paragraph)+'.dispatchEvent(new PointerEvent("pointercancel",{bubbles:true}))');
    assert.equal(await ev(S+'.down'),false);
    await selectBody();await wait('!document.getElementById("pop").hidden');
  });
  await scene('题内解法、原位收纳、折叠和跳回',async()=>{
    const host=m(example), answer=p(example+'/解答');
    assert.ok(await see(host+' .bd')); assert.match(await body(host),/通用解法\s*·\s*统一正方向/);
    assert.match(await body(host),/先约定/); assert.ok(!await see(answer+' > .in'));
    assert.equal(await count(m('A1-01e2')),0);
    assert.equal(await count(p(method)),1);assert.ok(await see(p(method)+'.method-store'));
    assert.ok(!await see(p(method)+' > .in'));
    assert.equal(await count('.method-embed .pt,.method-embed[data-k]'),0);
    await b.send('Emulation.setEmulatedMedia',{media:'print'});
    try {assert.ok(!await see(host));assert.ok(await see(p(method)+' > .in'));}
    finally {await b.send('Emulation.setEmulatedMedia',{media:'screen'});}
    await b.size(1440,1130);await sleep(260);await shot('01-example');
    await fold(example+'/解答'); assert.ok(await see(host+' .bd'));await shot('02-answer');
    await fold(example+'/解答');assert.ok(await see(host+' .bd'));
    await click(host+' .method-toggle');assert.ok(!await see(host+' .bd'));
    assert.ok(await see(m(other)+' .bd'));
    await fold(example);await fold(example); await refresh();
    assert.ok(!await see(host+' .bd'));await click(host+' .method-toggle');
    await click(host+' [data-href="#A1-m1"]');assert.ok(await see(p(method)+' > .in'));
    assert.equal(await count(host),1);await here(p(method));await shot('03-source');
    await b.dark(true);await sleep(200);await here(host);await shot('04-dark');
    await b.size(390,900);await b.dark(false);await here(host);await shot('05-narrow');
    assert.ok(await ev('document.documentElement.scrollWidth<=innerWidth+1'));
  });
  await scene('多方法有序、依赖只链接、独立方法可达',async()=>{
    assert.deepEqual(await ev(`[...document.querySelectorAll('${m(example)}')].map(x=>x.dataset.embedUnit)`),
      ['A1-01/A1-m2 再检查',method]);
    assert.ok(await see(m(example)+' [data-href="#A1-m3"]'));
    assert.equal(await count('.method-embed .method-embed'),0);
    assert.ok(await see(p('A1-01/A1-m3 补充')+' > .in'));
    await click(m(example)+' [data-href="#A1-m3"]');
    assert.ok(await see('#peek'));assert.ok(await see(m(example)));
    await click('#peek button','跳到原文');
    assert.ok(await see(p('A1-01/A1-m3 补充')+'.flash'));
  },book.replace('方法：A1-m1','方法：A1-m2,A1-m1').replace('#### A1-02',
    '- 方法：A1-m3\n\n##### A1-m2 再检查\n\n核算次数。\n\n##### A1-m3 补充\n\n先列式。\n\n#### A1-02'));
  await scene('未认可的原方法仍可见且撤掉所有题内副本',async()=>{
    fs.writeFileSync(file,book.replace('先约定','待核对'));
    await refresh();await wait(D+'.pending.length>0');
    assert.equal(await count('.method-embed'),0);assert.ok(await see(p(method)+' > .in'));
    assert.ok(await see('#side .pend'));fs.writeFileSync(file,book);
  });
  await scene('修改建议使原方法自动展开',async()=>{
    assert.ok(!await see(p(method)+' > .in'));
    b.cli(['suggest','--by','codex',file,method,'--why','用词'],'<<<<<<< 原文\n先约定\n=======\n先确定\n>>>>>>> 改成\n');
    await refresh();await wait(D+'.suggestions.length===1');
    assert.ok(await see(p(method)+' > .in'));assert.ok(await see('.card.sug'));
    assert.equal(await count('.method-embed ins'),0);
  });
  for (const [name,text] of [['重号',book.replace('#### A1-02','##### A1-m1 同编号\n\n另一段。\n\n#### A1-02')],
    ['自环',book.replace('#### A1-02','- 方法：A1-m1\n\n#### A1-02')]]) {
    await scene(name+'方法不嵌入',async()=>{
      assert.equal(await count('.method-embed'),0);assert.ok(await see(p(method)+' > .in'));
      assert.match(await body(p(example)+' > .hd'),/问题/);
    },text);
  }
  await scene('一源多处高亮与唯一连线、跨块和综合题',async()=>{
    const id=await comment(m(example)+' .bd','带符号的位移',method,'先画数轴，检查符号。');
    await bands(id,[example,other]); await lineAt(id,example);
    await click(m(other)+' .bd');await bands(id,[example,other]);await lineAt(id,other);
    await click(m(other)+' .method-toggle');await bands(id,[example]);
    assert.match(await body(m(other)),/批注 1/);
    await click(m(example)+' .method-toggle');assert.ok(!await count('#wires path'));
    assert.match(await body(m(example)),/批注 1/);
    await click(m(example)+' .method-toggle');await click(m(other)+' .method-toggle');
    await refresh();await bands(id,[example,other]);assert.equal(await count('#side .card'),1);
    await b.size(1440,1160);await ev('scrollTo(0,0)');await sleep(250);await shot('06-same');
    await click('.block-nav .next');await bands(id,['B1-01e1']);
    await lineAt(id,'B1-01e1');await shot('07-block');
    await region();await bands(id,['Q-e1']);await lineAt(id,'Q-e1');await shot('08-region');
    await click(m('Q-e1')+' [data-href="#A1-m1"]');assert.ok(await see(p(method)+' > .in'));
    assert.equal(await count('#side .card'),1);
    await b.go(url);await refresh();
    assert.equal(await count(p(method)),1);assert.equal(await count('.method-embed'),4);
    assert.equal(await count('#side .card'),1);
  },marked);
  await scene('行内与独立公式、重点、题干与解答、跨段隔离',async()=>{
    const host=m(example);
    await comment(host+' .tex','7',method,'行内');
    await b.select(host+' .bd','先约定','向右为正');await click('#pop button','标记');
    await wait('document.querySelectorAll("#bands .key").length===2');
    await comment(p(example)+' > .in > .bd','move two',example,'题干');
    await fold(example+'/解答');
    await comment(p(example+'/解答')+' .tex','2',example+'/解答','本题');
    const sel=await ev(`(()=>{
      const r=document.createRange();r.setStart(${el(p(example)+' > .in > .bd')},0);
      r.setEndAfter(${el(host+' .bd')});return __mdnote.source(r);
    })()`);
    assert.equal(sel.unit,example);assert.ok(sel.more);
    assert.doesNotMatch(await ev(D+'.parts.find(p=>p.key==="A1-01e1").raw.slice('+sel.s+','+sel.e+')'),/解答|先约定/);
    await click('.block-nav .next');
    await comment(m('B1-01e1')+' .disp','9',method,'另一个题型');
    assert.equal(await count('#bands .key'),1);
    await b.go(url);await refresh();await wait(D+'.comments.length===5');
    assert.ok(await ev(D+'.comments.every(c=>c.pos.st==="ok")'));
  },marked);
  await scene('图片选择绑定原方法',async()=>{
    assert.ok(await see(m(example)+' img'));
    await click(m(example)+' img');
    const sel=await ev(S+'.sel');
    assert.equal(sel.unit,method);
    assert.equal(await ev(D+'.parts.find(p=>p.key==='+q(method)+').raw.slice('+sel.s+','+sel.e+')'),'![图](images/demo.png)');
    await click('#pop button','批注');await b.type('图上这个符号');await key('Enter',4);
    await wait(D+'.comments[0]?.anchor.quote==="![图](images/demo.png)"');
    assert.equal(await count('#bands i'),2);
  },await (async()=>{
    fs.mkdirSync(b.course+'/images',{recursive:true});
    const url=await ev('document.createElement("canvas").toDataURL()');
    fs.writeFileSync(b.course+'/images/demo.png',Buffer.from(url.split(',')[1],'base64'));
    return book.replace('未折返的位置。','未折返的位置。\n\n![图](images/demo.png)');
  })());
  await scene('综合题闭卷范围、题目和计数',async()=>{
    await blind(true);assert.equal(await body('#toc .scope span'),'综合题');
    assert.equal(await count('#safe-hits button'),2);
    await clean();await shot('09-scope');
  });
  await scene('闭卷默认无输入框、不开面板不收图、不残留',async()=>{
    await blind(); await trace();await paste();await paste('drop');await sleep(180);
    assert.deepEqual(await ev('calls'),[]);
    assert.ok(!await see('#answer')); assert.ok(!await see('.blind-note'));
    await clean();await shot('10-blind');
    await exit();assert.ok(!await see('#tray'));assert.equal(await count('#side .card'),0);
  });
  await scene('文字草稿手动找回、输入法焦点、重开与对照',async()=>{
    await blind();await tool('文字草稿');await click('#answer');await b.type('第一份思路');
    await ev('window.t=document.querySelector("#answer");t.setSelectionRange(1,2);t.dispatchEvent(new CompositionEvent("compositionstart",{bubbles:true}));__mdnote.refresh()');
    assert.ok(await ev('t===document.activeElement && __mdnote.S.ime'));
    await ev('t.dispatchEvent(new CompositionEvent("compositionend",{bubbles:true}))');await sleep(100);
    assert.ok(await ev('t===document.activeElement && t.selectionStart===1 && t.value==="第一份思路"'));
    await tool('收起草稿');assert.match(await body('.blind-tools'),/找回文字草稿（1 份）/);
    assert.equal(await ev('t.value'),'');await tool('找回文字草稿');
    assert.equal(await ev('t.value'),'第一份思路');
    await click('.blind-page button','重新作答');await click('.blind-page button','开始新作答');
    if(!await see('#answer')) await tool('找回文字草稿');
    await click('#answer');await b.type('第二份思路');
    await next();await click('.blind-nav button','上一题');await b.go(url);
    assert.ok(!await see('#answer'));await clean();
    assert.match(await body('.blind-tools'),/找回文字草稿（2 份）/);await shot('11-restore');
    await tool('找回文字草稿');assert.equal(await ev(el('#answer')+'.value'),'第二份思路');
    await click('.previous-answers summary');await click('.previous-answers button');
    if(!await see('#answer')) await tool('找回文字草稿');
    assert.equal(await ev(el('#answer')+'.value'),'第一份思路');
    await exit();assert.match(await body('.my-attempt'),/第一份思路/);
  });
  await scene('闭卷截图保存一条批注，揭开前无旧图、无答案',async()=>{
    await blind(true);await trace();const before=await reads();
    assert.equal(before.accepted,book);
    await attach();
    await click('.blind-note textarea');await b.type('先画数轴，沿环检查方向。');await clean();
    await shot('12-picture');await save();await wait('document.querySelector("#mask-status").textContent.includes("已保存")');
    await clean();assert.equal(await count('.blind-note img'),0);await shot('13-saved');
    const after=await reads();assert.equal(before.accepted,after.accepted);assert.ok(after.log.startsWith(before.log));
    const event=JSON.parse(after.log.slice(before.log.length).trim());
    assert.equal(event.t,'comment');assert.equal(event.unit,'Q-e1');assert.ok(!event.ask);
    assert.match(event.text,/images\/IMG-.*\.png/);assert.match(event.text,/先画数轴/);
    const calls=await ev('calls');assert.deepEqual(calls.map(x=>x[0]),['/api/image','/api/comment']);
    assert.equal(calls[1][1].ask,false);
    await next();await click('.blind-nav button','上一题');await clean();await exit();
    await wait('document.querySelector("#side .com img")?.naturalWidth===500');
    assert.equal(await count('#side .com'),1);
    assert.ok(await see(p('Q-e1/解答')+' > .in'));
    await ev('scrollTo(0,0)');await sleep(300);await shot('14-check');
    await click('.mask-toggle');await clean();await tool('加批注');assert.equal(await count('.blind-note img'),0);
    assert.equal(await ev(el('.blind-note textarea')+'.value'),'');
    await b.type('上次的笔记');await save();await wait('!document.querySelector(".blind-note")');
    assert.equal(JSON.parse((await reads()).log.slice(after.log.length)).unit,'Q-e1');
    await clean();
  });
  for (const [action,how] of [['切题','paste'],['取消','pick'],['退出','drop'],['换文件','paste']]) {
    await scene('上传迟到不写批注 · '+action,async()=>{
      await blind(); const doc=await ev('({log:'+D+'.log,id:'+S+'.id})');
      const original=await reads(doc);await trace('/api/image');
      await attach(how);await save();
      assert.deepEqual(await ev('calls.map(x=>x[0])'),['/api/image']);
      await wait('!!window.late');
      if(action==='切题') {await next();await click('.blind-nav button','上一题');await tool('加批注');}
      if(action==='取消') {await cancel();await tool('贴作答图');}
      if(action==='退出') await exit();
      let destination;
      if(action==='换文件') {
        const id=new URL(b.url).searchParams.get('f');
        await ev('__mdnote.open('+q(id)+')');assert.equal(await ev(S+'.id'),id);
        destination=await reads();
      }
      await ev('late()');await wait('!!window.returned');await sleep(280);
      assert.deepEqual(await ev('calls.map(x=>x[0])'),action==='换文件'?['/api/image','/api/begin']:['/api/image']);
      assert.deepEqual(await reads(doc),original);
      if(destination) assert.deepEqual(await reads(),destination);
      assert.ok(!await see('#tray'));assert.equal(await count('.blind-note img'),0);
      assert.equal(await ev(D+'.comments.length'),0);
    });
  }
  await scene('提交响应迟到不污染新题、重复保存只提交一次',async()=>{
    await blind();const before=await reads();await trace('/api/comment');
    await tool('加批注');await b.type('上次的笔记');
    await ev('(()=>{const x=document.querySelector(".blind-note .main");x.click();x.click()})()');
    await wait('!!window.late');await next();await tool('加批注');await b.type('新题还没写完');
    await ev('late()');await sleep(250);await clean();
    assert.equal(await ev(el('.blind-note textarea')+'.value'),'新题还没写完');
    assert.equal(JSON.parse((await reads()).log.slice(before.log.length)).unit,example);
    await cancel();await exit();
  });
  await scene('技术详情按需查看、编号跨入口对应、关闭后继续拦截',async()=>{
    const issue=await ev(D+'.structure'), ids=issue.diagnostics.map(d=>d.issue_id);
    assert.deepEqual(ids,['001','002','003']);
    const api=(await b.api('/api/doc?f='+await ev(S+'.id'))).doc.structure;
    assert.equal(api.snapshot,issue.snapshot);assert.deepEqual(api.diagnostics,issue.diagnostics);
    for (const flags of [[],['--round-two']]) {
      let output;
      try { b.cli(['check',...flags,file]); } catch (e) {assert.equal(e.status,1);output=e.stdout;}
      assert.deepEqual(output.split('\n').filter(x=>x.startsWith('问题 ')),api.diagnostics.map(d=>
        `问题 ${d.issue_id} · ${d.code} · ${d.affected_ids.join('、')} · 快照 ${api.snapshot} · [${d.range.join(',')}) · 第 ${d.line} 行：${d.message}`));
    }
    const warning=await body('.read-warning');
    assert.match(warning,/问题 001/);assert.doesNotMatch(warning,/第 .*行|DANGLING|RELATION/);
    assert.match(await body(p(example)+' > .hd'),/001/);await shot('15-issues');
    await click('.read-warning summary');
    await ev('Object.defineProperty(navigator,"clipboard",{value:{writeText:async text=>{window.copied=text}}})');
    await click('.read-warning button','复制排查清单');
    const copy=await ev('window.copied');
    assert.ok(copy.includes(file));assert.ok(copy.includes(issue.snapshot));
    for(const d of issue.diagnostics) {
      const row=copy.split('\n').find(x=>x.includes('问题 '+d.issue_id));
      for(const token of [d.code,'第 '+d.line+' 行','['+d.range.join(',')+')',...d.affected_ids]) assert.ok(row.includes(token));
    }
    await sleep(100); await shot('16-details');await click('.read-warning summary');
    await click('a[data-href="#APP-a9"]');assert.match(await body('#toast'),/找不到/);
    await refresh();assert.deepEqual(await ev(D+'.structure.diagnostics'),issue.diagnostics);
    await blind(true);await next();assert.match(await body('.stem'),/问题 003/);
    assert.doesNotMatch(await body('body'),/through 6/);await clean();await shot('17-blocked');
  },book.replace('Start at 3','[甲](#APP-a9) [乙](#APP-a9) Start at 3').replace('主知识点：A1-02','主知识点: A1-02'));
  const visible=[
    '$x<y$ and $z>0$', '$0<x<1$ and $y>0$', '$x < y$ and $z > 0$',
    '$$a<b \\quad\\text{and}\\quad c>d$$', '$$\na<b, c>d\n$$',
    '`a<b` 和 `c>0`', '``a<b ` c>0``', '价格 \\$5，满足 $a<b$ 且 $c>0$',
    '```js\nif (a<b && c>0)\n```', '~~~\nif (a<b && c>0)\n~~~'
  ];
  const hidden=[
    '设 x 满足 <span class="a">正数</span>', '题干 <!-- 隐藏答案 -->', '<br>',
    '<div\n class="x">例</div>', '满足 $a<b <div>答案</div>', '$x < y <b>答案</b>',
    '$a<b$ <b>额外说明</b> $c>d$', '解答：1', '`Solution: 2`', '$解答：3$',
    '~~~\n我的做法\n~~~', '提示：先代入', '$x$\n\nLösung: 4', '写出 A1-01',
    '主知识点: A1-01', '[参考](https://example.com)', '![题图](other/x.png)',
    '`[参考](https://example.com)`', '$a<b$ [参考](other) $c>d$'
  ];
  await scene('闭卷公式和代码保留，答案、关系、链接与正文标签继续拦截',async()=>{
    await blind();
    const hits=await ev('[...document.querySelectorAll("#safe-hits button")].map(b=>b.textContent)');
    const missed=[...visible,...hidden].filter((_,i)=>hits.includes('第 '+(i+1)+' 题')!==(i<visible.length));
    console.log('闭卷对照',visible.length,'项放行，',hidden.length,'项拦截，差异',JSON.stringify(missed));
    assert.deepEqual(missed,[]);
    assert.ok(await see('.stem .tex')); await clean();
    await click('#safe-hits button','第 9 题');
    assert.match(await body('.stem'),/a<b && c>0/);
    await next(); await next(); assert.match(await body('.stem'),/已遮住/);
  },book.split('##### A1-01e1')[0]+[...visible,...hidden].map((s,i)=>
    '##### A1-01e'+(i+1)+' Case\n\nTest '+(i+1)+'\n\n'+s+'\n\n').join(''));
  assert.deepEqual(b.errs,[]);
  console.log('阅读补正 '+num+' 项，失败 '+fail+'，跳过 0');
  if(fail) process.exitCode=1;
} finally { await b.end(); }
