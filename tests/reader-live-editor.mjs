/* 单窗编辑。只用自编稿和浏览器内构造的图片，不接触系统剪贴板。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot, sleep, HERE} from './browser.mjs';
const fixture=name=>fs.readFileSync(HERE+'/fixtures/round2/'+name+'.md','utf8');
const book=fixture('complete'), P='A1-01', Q='A1-01e1', U='Q-e2';
const b=await boot({sheet:book,shots:process.argv[2]});
const {ev,click,key,send,shot}=b, q=JSON.stringify, signal='__mdnote.S', D=signal+'.doc';
const el=s=>'document.querySelector('+q(s)+')', see=s=>ev('!!'+el(s)+'?.getClientRects().length');
const root=el('.live-editor'), view=root+'.editor.view', body='.live-editor .cm-content';
const value=()=>ev(view+'.state.doc.toString()');
const set=async pos=>{await ev(view+'.dispatch({selection:{anchor:'+pos+'},scrollIntoView:true})');await sleep(100);};
const change=async(from,to,insert)=>{await ev(view+'.dispatch({changes:'+q({from,to,insert})+'})');await sleep(100);};
const hd=k=>'[data-k="'+k+'"] > .hd .m-edit';
const fail=message=>{throw Error(message);};
const wait=async exp=>{
  for(let i=0;i<80;i++){if(await ev(exp))return;await sleep(55);}
  fail('等待超时 '+exp+' '+b.errs.join(' '));
};
const photo=async name=>{
  await ev(root+'.scrollIntoView({block:"center"})');
  await b.move(20,25); await sleep(350); await shot(name);
};
let file,n=0,failed=0;
const read=()=>fs.readFileSync(file,'utf8');
const template=[
  '取向右为正，记下每一步的位移。','',
  '- **起点** 为 $s$，向右移动 $d$ 格。',
  '- *反向* 移动时，$d<0$。先确定符号，再代入。',
  '- 若只问位移，使用 `d`，不必再加起点。','',
  '$$','x_{\\mathrm{end}} = s + \\sum_{i=1}^{n} d_i','$$','',
  '> 先统一方向，再检查终点是否落在范围内。','',
  '1. 检查 [方向表](#APP-a1)。','2. 划掉 ~~路程~~，只看净位移。'
].join('\n');
const table=['| 方向 | 有向位移 | 终点 |','| --- | ---: | ---: |',
  '| 向右 | $+d$ | $s+d$ |','| 向左 | $-d$ | $s-d$ |','| 限定范围 | $a\\mid b$ | $s$ |'].join('\n');
const withPoint=text=>book.replace(/> - 位移[^]*?(?=\n\n##### A1-01e1)/,()=>text);
const getImage=()=>ev(`(async()=>{
  const canvas=document.createElement('canvas'),g=canvas.getContext('2d');
  canvas.width=740;canvas.height=192;
  g.fillStyle='#eff6fa';g.fillRect(0,0,740,192);
  g.strokeStyle='#366283';g.lineWidth=3;
  g.beginPath();g.moveTo(50,97);g.lineTo(690,97);
  g.font='24px sans-serif';g.fillStyle='#254967';
  for(let i=0;i<7;i++){const x=85+95*i;g.moveTo(x,88);g.lineTo(x,106);g.fillText(i,x-6,139);}
  g.stroke();g.strokeStyle='#098571';g.beginPath();g.moveTo(180,70);g.lineTo(465,70);
  g.lineTo(446,56);g.moveTo(465,70);g.lineTo(446,84);g.stroke();g.fillText('d = +3',285,49);
  const r=await fetch('/api/image?f='+__mdnote.S.id,{method:'POST',headers:{'X-Mdnote-Token':document.querySelector('meta[name=mdnote-token]').content,
    'Content-Type':'application/octet-stream'},body:await new Promise(r=>canvas.toBlob(r))});
  return (await r.json()).path;
})()`);
async function scene(name,source,fn,dark=false){
  n++;
  try {
    await b.dark(dark);
    file=b.course+'/练习-'+n+'.md';
    fs.writeFileSync(file,source);
    await b.go(b.cli(['open','--no-browser',file]).trim());
    await wait('!!window.__mdnote?.S.doc');
    if(source.includes('cheatsheet-v2'))assert.ok(await ev(D+'.structure.valid'),JSON.stringify(await ev(D+'.structure.diagnostics')));
    const expected=await fn(source);
    assert.equal(read(),expected??source,'磁盘逐字节');
    console.log('通过',name);
  }catch(e){
    failed++;console.error('失败',name,e.stack.slice(0,530));
    await ev(`document.querySelector('.live-cancel')?.click();document.querySelector('.live-discard')?.click()`);
  }
}
async function start(k=P){
  await click('#bar .edb');
  await click(hd(k));
  assert.ok(await see(body),'在卡片内应能看到 CodeMirror 6');
  assert.ok(!await see('#maintain') && !await see('.live-editor textarea'));
  assert.equal(await ev(root+'.closest(".pt").dataset.k'),k);
}
async function cancel(){
  await click('.live-cancel');
  if(await see('.live-discard')) await click('.live-discard');
  assert.ok(!await see('.live-editor'));
}
const selection=(raw,word)=>{
  const i=raw.indexOf(word);
  assert.notEqual(i,-1);
  const start=[...raw.slice(0,i)].length;
  return {start,end:start+[...word].length};
};
try{
  await send('Network.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:1450,height:980,deviceScaleFactor:1.5,mobile:false});
  const image=await getImage();
  const visual=template+'\n\n'+table+'\n\n![位移图]('+image+')';
  const full=withPoint(visual);
  const first=template+'\n\n'+table;
  await scene('卡片内的文字、行内及多行公式、选区和源码开关',withPoint(first),async()=>{
    await start();
    assert.equal(await value(),first);
    for(const sel of ['strong','em','del','code','.live-link','.live-bullet','.live-quote','.katex','.katex-display'])
      assert.ok(await see('.cm-content '+sel),sel);
    assert.ok(!(await ev(el(body)+'.innerText')).includes('#APP-a1'));
    assert.ok(await ev(el('.cm-content strong')+'.getBoundingClientRect().height<38'));
    await set(first.indexOf('若只问'));
    await photo('01-light');
    await set(first.indexOf('$s$')+1);
    assert.match(await ev(el('.cm-activeLine')+'.innerText'),/\$s\$/);
    await set(first.indexOf('x_{')+3);
    assert.ok(!await see('.cm-content .katex-display'));
    assert.match(await ev(el(body)+'.innerText'),/\\sum/);
    await ev(view+'.dispatch({selection:{anchor:0,head:'+first.length+'}})');
    assert.ok(!await see('.cm-content .katex') && !await see('.cm-content table'));
    await set(0);
    assert.ok(await see('.cm-content .katex-display'));
    await click('.live-mode');
    assert.ok(!await see('.cm-content .katex') && !await see('.cm-content table'));
    assert.equal(await value(),first);
    await click('.live-mode');
    assert.ok(await see('.cm-content .katex'));
    await cancel();
  });
  await scene('暗色、代码块、坏公式容错、无远程图片请求',withPoint(template+'\n\n~~~txt\n$keep$\n~~~\n\n$\\badcommand{2}$\n\n![远端](https://example.org/no.png)'),async()=>{
    await start();
    assert.ok(await see('.cm-content .live-code'));
    assert.match(await ev(el(body)+'.innerText'),/\$keep\$/);
    assert.ok(await see('.cm-content .live-bad'));
    assert.ok(!await see('.cm-content img:not(.cm-widgetBuffer)'));
    assert.doesNotMatch(await ev(el(body)+'.innerText'),/~~~txt/);
    await click('.live-code pre');
    assert.match(await ev(el(body)+'.innerText'),/~~~txt/);
    await change(template.length,(await value()).length,'');
    await set(template.indexOf('先确定'));
    await photo('02-dark');
    await cancel();
  },true);
  await scene('表格、图片点入显源码，离开恢复',withPoint('从标尺读数，先判断方向。\n\n'+table+'\n\n![位移图]('+image+')\n\n'+template),async()=>{
    await start();
    const raw=await value();
    await wait('document.querySelector(".live-editor .live-image img")?.naturalWidth>0');
    assert.ok(await see('.live-editor table .katex'));
    await photo('03-table');
    await click('.live-editor table tbody td');
    assert.ok(!await see('.live-editor table'));
    assert.match(await ev(el(body)+'.innerText'),/\\mid/);
    await set(0);
    await click('.live-editor .live-image img');
    assert.ok(!await see('.live-editor .live-image img'));
    assert.match(await ev(el('.cm-activeLine')+'.innerText'),/images\//);
    await set(0);assert.ok(await see('.live-editor .live-image img'));
    await click('.live-editor .katex-display');
    assert.ok(!await see('.live-editor .katex-display'));
    assert.equal(await value(),raw);
    await cancel();
  });
  const compound='🧭 '+visual;
  await scene('附录引用列表里的表格和公式也能原位读，点入保留每行的引用符',book,async()=>{
    await click('[data-special=appendix]');
    const k=await ev(D+'.structure.by_id["APP-a1"]');
    await start(k);
    const raw=await value();
    assert.match(raw,/>   \| Right/);
    assert.ok(await see('.cm-content table .katex'));
    await click('.cm-content table tbody td');
    assert.match(await ev(el(body)+'.innerText'),/>   \| Right/);
    await set(0);assert.equal(await value(),raw);
    await cancel();
  });
  const raw=book.replace(/On a ring labelled 0 through 6[^\n]+/,()=>compound);
  await scene('只改一词，BOM、CRLF、关系尾行、公式、图片、批注及收录位置完整','\uFEFF'+raw.replaceAll('\n','\r\n'),async src=>{
    const f=await ev(signal+'.id'),p=await ev(D+'.parts.find(p=>p.key==="Q-e2")');
    const comment=await b.api('/api/comment',{f,unit:U,base:p.hash,text:'回看这个条件',...selection(p.raw,'先统一方向')});
    assert.ok(comment.ok,comment.error);
    const quote='$d<0$';
    const chosen=await b.api('/api/v2/collect',{f,stamp:comment.doc.stamp,rev:comment.doc.rev,choice:'must',
      target:{kind:'span',owner:U,quote,...selection(p.raw,quote)}});
    assert.ok(chosen.ok,chosen.error);
    await ev('__mdnote.refresh()');
    await click('[data-special=combined]');
    await start(U);
    assert.equal(await value(),compound);
    const i=compound.indexOf('取向右');
    await change(i,i+1,'约定');
    await click('.live-save');
    await wait('!document.querySelector(".live-editor")');
    const want=src.replace('取向右','约定向右');
    assert.equal(read(),want);
    const doc=await ev(D),newRaw=doc.parts.find(p=>p.key===U).raw;
    const pos=doc.comments.find(c=>c.text==='回看这个条件').pos;
    assert.equal(pos.unit,U);assert.equal([...newRaw].slice(pos.s,pos.e).join(''),'先统一方向');
    const span=doc.collect.spans[0];
    assert.equal(span.quote,quote);assert.equal(span.stale,false);
    assert.equal([...newRaw].slice(span.start,span.end).join(''),quote);
    await key('z',4);await wait(signal+'.doc.undo_id!=='+q(doc.undo_id));
    assert.equal(read(),src);
  });
  await scene('组字期间不提交，失焦可复位，未保存时拦住翻页、关编辑和切卡',full,async()=>{
    await start();
    await ev(el(body)+'.dispatchEvent(new CompositionEvent("compositionstart",{bubbles:true}))');
    await b.type('向东');
    await key('Enter',4);
    assert.ok(await see(body));assert.match(await value(),/向东/);
    await ev(el(body)+'.dispatchEvent(new CompositionEvent("compositionend",{bubbles:true}))');
    await ev(el(body)+'.dispatchEvent(new CompositionEvent("compositionstart",{bubbles:true}));window.dispatchEvent(new Event("blur"))');
    assert.equal(await ev(signal+'.ime'),false);
    await key('Escape');
    assert.ok(await see('.live-discard'));
    await click('.block-nav .next');await click('#bar .edb');await click(hd(Q));
    assert.equal(await ev('document.querySelectorAll(".live-editor").length'),1);
    assert.equal(await ev(root+'.closest(".pt").dataset.k'),P);
    assert.match(await value(),/向东/);
    await ev(el(body)+'.dispatchEvent(new CompositionEvent("compositionstart",{bubbles:true}))');
    await cancel();assert.equal(await ev(signal+'.ime'),false);
    await click('#bar .edb');await click('#collect-toggle');
    assert.ok(await see('#collect-tools'));await click('#collect-toggle');
    await click('[data-k="A1-01"] .split-open');assert.ok(await see('.split-view'));
  });
  await scene('离线重试复用操作编号，写入只发生一次',full,async src=>{
    await start();await change(0,1,'向');
    await ev(`window.ops=[];window.fetch=(send=>async(u,o)=>{
      if(u!=='/api/v2/maintain')return send(u,o);
      ops.push(JSON.parse(o.body).operation_id);
      const r=await send(u,o);
      if(ops.length===1)throw Error('offline');return r;
    })(fetch)`);
    await click('.live-save');await wait('document.querySelector(".live-error")?.innerText.includes("重试")');
    assert.match(await value(),/^向/);
    await click('.live-save');await wait('!document.querySelector(".live-editor")');
    const ids=await ev('ops');assert.ok(ids[0]&&ids.length===2&&ids[0]===ids[1]);
    return src.replace('取向右','向向右');
  });
  await scene('外部修改与过期保存，用户输入保留',full,async src=>{
    await start();await change(0,1,'新的');
    const changed=src.replace('取向右','规定向右');
    fs.writeFileSync(file,changed);
    await click('.live-save');await wait('document.querySelector(".live-error")?.innerText.includes("保留")');
    assert.match(await value(),/^新的/);
    assert.equal(read(),changed);
    assert.equal(b.errs.length,1);
    assert.match(b.errs[0],/409 .*\/api\/v2\/maintain/);b.errs.shift();
    await cancel();return changed;
  });
  await scene('在光标处粘贴图片，撤销留在编辑器内，取消无写入',full,async()=>{
    await start();await set(3);await b.paste();
    await wait(view+'.state.doc.toString().slice(3,30).includes("images/")');
    assert.equal((await value()).split('images/').length,3);
    await key('z',4);assert.equal(await value(),visual);
    await cancel();
  });
  await scene('多次退出清除实例，收起再打开仍能编辑',full,async()=>{
    await start();
    for(let i=0;i<3;i++){
      await ev('window.last='+view+';true');
      await key('Escape');
      assert.ok(!await see('.live-editor'));
      assert.ok(await ev('last.destroyed && !last.dom.isConnected'));
      await click(hd(P));
      await wait('!!document.querySelector(".live-editor .cm-content")');
    }
    await cancel();
    assert.equal(await ev(signal+'.ime'),false);
  });
  await scene('浏览器实际组字事件、提交和撤销，编辑时的外部刷新不顶掉草稿',full,async src=>{
    await start();
    await send('Input.imeSetComposition',{text:'tong',selectionStart:4,selectionEnd:4});
    await wait(signal+'.ime');
    await key('Enter',4);
    assert.ok(await see(body));assert.equal(read(),src);
    await send('Input.insertText',{text:'同'});
    await wait('!'+signal+'.ime');
    assert.equal(await value(),'同'+visual);
    await ev('__mdnote.refresh()');
    assert.equal(await value(),'同'+visual);
    await key('Enter',4);
    await wait('!document.querySelector(".live-editor")');
    assert.equal(read(),src.replace('取向右','同取向右'));
    await key('z',4);await sleep(250);
  });
  await scene('上传期间改字保留，取消后迟到的图片不落到下一张卡',full,async()=>{
    await start();
    await ev(`window.fetch=(send=>async(u,o)=>{
      const r=await send(u,o);
      if(u.startsWith('/api/image?'))await new Promise(ok=>window.release=ok);
      return r;
    })(fetch)`);
    await set(1); await b.paste();await wait('!!window.release');
    await b.type('甲');await ev('release();window.release=null');
    await wait(view+'.state.doc.toString().startsWith("取甲\\n![](images/")');
    await b.paste();await wait('!!window.release');
    await cancel();
    await click(hd(Q));await wait('!!document.querySelector(".cm-content")');
    const before=await value();
    await ev('release()');await sleep(200);
    assert.equal(await value(),before);await cancel();
  });
  await scene('退出原位编辑后可划词批注、闭卷与导出，打印仅有已保存的内容',full,async()=>{
    await start();await change(0,0,'未保存');
    try{
      await send('Emulation.setEmulatedMedia',{media:'print'});
      assert.ok(!await see('.live-editor') && await see('[data-k="A1-01"] > .in > .bd'));
      assert.ok(!await ev('document.body.innerText.includes("未保存")'));
    }finally{await send('Emulation.setEmulatedMedia',{media:''});}
    await cancel();await click('#bar .edb');
    await b.select('[data-k="A1-01"] > .in > .bd','向右为正');
    await click('#pop button','批注');await b.type('再看方向');await key('Enter',4);
    await wait(D+'.comments.some(c=>c.text==="再看方向" && c.pos.unit==="A1-01" && c.anchor.quote==="向右为正")');
    await click('#bar button','更多');await click('.menu button','启用二轮');
    await wait('!!document.querySelector("#toc .mask-toggle")');await click('#toc .mask-toggle');
    await wait(signal+'.masked');
    assert.ok(!await see('.live-editor'));
    assert.doesNotMatch(await ev('document.body.innerText'),/再看方向|统一正方向|主知识点|未保存/);
    await click('#bar button','揭开并核对');await wait('!'+signal+'.masked');
    await click('#bar button','更多'); await click('.menu button','导出');assert.ok(await see('.menu.form'));
  });
  await scene('旧稿标题、空白与代码里的公式按原文保留',fixture('plain'),async()=>{
    await click('#bar .edb');await click('.pt>.hd .tools button.e','编辑');
    const start=await value(),draft=start+'\n\n段尾空格  \n\n`$keep$` 与 $s$';
    await b.editText(draft); await set(draft.indexOf('段尾'));
    assert.ok(await see('.live-heading')&&await see('.live-editor code'));
    assert.equal(await ev(el('.live-editor code')+'.textContent'),'$keep$');
    assert.equal(await value(),draft);await click('.live-cancel');
  });
  for(const name of ['plain','legacy'])await scene(name+' 草稿重开、单窗、撤销',fixture(name),async()=>{
    await click('#bar .edb');
    await click('.pt>.hd .tools button.e','编辑');
    assert.ok(await see(body) && !await see('.ed .pv'));
    await set((await value()).length);await b.type('单窗草稿');
    await sleep(600);await b.go(b.cli(['open','--no-browser',file]).trim());
    await wait('!!document.querySelector(".live-editor .cm-content")');
    assert.match(await value(),/单窗草稿/);
    await click('.live-cancel');
  });
  await scene('静态包加载失败时纯文本仍可保存',full,async src=>{
    await send('Network.setBlockedURLs',{urls:['*/static/codemirror/*']});
    try{
      await b.go(b.cli(['open','--no-browser',file]).trim());
      await click('#bar .edb');await click(hd(P));
      await wait('!!document.querySelector(".live-editor textarea")?.offsetHeight');
      assert.equal(await ev(el('.live-editor textarea')+'.value'),visual);
      assert.ok(await ev('document.activeElement==='+el('.live-editor textarea')));
      await b.type('代写');
      await click('.live-save');await wait('!document.querySelector(".live-editor")');
      assert.ok(b.errs.every(s=>s.includes('/codemirror/')),JSON.stringify(b.errs));b.errs.length=0;
      return src.replace('取向右','代写取向右');
    }finally{await send('Network.setBlockedURLs',{urls:[]});}
  });
  assert.deepEqual(b.errs,[]);
  assert.deepEqual(b.reqs.filter(u=>/^https?:/.test(u)&&new URL(u).origin!==new URL(b.url).origin),[]);
  console.log('单窗专项',n,'组，失败',failed,'页面异常与外部请求 0');
  if(failed)process.exitCode=1;
}finally{await b.end();}
