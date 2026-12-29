/* 预览在正文和批注栏之外。两种摆放方式共用同一棵只读内容树。 */
import { S, R, h, btn, bar, toc, narrow, toast } from './ui-base.js';
import { media, jump, showToc } from './ui-reader.js';
import { link } from './ui-editor.js';
import { disarm } from './ui-approval.js';
import { later } from './ui-cards.js';
import { referenceInfo, linkRow } from './ui-structure.js';

let panel;
const clamp=(x,lo,hi)=>Math.min(hi,Math.max(lo,x));
function preferences() {
  let prefs={};
  try { prefs=JSON.parse(sessionStorage.getItem('peek:'+S.id)) || {}; } catch { /* 只用本次打开的尺寸 */ }
  return {
    floating:prefs.floating===true, dock:prefs.dock || Math.round(innerHeight*.36),
    width:prefs.width || Math.min(780,Math.round(innerWidth*.52)), height:prefs.height || Math.round(innerHeight*.46),
    x:prefs.x ?? Math.round(innerWidth*.42), y:prefs.y ?? Math.round(innerHeight*.29)
  };
}

function save() {
  try { sessionStorage.setItem('peek:'+S.id,JSON.stringify(panel.prefs)); } catch { /* 私密窗口 */ }
}

function place() {
  if (!panel) return;
  const {box,mode,prefs:p}=panel, floating=p.floating && !narrow.matches;
  const top=bar.getBoundingClientRect().bottom+4;
  const height=floating ? clamp(p.height,210,innerHeight-top) : clamp(p.dock,innerHeight*.22,innerHeight*.72);
  const width=clamp(p.width,490,innerWidth);
  box.classList.toggle('floating',floating);
  box.classList.toggle('docked',!floating);
  mode.textContent=floating?'底部抽屉':'浮动窗口';
  mode.hidden=narrow.matches;
  box.style.height=height+'px';
  box.style.width=floating ? width+'px' : '';
  box.style.left=floating ? clamp(p.x,0,innerWidth-width)+'px' : '';
  box.style.top=floating ? clamp(p.y,top,innerHeight-height)+'px' : '';
  document.body.style.setProperty('--peek-h',floating?'0px':height+'px');
  later();
}

function begin(e) {
  if (e.button!==0 || e.target.closest('button,a,details') || !panel) return;
  const handle=e.target.closest('.peek-grip,.peek-head,.peek-size');
  if (!handle || (panel.box.matches('.docked') && !handle.matches('.peek-grip'))) return;
  e.preventDefault();
  handle.setPointerCapture(e.pointerId);
  panel.drag={capture:handle,id:e.pointerId,x:e.clientX,y:e.clientY,rect:panel.box.getBoundingClientRect()};
}
function move(e) {
  const d=panel?.drag;
  if (!d || e.pointerId!==d.id) return;
  const r=d.rect, dx=e.clientX-d.x, dy=e.clientY-d.y, p=panel.prefs;
  if (d.capture.matches('.peek-grip')) p.dock=clamp(r.height-dy,innerHeight*.22,innerHeight*.72);
  else if (d.capture.matches('.peek-size')) {
    p.width=clamp(r.width+dx,490,innerWidth-r.left);
    p.height=clamp(r.height+dy,210,innerHeight-r.top);
  } else {
    p.x=clamp(r.x+dx,0,innerWidth-r.width);
    p.y=clamp(r.y+dy,bar.getBoundingClientRect().bottom+4,innerHeight-r.height);
  }
  place();
}
function end(e) {
  if (panel?.drag?.id!==e.pointerId) return;
  panel.drag=null;
  save();
}

export function closePeek() {
  if (!panel) return;
  const {box}=panel;
  panel=null;
  box.remove();
  document.body.style.removeProperty('--peek-h');
  later();
}

function previewSource(id) {
  const view=S.doc?.structure;
  if (view?.duplicates.includes(id)) return {error:'编号重复，无法确定跳到哪一处，请先核对'};
  const part=view?.schema==='v2' && R.target(S.doc.parts,id,view);
  const obj=part && view.by_key[part.key];
  if (!obj?.valid) {
    const held=S.doc?.parts.some(p=>p.locked && view?.by_key[p.key]?.id===id);
    return {error:held?'这一段在工具外有改动，请先核对':'找不到这个编号或标题，请核对原文'};
  }
  return {obj,part};
}

function original() {
  const {part,error}=previewSource(panel.id);
  if (error) return toast(error);
  closePeek();
  jump(part.key);
}

function create() {
  const mode=btn('浮动窗口',()=>{
    panel.prefs.floating=!panel.prefs.floating;
    place(); save();
  },'peek-switch');
  const body=h('div.peek-body',{tabIndex:0});
  const title=h('div.peek-title'), info=h('details.peek-info');
  const back=btn('返回',()=>{
    const previous=panel.history.pop();
    if (previous) { panel.id=previous.id; refreshPeek(previous); }
  },'peek-back');
  const box=h('section.no',{id:'peek',role:'region','aria-label':'只读预览',
    onpointerdown:begin,onpointermove:move,onlostpointercapture:end,
    onclick:e=>{
      const a=e.target.closest('a[data-href]');
      if (a && getSelection().isCollapsed) link(a);
    }},
    h('div.peek-grip',{title:'拖动调整高度'}),
    h('div.peek-head',{},back,title,info,mode,btn('跳到原文',original),btn('关闭',closePeek,'peek-close')),
    body,h('div.peek-size',{title:'拖动调整大小'}));
  panel={box,title,info,mode,back,body,history:[],prefs:preferences()};
  document.body.append(box);
  place();
}

function position() {
  const {body,id}=panel;
  return {id,y:body.scrollTop,x:[...body.querySelectorAll('.tw,.mb,pre')].map(n=>n.scrollLeft)};
}

export function openPeek(id) {
  if (S.masked || S.doc?.structure?.schema!=='v2') return false;
  const {obj,error}=previewSource(id);
  if (error) { toast(error); return true; }
  if (!['entry','method'].includes(obj.kind)) return false;
  disarm();
  if (!panel) create();
  if (panel.id===id) return true;
  if (panel.id) panel.history.push(position());
  panel.id=id;
  refreshPeek({x:[],y:0});
  return true;
}

export function refreshPeek(restore) {
  if (!panel) return;
  const {body,title,id,back,info}=panel, {obj,part,error}=previewSource(id);
  if (error || !['entry','method'].includes(obj.kind)) {
    closePeek();
    toast(error || '预览位置有变动，请先核对。');
    return;
  }
  const view=S.doc.structure;
  const sig=JSON.stringify([id,part.key,part.hash,view.snapshot,view.ref_by[id],obj.method_refs]);
  if (!restore && panel.sig===sig) return;
  const old=restore || position();
  panel.sig=sig;
  back.hidden=!panel.history.length;
  const r=R.part(part.raw,{level:part.level,f:S.id,refs:S.refs,object:obj});
  title.replaceChildren(h('span',{},obj.kind==='method'?'通用解法':'附录'),h('strong',{html:r.head}));
  title.title=part.title;
  const {label,sources}=referenceInfo(view,id);
  info.open=false;
  info.replaceChildren(h('summary',{},label),h('div',{},sources.map(t=>h('p',{},t))));
  const bd=h('div.bd',{html:r.body});
  const deps=(obj.method_refs || []).map(k=>['前置解法',k,view.by_id[k]?k:null]);
  body.replaceChildren(bd);
  if (deps.length) body.append(linkRow(deps));
  media(bd);
  body.scrollTop=old.y;
  body.querySelectorAll('.tw,.mb,pre').forEach((n,i)=>n.scrollLeft=old.x[i] || 0);
}

export function dismissReading(e) {
  if (e.key!=='Escape' || !(panel || S.split)) return false;
  if (S.ime || e.target.closest?.('input,textarea')) return true;
  if (S.split && !toc.hidden) showToc(false,true);
  else if (panel) closePeek();
  else return false;
  return true;
}

export function initPeek({on,resize,clean}) {
  on(window,'resize',place);
  resize(bar,place);
  on(document,'pointerdown',e=>{
    if (panel && !e.target.closest('.peek-info')) panel.info.open=false;
  });
  clean(closePeek);
}
