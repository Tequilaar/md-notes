/* 只用隔离自编稿。支持 node tests/reader-m10.mjs [截图目录]。 */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {boot,sleep,HERE} from './browser.mjs';
const fixture=name=>fs.readFileSync(HERE+'/fixtures/round2/'+name+'.md','utf8');
const book=fixture('complete'), Q='A1-01e1', Q2='A1-01e2', P='A1-01', A=Q+'/解答';
const stem='Start at 3 and move two places left. Where do you stop?';
const image='![手写图](images/demo.png)';
const table='| 起点 | 终点 |\n| --- | --- |\n| 位置 | $3-2=1$ |';
const rich=book.replace(stem,'🧭 '+stem+'\n\n'+table+'\n\n###### 我的做法\n\n'+image);
const extra=book.replace('#### A1-02 往返','##### A1-m2 倒推起点\n\n用终点减去位移。\n\n#### A1-02 往返');
const b=await boot({sheet:book,shots:process.argv[2]});
const {ev,click,key,shot}=b, S='__mdnote.S', D=S+'.doc', q=JSON.stringify;
const el=s=>'document.querySelector('+q(s)+')', see=s=>ev('!!'+el(s)+'?.getClientRects().length');
const body=s=>ev(el(s)+'.innerText'), count=s=>ev('document.querySelectorAll('+q(s)+').length');
const pt=k=>'.pt[data-k="'+k+'"]', tools=k=>pt(k)+' > .hd .tools', bd=k=>pt(k)+' > .in > .bd';
const edit=k=>click(tools(k)+' .m-edit'), submit='#maintain .m-save', panel='#maintain', info='#maintain .m-error';
const field=name=>'#maintain [name="'+name+'"]', value=name=>ev(el(field(name))+'.value');
const fill=(name,v)=>ev(`(()=>{const t=${el(field(name))};t.value=${q(v)};t.dispatchEvent(new Event('input',{bubbles:true}));t.dispatchEvent(new Event('change',{bubbles:true}))})()`);
const refresh=()=>ev('__mdnote.refresh()');
const undo=async source=>{
  await click('#toast [data-u] button','撤销');
  assert.equal(read(),source,'撤销逐字节还原');
};
const save=async()=>{
  await click(submit);
  await wait('!document.querySelector("#maintain .m-save")?.disabled');
  if(await see(panel)) throw Error('提交未关闭 '+await body(info));
};
const cancel=()=>click('#maintain .m-cancel');
const wait=async exp=>{
  for(let i=0;i<60;i++){if(await ev(exp))return;await sleep(60);}
  throw Error('等待 '+exp);
};
let file,n=0,failed=0;
const read=()=>fs.readFileSync(file,'utf8');
const log=()=>{const p=file.replace(/\.md$/,'.批注.jsonl');return fs.existsSync(p)?fs.readFileSync(p):null;};
const keyOf=id=>ev(D+'.structure.by_id['+q(id)+']');
async function scene(name,fn,source=book,dark=false){
  n++;
  try {
    await b.dark(dark);
    file=b.course+'/练习-'+n+'.md';
    fs.writeFileSync(file,source);
    await b.go(b.cli(['open','--no-browser',file]).trim());
    await wait('!!window.__mdnote?.S.doc');
    if(source.includes('cheatsheet-v2')) assert.ok(await ev(D+'.structure.valid'),JSON.stringify(await ev(D+'.structure.diagnostics')));
    await fn();
    console.log('通过',name);
  }catch(e){
    failed++; console.error('失败',name,e.stack.slice(0,600));
    if(process.env.M10_DEBUG)await shot('failed-'+n);
  }
}
async function enable(){
  assert.ok(await see('#bar .edb'),'有编辑开关');
  assert.equal(await ev(S+'.edit'),false);
  await click('#bar .edb');
  assert.ok(await ev(S+'.edit'));
}
async function menu(k,name){
  await click(tools(k)+' .m-more');
  await click('.menu button',name);
  assert.ok(await see(panel));
}
async function select(k,word,through){
  await b.select(bd(k),word,through);
  assert.equal((await ev(S+'.sel'))?.unit,k);
}
async function ime(sel,meta=true){
  for(const opts of [{isComposing:true},{keyCode:229}])
    await ev(el(sel)+'.dispatchEvent(new KeyboardEvent("keydown",'+q({key:'Enter',bubbles:true,metaKey:meta,cancelable:true,...opts})+'))');
  await sleep(220);
}
async function note(unit,quote,text='保留这条批注'){
  const f=await ev(S+'.id'),p=await ev(D+'.parts.find(p=>p.key==='+q(unit)+')');
  const i=p.raw.indexOf(quote);
  assert.notEqual(i,-1);
  const start=[...p.raw.slice(0,i)].length;
  const r=await b.api('/api/comment',{f,unit,start,end:start+[...quote].length,text,base:p.hash});
  assert.ok(r.ok,r.error);
  const id=r.doc.comments.find(c=>c.text===text).id;
  const j=await b.api('/api/reply',{f,to:id,text:'图已核对'});
  assert.ok(j.ok,j.error);
  await refresh();
  return id;
}
const thread=id=>ev(D+'.comments.find(c=>c.id==='+q(id)+')');
const restored=async(id,k)=>{
  const c=await thread(id);
  assert.equal(c.pos.unit,k);
  assert.equal(c.replies[0].text,'图已核对');
};
try{
  await b.send('Emulation.setDeviceMetricsOverride',{width:1480,height:940,deviceScaleFactor:1,mobile:false});
  fs.mkdirSync(b.course+'/images');
  const png=await ev(`(()=>{const c=document.createElement("canvas");c.width=180;c.height=52;
    const g=c.getContext("2d");g.fillStyle="#edf5ff";g.fillRect(0,0,180,52);g.font="italic 22px serif";
    g.fillStyle="#22578b";g.fillText("s + d = 3 − 2",20,33);return c.toDataURL().split(",")[1]})()`);
  fs.writeFileSync(b.course+'/images/demo.png',Buffer.from(png,'base64'));
  await scene('默认只读，原文对照、预览、组字、取消和找回',async()=>{
    assert.ok(!await see(tools(Q)+' .e'));
    await select(Q,'move two');
    assert.doesNotMatch(await body('#pop'),/编辑|提炼/);
    await enable();
    const before=log();
    await select(Q,'move two');
    await click('#pop button','局部编辑');
    assert.equal(await body('#maintain mark'),'move two');
    await fill('replacement','move $2$');
    assert.ok(await see('.m-preview .katex') && await see('.m-preview table'));
    assert.equal(await count('.m-preview [data-s]'),0);
    await ime(field('replacement'));
    assert.ok(await see(panel));
    await shot('01-compare');
    await cancel();
    assert.equal(read(),rich);assert.deepEqual(log(),before);
    await click('#toast button','找回来');
    assert.equal(await value('replacement'),'move $2$');
    await cancel();
    await click('#bar .edb');assert.ok(!await see(tools(Q)+' .m-edit'));
  },rich);
  await scene('含公式的选区、表格单元格、图片预览，保存与撤销保留回复',async()=>{
    const id=await note(Q,'places left');
    await enable();
    await select(P,'起点为','一次移动后位置是');
    await click('#pop button','局部编辑');
    assert.ok((await value('replacement')).includes('$s$'));
    await cancel();
    await select(Q,'位置');
    await click('#pop button','局部编辑');
    await fill('replacement','终点坐标');
    await key('Enter',4);
    assert.equal(read(),rich.replace('位置 |','终点坐标 |'));
    await restored(id,Q);await undo(rich);
    await edit(Q+'/我的做法');
    assert.equal(await b.buffer(),image);
    await b.editText('说明\n'+image);
    await wait('document.querySelector(".live-image img")?.naturalWidth>0');
    await click('.live-cancel');await click('.live-discard');
  },rich);
  await scene('另一窗口改文，拒绝旧版本并留下输入与最新原文',async()=>{
    await enable();await edit(Q);
    await b.editText('Start at 8. Move two places left.');
    const newer=book.replace('Start at 3','Start at 7');
    fs.writeFileSync(file,newer);
    await click('.live-save');
    await wait('document.querySelector(".live-error")?.textContent.includes("Start at 7")');
    await click('.live-error summary');
    const conflict='Failed to load resource: the server responded with a status of 409 (Conflict) http://127.0.0.1:'+b.port+'/api/v2/maintain';
    assert.deepEqual(b.errs,[conflict],'只允许本场景主动触发的一次过期写入拒绝');
    b.errs.shift();
    assert.match(await body('.live-error'),/Start at 7/);
    assert.match(await b.buffer(),/Start at 8/);
    assert.equal(read(),newer);await shot('06-conflict');await click('.live-cancel');await click('.live-discard');
  },book,true);
  await scene('去掉中间的重复公式，批注不跟末条走',async()=>{
    const src=fixture('repeated'),id=await note(P,'$g(t)=t+123$');
    await enable();await edit(P);
    const old=await b.buffer();
    await b.editText(old.replace(/^> - 乙.*\n/m,''));
    await click('.live-save');
    await wait('!document.querySelector(".live-editor")');
    assert.equal(read(),src.replace(/^> - 乙.*\n/m,''));
    assert.ok(['unsure','deleted'].includes((await thread(id)).pos.st));
    await undo(src);await restored(id,P);
  },fixture('repeated'));
  await scene('解答选区提炼、精简、应答丢失重试、复用和逐次撤销',async()=>{
    await enable();await click(pt(A)+' > .hd .fold');
    await b.select(bd(A)+' .tex','2');
    await click('#pop button','提炼方法');
    assert.equal(await value('body'),'2');
    await cancel();
    await b.select(bd(A)+' .tex','3','1');
    await click('#pop button','提炼方法');
    assert.equal(await value('body'),'$3-2=1$');
    assert.ok(await see('.m-preview .katex'));
    await fill('title','由起点和位移求终点');
    await fill('body','设起点为 $s$，向右为正。向左移动 $a$ 时，终点为 $t=s+(-a)=s-a$。');
    assert.ok(await see('.m-preview .katex'));
    await click(field('simplify'));await fill('new_answer','We stop at $1$.');
    await shot('02-extract');
    await ev(`(()=>{const send=window.fetch;window.sentIds=[];
      window.fetch=async(path,opt)=>{
        if(path!=='/api/v2/maintain')return send(path,opt);
        sentIds.push(JSON.parse(opt.body).operation_id);
        const r=await send(path,opt);
        if(sentIds.length===1){await r.text();throw Error('答复丢失')}
        return r;
      }})()`);
    await ev('document.querySelector(".m-save").click();document.querySelector(".m-save").click()');
    await wait('!!document.querySelector("#maintain .m-error")?.innerText');
    assert.ok(read().includes('We stop at'));
    await save();
    const ids=await ev('sentIds');
    assert.ok(ids[0]);assert.deepEqual(ids,[ids[0],ids[0]]);
    assert.equal(read().match(/##### A1-m2 /g)?.length,1);
    assert.ok((await body('#toast')).includes('A1-m2'));
    assert.equal(await count('[data-embed-for="'+Q+'"]'),2);
    const mid=read();
    await menu(Q2,'复用已有方法');
    for(const id of ['A1-m1','A1-m2'])await click(field('method')+'[value="'+id+'"]');
    await save();
    assert.equal(await count('[data-embed-for="'+Q2+'"]'),2);
    await undo(mid);
    assert.equal(await count('[data-embed-for="'+Q2+'"]'),0);
  });
  await scene('替换代表题，旧批注与回复隔离，引用改指和撤销',async()=>{
    const src=read(),id=await note(Q,'move two places left'),id2=await note(Q+'/我的做法',image,'手写图');
    await enable();await menu(Q,'替换代表题');
    assert.match(await body(panel),/2 条批注/);assert.match(await body(panel),/1 张/);
    assert.ok(await ev(el(submit)+'.disabled'));
    await fill('title','Backwards from the endpoint');
    await fill('stem','You move two places left and stop at 1. Where did you start?');
    await fill('answer','The starting position is $1+2=3$.');
    await click(field('redirect'));await shot('03-replace');
    await save();
    assert.ok(read().includes('#A1-01e3)') && !read().includes('我的做法'));
    for(const k of [id,id2])assert.equal((await thread(k)).pos.unit,null);
    assert.ok(await see(pt('A1-01e3')));
    await shot('04-isolated');
    await undo(src);await restored(id,Q);await restored(id2,Q+'/我的做法');
  },rich.replace('往返\n\n','往返\n\n[重看例题](#A1-01e1)\n\n'));
  await scene('同点合并，只保留一题，旧题手写图与回复可还原',async()=>{
    const id=await note(Q,'move two places left');
    await enable();await menu(Q2,'合并代表题');
    assert.equal(await value('drop'),Q);
    await fill('stem',stem);
    await save();assert.ok(!read().includes('##### '+Q+' '));
    assert.ok(read().includes('##### '+Q2+' '));
    assert.equal((await thread(id)).pos.unit,null);
    await undo(rich);await restored(id,Q);
  },rich);
  await scene('删除共享方法，默认拒绝、改引、移除引用分别撤销',async()=>{
    await enable();
    const k=await keyOf('A1-m1');
    await menu(k,'删除');
    assert.equal(await count('.m-refs button'),4);
    assert.ok(await ev(el(submit)+'.disabled'));
    await click(field('mode')+'[value="retarget"]');
    await fill('other','A1-m2');await shot('05-references');
    await save();
    assert.ok(!read().includes('A1-m1'));assert.equal(read().match(/方法：A1-m2/g)?.length,4);
    await undo(extra);await menu(k,'删除');
    await click(field('mode')+'[value="unlink"]');await save();
    assert.ok(!read().includes('方法：') && !read().includes('A1-m1'));
    await undo(extra);
  },extra,true);
  await scene('综合题主知识点、文内硬链接附录禁止直接删',async()=>{
    await enable();await menu(P,'删除');
    assert.match(await body('.m-refs'),/Q-e1/);
    assert.ok(await ev(el(submit)+'.disabled'));await cancel();
    await click('a[data-href="#APP-a1"]');await click('#peek button','跳到原文');
    await menu(await keyOf('APP-a1'),'删除');
    assert.match(await body('.m-refs'),/A1-01/);
    assert.ok(await ev(el(submit)+'.disabled'));await cancel();
    assert.equal(read(),book);
  });
  await scene('并排回看时局部编辑、提炼方法与撤销后左右两栏不丢',async()=>{
    await enable();await click(pt(P)+' > .hd .split-open');
    const both=async()=>assert.ok(await see('.split-left '+pt(P))&&await see('.split-right '+pt(Q)));
    await both();await select(Q,'move two');
    await click('#pop button','局部编辑');await fill('replacement','move exactly two');
    await save();await both();const mid=read();assert.ok(mid.includes('move exactly two'));
    await menu(Q,'提炼通用方法');await fill('title','反向检查');await fill('body','由终点减去位移。');
    await save();await both();assert.equal(await count('.split-right .method-embed'),2);
    await undo(mid);await both();
  });
  await scene('AI 建议仍需审批，组字回车不批准，确认携带两份凭据',async()=>{
    b.cli(['suggest','--by','codex',file,Q,'--why','调整题干'],'<<<<<<< 原文\nmove two\n=======\nmove exactly two\n>>>>>>> 改成\n');
    await refresh();await wait(D+'.suggestions.length===1');
    await click('.card.sug .who');assert.ok(await see('.card.sug details.compare[open]'));
    await ime('.card.sug .who',false);assert.equal(read(),book);
    await ev(`(()=>{const orig=fetch;window.fetch=(path,opt)=>{
      if(path==='/api/decide')window.approved=JSON.parse(opt.body);return orig(path,opt);
    }})()`);
    await click('.card.sug button.approve');
    assert.ok(await ev('window.approved?.seen_base && approved.seen_diff_hash'));
    assert.equal(read(),book.replace('move two','move exactly two'));
    await click('#live button','撤销');assert.equal(read(),book);
  });
  await scene('共享方法与附录保留原文链接，不能清除硬链接',async()=>{
    await enable();
    await menu(await keyOf('A1-m1'),'删除');
    assert.equal(await count('.m-refs button'),5);
    assert.ok(!await see(field('mode')+'[value="unlink"]'));
    assert.ok(await ev(el(submit)+'.disabled'));
    await click('.m-refs button','A1-02 往返');
    assert.ok(!await see(panel));assert.ok(await see(pt('A1-02')));
    const src=read();
    await menu(Q2,'删除这一题');await save();
    assert.ok(!read().includes('##### '+Q2+' '));await undo(src);
  },extra.replace('往返\n\n','往返\n\n[方法](#A1-m1)\n\n'));
  await scene('综合题无解答，从题干提炼，保留主关联与归属',async()=>{
    await enable();await click('[data-special="combined"]');
    await menu('Q-e2','提炼通用方法');
    assert.equal(await value('point'),'A1-02');
    assert.equal(await count(field('simplify')),0);
    await fill('title','原路折返');await fill('body','往返两段位移之和为零。');
    await save();
    assert.match(read(),/主知识点：A1-02\n- 关联：B1-01\n- 方法：A1-m2/);
    assert.equal(await ev(D+'.structure.by_key["Q-e2"].answer_key'),null);
    await undo(book);
  });
  await scene('删除方法的 AI 建议仍显示完整差异和引用数',async()=>{
    await enable();
    const k=await keyOf('A1-m1');
    b.cli(['suggest','--by','codex',file,k,'--delete','--why','核对方法引用']);
    await refresh();await wait(D+'.suggestions.length===1');
    await click('.card.sug .who');
    assert.equal(await body('.card.sug details.compare .ref-count'),'被 4 处引用');
    await ime('.card.sug .who',false);assert.equal(read(),book);
  });
  for(const name of ['legacy','plain'])await scene(name+' 保留原编辑器',async()=>{
    await enable();assert.equal(await count('.m-more'),0);
    await click('.pt>.hd .tools button.e','编辑');assert.ok(await see('.ed .cm-content'));
    await click('.ed button','取消');assert.equal(read(),fixture(name));
  },fixture(name));
  assert.deepEqual(b.errs,[]);
  console.log('总计',n,'项，通过',n-failed,'失败',failed);
  if(failed)process.exitCode=1;
}finally{await b.end();}
