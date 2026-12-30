/* 首页与文中导览共用同一组练习。数据只存在本次导览里，没有文档编号、请求或草稿键。 */
import {h, btn, VERSION, R, composing} from './ui-base.js';
import {mount} from './ui-live.js';

const steps=[
  ['划词批注','给一句话加批注','在路线说明里划选几个字，点「批注」。也可以直接点标黄的短语。'],
  ['原位编辑','在原文里改一句话','点「编辑」，试着把光标移到公式那一行。移开后就能看到排版效果。'],
  ['AI 建议','看清改动，再决定','这里有一条模拟建议。对照两行文字，试试接受或退回。'],
  ['复习收录','挑出想带走的内容','先想一想答案，再打开解答。试试给这张例题卡做个收录标记。']
];

function brand() {
  return h('div.guide-brand',{},h('span.guide-icon',{'aria-hidden':'true'},h('i')),
    'MD 批注',h('span.guide-version',{},VERSION));
}

// 一幅随字号与明暗主题变化的线路图。使用示例内的图形，不加载文件或网络图片。
function route() {
  return h('div.guide-map',{role:'img','aria-label':'书店向东三公里到石桥，再折返一公里到码头',html:`
    <svg viewBox="0 0 510 155" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
      <path d="M402 -12C381 29 480 36 469 78S371 120 359 170" stroke="var(--river)" stroke-width="46"/>
      <path d="M403 -10C383 29 482 36 471 78S373 120 361 170" stroke="var(--water)" stroke-width="2" stroke-dasharray="7 7"/>
      <path d="M0 137L161 98L234 167M310 -2L270 42L172 -6M109 159L99 115M0 37L119 4L161 98M263 155L306 96L392 82"
        stroke="var(--roads)" stroke-width="5"/>
      <g fill="#add8ba" stroke="#679e81" stroke-width="1.5" stroke-linejoin="round">
        <path d="M118 131v-9h-8l8 -16 8 16h-8M138 131v-7h-6l6 -13 7 13h-7M335 45v-8h-7l7 -16 8 16h-8M354 46v-6h-6l6 -12 6 12h-6"/>
      </g>
      <g stroke="#386ebc" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M69 68H447M250 62l8 6 -8 6"/>
        <path d="M47 57V34h40v23z" fill="#fffffc" stroke-width="2"/>
        <path d="M42 35l8 -11h34l8 11q-5 8 -10 0q-5 8 -10 0q-5 8 -10 0q-5 8 -10 0q-5 8 -10 0zM54 57V44h10v13M72 44h9v7h-9z"
          fill="#fbce74" stroke-width="2"/>
        <path d="M417 56h9q6 -17 22 -17t22 17h9q-5 -25 -31 -25t-31 25Z" fill="#fffdf5" stroke-width="2"/>
        <circle cx="68" cy="68" r="5" fill="#fff"/><circle cx="448" cy="68" r="5" fill="#fff"/>
      </g>
      <g stroke="var(--teal)" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round">
        <path d="M448 79V89Q448 98 437 98H321" stroke-dasharray="5 6"/>
        <path d="M332 91l-11 7 11 7"/><circle cx="321" cy="98" r="4" fill="var(--teal)"/>
      </g>
      <g fill="currentColor" text-anchor="middle" font-size="14" font-weight="550">
        <text x="68" y="96">书店</text><text x="448" y="123">石桥</text><text x="321" y="125">码头</text>
        <text x="255" y="51" fill="var(--blue)">向东 3 km</text><text x="386" y="89" fill="var(--teal)">折返 1 km</text>
      </g>
    </svg>`});
}

function preview(text) {
  const tpl=h('template');
  tpl.innerHTML=R.part(text,{f:null,refs:{}}).body;
  for (const n of tpl.content.querySelectorAll('img')) n.replaceWith(n.alt||'本地图片');
  for (const a of tpl.content.querySelectorAll('a')) a.replaceWith(...a.childNodes);
  return tpl.content;
}

function guide(finish,label) {
  let index=0,quote='向西折返 1 km',note='',draft='',writing=false;
  let editor, text='**位移**要考虑方向。取向东为正。\n\n$d = 3 - 1 = 2$ km。';
  let verdict='',answer=false,choice='';
  const body=h('div.guide-demo');
  const title=h('div.guide-title',{role:'heading','aria-level':'1','aria-live':'polite'});
  const intro=h('div.guide-intro');
  const prev=btn('上一步',()=>go(index-1),'bare guide-prev');
  const next=btn('',()=>index===3?finish():go(index+1),'guide-next');
  const tabs=steps.map(([name],i)=>btn([h('span',{},String(i+1)),name],()=>go(i),'',{'data-lesson':i+1}));
  const root=h('section.guide-page',{'data-guide':'','aria-label':'新手导览',
    ondrop:e=>e.preventDefault(),ondragover:e=>e.preventDefault(),
    onpaste:e=>{if(e.clipboardData?.files.length)e.preventDefault();},
    onkeydown:e=>{
      if(!editor||composing(e)||editor.view?.composing)return;
      if(e.key==='Escape'||(e.key==='Enter'&&(e.metaKey||e.ctrlKey))) {
        e.preventDefault();
        if(!e.repeat)(e.key==='Escape'?editor.cancel:editor.save)();
      }
    }},
    h('nav.guide-tabs',{'aria-label':'选择导览步骤'},tabs),
    h('div.guide-main',{},title,intro,body),
    h('div.guide-footer',{},h('span',{},'仅供试用，退出导览后清空。'),prev,next));
  function dispose() {editor?.destroy();editor=null;}
  function go(i) {
    if(i===index&&root.isConnected)return;
    dispose();
    index=i;
    tabs.forEach((t,n)=>t.setAttribute('aria-current',n===i?'step':'false'));
    title.textContent=steps[i][1];
    intro.textContent=steps[i][2];
    prev.hidden=i===0;
    next.textContent=i===3?label:'下一步 · '+steps[i+1][0];
    draw();
    if(root.isConnected&&root.getBoundingClientRect().top<0)root.scrollIntoView({block:'start'});
  }
  function draw() {
    dispose();
    const paper=h('div.guide-paper');
    const side=h('div.guide-aside');
    const actions=h('div.guide-actions');
    const heading=h('div.guide-paperhead',{},h('strong',{},'沿河骑行'),actions);
    paper.append(heading,route());
    body.replaceChildren(paper,side);
    function hint(name,content) {
      side.append(h('strong.guide-tip',{},name),h('div.guide-help',{},content));
    }
    if(index===0) {
      const phrase='从书店出发，向东骑行 3 km 到石桥，再向西折返 1 km，到达码头。';
      const sentence=h('div.guide-sentence');
      let selected='';
      function paint() {
        const pos=phrase.indexOf(quote);
        sentence.replaceChildren(phrase.slice(0,pos),h('mark',{onclick:()=>{
          if(getSelection().isCollapsed){selected=quote;write();}
        }},quote),phrase.slice(pos+quote.length));
      }
      paint();
      function read() {
        const s=getSelection();
        if(!s.isCollapsed&&sentence.contains(s.anchorNode)&&sentence.contains(s.focusNode))
          selected=s.toString().trim();
      }
      sentence.onmouseup=sentence.onkeyup=read;
      function write() {
        read();
        if(selected&&selected!==quote&&phrase.includes(selected)) {
          quote=selected;note='';draft='';
        }
        writing=true;
        draw();
      }
      actions.append(btn('批注',write,'guide-ink'));
      paper.append(sentence);
      const box=h('div.guide-note',{},h('strong',{},'我的批注'),h('div.guide-quote',{},quote));
      side.append(box);
      if(writing) {
        const save=btn('保存',()=>{note=draft.trim();writing=false;draw();},'main',{disabled:!draft.trim()});
        const input=h('textarea',{placeholder:'写下你的想法…','aria-label':'试写批注',value:draft,rows:3,
          oninput:()=>{draft=input.value;save.disabled=!draft.trim();}});
        box.append(input,h('div.guide-actions',{},btn('取消',()=>{draft=note;writing=false;draw();},'bare'),save));
        input.focus({preventScroll:true});
      } else {
        box.append(h('div.guide-message',{},note||'比如，折返时为什么要用减法？'));
      }
      hint('在自己的笔记里','批注单独保存，不改原文。也可以把手写截图粘贴到批注框里。');
    } else if(index===1) {
      function edit() {
        if(editor)return;
        editor=mount({text,example:true,label:'试改正文',cancel:draw,
          save:()=>{text=editor.value;draw();}});
        actions.replaceChildren();
        content.replaceChildren(editor.root);
        editor.focus(0);
      }
      const content=h('div.guide-edit',{ondblclick:edit},text?preview(text):'内容已清空，点「编辑」重新填写。');
      actions.append(btn('编辑',edit,'guide-ink'));
      paper.append(content);
      hint('试改一个数字','把公式中的 3 改成 5，再把结果改成 4。点「纯源码」可以查看整段 Markdown。');
      hint('回到正文后','先打开顶栏的「编辑」，再双击正文。按 ⌘↩ 保存，按 Esc 取消。');
    } else if(index===2) {
      const old='位移是 2 km。',updated='位移向东 2 km，路程是 4 km。';
      paper.append(verdict?h('div.guide-answer',{},verdict==='已接受'?updated:old):
        h('div.guide-diff',{},h('del',{},old),h('ins',{},updated)));
      const proposal=h('div.guide-proposal',{},h('strong',{},verdict||'AI 建议 · 待确认'),
        h('div',{},'位移需要说明方向。路程要把往返两段的长度加起来。'));
      const decide=v=>{verdict=v;draw();};
      proposal.append(verdict?btn('重新试一次',()=>decide(''),'guide-again'):
        h('div.guide-actions',{},btn('退回',()=>decide('已退回'),'guide-no'),btn('接受',()=>decide('已接受'),'guide-yes')));
      side.append(proposal);
      hint('如何请 AI 帮忙','在「更多」中点「复制给 AI」，把指引粘贴到本机的 AI 对话。收到建议后，由你决定是否写入正文。');
    } else {
      paper.append(h('div.guide-question',{},'如果从码头继续沿原路回到书店，整趟骑行的位移是多少？'),
        btn(answer?'收起解答':'查看解答',()=>{answer=!answer;draw();},'guide-ink'),
        answer&&h('div.guide-answer',{},'全程骑了 6 km，但起点和终点相同，所以位移为 0。'));
      const options=['必抄','可抄','不抄'].map(c=>btn(c,()=>{choice=c===choice?'':c;draw();},'',
        {'aria-pressed':String(choice===c)}));
      side.append(h('div.guide-choice',{},h('strong',{},'收录这道例题'),h('div.guide-actions',{},options),
        h('div',{role:'status'},choice?'已选「'+choice+'」，再点一次取消。':'还没判断，先留着也可以。')));
      hint('新版复习稿专用','打开「收录」，先选标记，再点卡片或划选公式。可以按标记筛选，收录不会改变练习错分。');
    }
  }
  go(0);
  return {root,dispose};
}

export function welcome(pick,list,extra) {
  let page;
  const slot=h('div');
  const recent=h('div.guide-recent',{hidden:true},'最近打开');
  const toggle=btn('新手导览',()=>display(!page),'guide-toggle',{'aria-expanded':'false'});
  function display(on) {
    if(on===!!page)return;
    page?.dispose();
    page=on?guide(()=>pick.click(),'打开自己的文件…'):null;
    toggle.textContent=on?'收起导览':'新手导览';
    toggle.setAttribute('aria-expanded',String(on));
    slot.replaceChildren(...(on?[page.root]:[]));
  }
  const root=h('div.home',{},h('div.guide-top',{},brand(),toggle,pick),extra,slot,recent,list);
  return {root,ready(count){recent.hidden=!count;if(!count&&!extra)display(true);}};
}

let opened;
export function closeGuide() {
  if(!opened)return;
  const {dialog,page,at}=opened;
  opened=null;
  page.dispose();
  dialog.close();
  dialog.remove();
  at?.focus({preventScroll:true});
}
export function showGuide(at) {
  if(opened)return;
  const page=guide(closeGuide,'回到正文');
  const dialog=h('dialog',{id:'guide-window','aria-label':'新手导览','data-guide':'',
    oncancel:e=>{e.preventDefault();closeGuide();}},
    h('div.guide-top',{},brand(),btn('回到正文',closeGuide)),page.root);
  opened={page,dialog,at};
  document.body.append(dialog);
  dialog.showModal();
}
