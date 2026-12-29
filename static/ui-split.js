/* 并排回看。只搬动已经排好的段落。目录和锁题都不改进入前的题型页。 */
import { S, h, btn, docEl, toc, slim, toast } from './ui-base.js';
import { nodes, draw, folds, here, back, showToc } from './ui-reader.js';
import { renderDirectory } from './ui-practice.js';
import { pinMethods } from './ui-structure.js';
import { disarm } from './ui-approval.js';
import { layout, pick } from './ui-cards.js';
import { closePeek } from './ui-peek.js';
import { renderCollect } from './ui-collect.js';

function directory(d) {
  const view=d.structure;
  if (view?.schema!=='v2') return null;
  const items=new Map(), points=[], lists=new Map();
  const locked=new Set(d.parts.filter(p=>p.locked).map(p=>p.key));
  for (const p of d.parts) {
    const obj=view.by_key[p.key];
    if (!obj?.valid || view.by_id[obj.id]!==p.key || p.locked ||
        locked.has(obj.answer_key) || locked.has(obj.attempt_key)) continue;
    if (!['point','single','synthesis'].includes(obj.kind)) continue;
    const item={...obj,key:p.key,title:p.title};
    items.set(obj.id,item);
    if (item.kind==='point') points.push(item);
  }
  for (const point of points) {
    const edges=view.ref_by[point.id] || [];
    const ids=new Set(point.question_ids);
    for (const kind of ['primary','related']) {
      for (const edge of edges) if (edge.kind===kind) ids.add(edge.from_id);
    }
    lists.set(point.id,[...ids].filter(id=>items.has(id)));
  }
  return {items,points,lists};
}

function put(pane, item, left) {
  const k=item?.key;
  if (pane.bookmark && pane.key===k) return;
  release(pane);
  pane.replaceChildren();
  if (!item) {
    pane.append(h('p.def',{},'这个知识点还没有可回看的题目。'));
    return;
  }
  const n=nodes.get(k);
  if (left) {
    pinMethods(n,false);
    n.kids.classList.add('topic-out');
  }
  n.el.classList.remove('topic-up','topic-out');
  if (!left) {
    for (const e of n.kids.querySelectorAll('.topic-up,.topic-out')) e.classList.remove('topic-up','topic-out');
  }
  pane.bookmark=document.createComment(left?'point':'question');
  pane.key=k;
  n.el.replaceWith(pane.bookmark);
  pane.append(n.el);
  pane.scrollTop=0;
}

function release(pane) {
  if (!pane.bookmark) return;
  const n=nodes.get(pane.key);
  n.kids.classList.remove('topic-out');
  pane.bookmark.replaceWith(n.el);
  pane.bookmark=null;
}

// 只有整棵目录结构要重建时才先归位。普通批注刷新及更换左栏不触碰右栏。
export function unseat() {
  const s=S.split;
  if (!s) return;
  release(s.right);
  release(s.left);
}

function entries(index) {
  for (const [k,n] of nodes) {
    const id=S.doc.structure?.by_key[k]?.id, item=index?.items.get(id);
    const enabled=item?.key===k && (item.kind==='point' ? index.lists.get(id).length :
      index.lists.get(item.primary_point)?.includes(id));
    if (!enabled) { n.openSplit?.remove(); n.openSplit=null; continue; }
    if (!n.openSplit?.isConnected || n.openSplit.dataset.id!==id) {
      n.openSplit?.remove();
      n.openSplit=btn('并排回看',()=>start(id),'split-open no',{'data-id':id});
      n.hd.lastElementChild.before(n.openSplit);
    }
  }
}

export function syncSplit() {
  if (!S.doc.structure && !S.reviewIndex) return;
  const index=S.reviewIndex=directory(S.doc);
  entries(index);
  const s=S.split;
  if (!s) return;
  const {point,question}=s;
  if (!index?.lists.has(point) || (question && (!index.items.has(question) ||
      !index.lists.get(index.items.get(question).primary_point)?.includes(question) ||
      (!s.locked && !index.lists.get(point).includes(question))))) {
    leaveSplit(false);
    toast('当前题目或知识点有改动，已退出并排，请先核对。');
    return;
  }
  mount();
}

function mount() {
  const s=S.split, {items}=S.reviewIndex;
  if (!s.view.isConnected) {
    for (const child of docEl.children) child.classList.add('topic-out');
    docEl.append(s.view);
  }
  put(s.left,items.get(s.point),true);
  put(s.right,items.get(s.question),false);
  controls();
}

function start(id) {
  if (S.split || S.masked || S.ime || S.study?.collect) return;
  const obj=S.reviewIndex?.items.get(id);
  if (!obj) return;
  closePeek();
  const point=obj.primary_point || id;
  const left=h('div.split-pane.split-left',{tabIndex:0,'aria-label':'知识点'});
  const right=h('div.split-pane.split-right',{tabIndex:0,'aria-label':'题目'});
  const label=h('span.split-status',{'aria-live':'polite'});
  const points=h('div.split-points.no'), questions=h('div.split-questions.no');
  const top=h('div.split-bar.no',{},h('strong',{},'并排回看'),label,
    btn('退出并排',()=>leaveSplit(),'split-exit'));
  S.split={left,right,points,questions,label,view:h('div.split-view',{},top,points,questions,left,right),
    oldFolds:S.folds,methods:new Set(S.study.closedMethods),open:!toc.hidden,tocTop:toc.scrollTop,
    at:here(),y:scrollY,hold:S.hold};
  S.folds={...S.folds};
  S.stay=S.hold=S.go=null;
  document.body.classList.add('split-mode');
  showToc(false,true);
  change(point,point===id ? null : id);
  renderCollect();
  renderDirectory();
  scrollTo(0,0);
}

export function leaveSplit(redraw=true) {
  const s=S.split;
  if (!s) return;
  disarm();
  unseat();
  s.view.remove();
  for (const child of docEl.children) child.classList.remove('topic-out');
  document.body.classList.remove('split-mode');
  S.split=null;
  S.folds=s.oldFolds;
  // 旧按钮持有原 Set 的引用，归位时也要原地恢复，才能继续点开、收起。
  const closed=S.study.closedMethods ??= new Set();
  closed.clear();
  for (const id of s.methods) closed.add(id);
  for (const n of nodes.values()) for (const host of n.embeds || []) {
    const {embedFor,embedUnit}=host.el.dataset;
    host.inn.hidden=closed.has(JSON.stringify([embedFor,embedUnit]));
    host.hd.querySelector('.method-toggle').setAttribute('aria-expanded',String(!host.inn.hidden));
  }
  S.hold=s.hold;
  showToc(s.open,true);
  if (redraw) {
    draw();
    toc.scrollTop=s.tocTop;
    if (s.at) back(s.at); else scrollTo(0,s.y);
  }
}

export function closeReading(redraw=true) {
  closePeek();
  leaveSplit(redraw);
}

function change(point,requested) {
  const s=S.split, {items,lists}=S.reviewIndex;
  if (!s || S.ime || !lists.has(point)) return;
  const id=s.locked ? s.question : requested || lists.get(point)[0];
  const q=items.get(id);
  if (point!==s.point) S.folds[items.get(point).key]=false;
  if (id!==s.question && q) {
    S.folds[q.key]=false;
    if (q.answer_key) S.folds[q.answer_key]=true;
  }
  disarm();
  getSelection().removeAllRanges();
  s.point=point;
  s.question=id;
  showToc(false,true);
  mount();
  folds();
  layout();
}

function controls() {
  const s=S.split, {point,question,locked}=s;
  const {items,points,lists}=S.reviewIndex;
  const p=items.get(point), q=items.get(question);
  const list=lists.get(point), i=list.indexOf(question);
  const related=q?.kind==='synthesis' ? [q.primary_point,...q.related_points] : [];
  const kind=!q ? '暂无题目' : !related.length ? '例题' :
    '综合题'+(i<0?'':q.primary_point===point?' · 主知识点':' · 关联');
  s.label.textContent='题型 '+p.block_id+'　'+p.id+'　'+kind+(i>=0?'　第 '+(i+1)+' / '+list.length+' 题':'');
  if (locked) {
    s.points.replaceChildren(...related.map((id,j)=>{
      const obj=items.get(id), label=j?'关联':'主知识点';
      const block=obj && !id.startsWith(obj.block_id+'-') ? '（'+obj.block_id+'）' : '';
      return btn(label+' '+id+block,()=>change(id),'',{'data-point':id,disabled:!obj,
        'aria-pressed':String(id===point),title:obj?'题型 '+obj.block_id+' · '+obj.title:'此知识点待核对'});
    }));
  } else {
    const j=points.indexOf(p);
    const step=(title,d)=>btn(title,()=>change(points[j+d].id),'',{disabled:!points[j+d]});
    s.points.replaceChildren(step('上一知识点',-1),h('span',{},(j+1)+' / '+points.length),step('下一知识点',1));
  }
  const pickAt=j=>change(point,list[j]);
  const numbers=h('div.split-numbers',{'aria-label':'题号'},list.map((id,j)=>
    btn(String(j+1),()=>pickAt(j),'',{'data-question':id,title:items.get(id).title,'aria-pressed':String(i===j)})));
  const lock=related.length>1 ? btn(locked?'取消锁定':'锁定本题',()=>{
    disarm();
    s.locked=!locked;
    if (!s.locked && i<0) change(point); else { controls(); layout(); }
  },'split-lock',{'aria-pressed':String(!!locked)}) : null;
  if (locked) s.questions.replaceChildren(h('strong',{},'已锁定 · '+question),lock);
  else {
    s.questions.replaceChildren(btn('上一题',()=>pickAt(i-1),'split-prev',{disabled:i<=0}),numbers,
      btn('下一题',()=>pickAt(i+1),'split-next',{disabled:i<0||i+1>=list.length}));
    if (lock) s.questions.append(lock);
    const selected=numbers.children[i];
    if (selected) numbers.scrollLeft=selected.offsetLeft-numbers.clientWidth/2;
  }
}

export function markSplit(center=false) {
  if (!S.split || toc.hidden) return;
  const p=S.reviewIndex.items.get(S.split.point), block=S.doc.structure.by_id[p.block_id];
  for (const b of toc.querySelectorAll('[data-block],[data-go],[data-special]')) {
    const here=b.dataset.go===p.key;
    b.classList.toggle('on',here);
    if (here || b.dataset.block===block) b.setAttribute('aria-current',here?'true':'page');
    else b.removeAttribute('aria-current');
    if (here && center) {
      const r=b.getBoundingClientRect(), t=toc.getBoundingClientRect();
      toc.scrollTop+=r.top-t.top-t.height*.38;
    }
  }
}

function choose(e) {
  if (!S.split) return;
  const b=e.target.closest('[data-block],[data-go]');
  if (!b) return;
  e.stopPropagation();
  const {points}=S.reviewIndex, k=b.dataset.block;
  const point=points.find(p=>k ? S.doc.structure.by_id[p.block_id]===k : p.key===b.dataset.go);
  if (point) change(point.id);
  else toast('这个位置没有可回看的知识点，请先核对。');
}

export function focusCard(c) {
  if (!S.split) return false;
  const n=nodes.get(c.unit);
  const host=n?.hosts?.find(x=>x.el.closest('.split-right')) || n;
  if (!host?.el.closest('.split-pane') || host.el.closest('.topic-out')) return false;
  if (host.inn.hidden) host.hd.querySelector('.fold')?.click();
  host.el.scrollIntoView({block:'nearest'});
  pick(c);
  return true;
}

export function initSplit({on,clean}) {
  on(toc,'click',choose,true);
  on(document,'mousedown',e=>{
    if (S.split && !toc.hidden && !toc.contains(e.target) && !e.target.closest('.tocb')) showToc(false,true);
  },true);
  on(slim,'change',()=>{ if (S.split) showToc(false,true); });
  clean(()=>leaveSplit(false));
}
