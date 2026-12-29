/* 收录只消费服务给出的选择、有效态和容器集合。画笔与筛选仅在这次阅读有效。 */
import { S, R, h, bar, docEl, side, pop, toc, toast, fromCP, toCP, composing, partOf } from './ui-base.js';
import { act, refresh } from './ui-session.js';
import { nodes, draw, here, back } from './ui-reader.js';
import { cards, ranges } from './ui-cards.js';
import { pages, setPage } from './ui-blocks.js';
import { disarm } from './ui-approval.js';
import { hidePop, inField } from './ui-editor.js';
import { hostFor, unitFor } from './ui-structure.js';

const labels = {must:'必抄', maybe:'可抄', skip:'不抄', none:'未判', clear:'取消判定', all:'全部'};
const choices = ['must','maybe','skip'];
const tones = ['except',...choices];
const ready = () => S.doc?.collect && !S.masked && !S.split && !S.edit;
const mode = () => ready() && S.study?.collect;
const targetOf = ({kind,id}) => ({kind,id});
const registry = new WeakMap();
const button = (text,props,run) => {
  const b=h('button.no',{type:'button',...props},text);
  registry.set(b,run);
  return b;
};
const cleared = () => { hidePop(); getSelection().removeAllRanges(); disarm(); };
const paintLabel = t => t.brush==='clear' ? null : t.brush;

function restore(t) {
  if (!t?.previous) return;
  S.folds=t.previous;
  for (const host of t.expanded) {
    const pair=JSON.stringify([host.el.dataset.embedFor,host.el.dataset.embedUnit]);
    host.inn.hidden=!!S.study.closedMethods?.has(pair);
    host.hd.querySelector('.method-toggle').setAttribute('aria-expanded',String(!host.inn.hidden));
  }
  delete t.expanded;
  delete t.previous;
  delete t.hits;
}

function stop() {
  restore(S.study?.collect);
  if (S.study) delete S.study.collect;
}

function toggle() {
  if (!ready()) return;
  const pos=here();
  cleared();
  if (mode()) stop();
  else S.study.collect={brush:'must',filter:''};
  draw();
  if (pos) back(pos);
}

function show(value, navigate=true) {
  const t=mode();
  if (!t) return;
  cleared();
  restore(t);
  t.filter=value==='all' ? '' : value;
  const key=S.study.page;
  if (key && t.filter && navigate) {
    const {matches,blocks}=S.doc.collect;
    if (!matches[t.filter].includes(key)) {
      const first=pages(S.doc).find(x=>blocks[x.key]?.[t.filter]) ||
        R.regions(S.doc.structure).find(x=>matches[t.filter].includes(x.key));
      if (first) return setPage(first.key);
    }
  }
  draw();
  if (navigate) scrollTo(0,0);
}

// 显式查找或跳到某条被筛掉的批注时才让开。按块翻页始终保留筛选。
export function revealCollected(k,id) {
  const t=mode();
  if (t?.filter && k && (!t.hits?.has(k) || (id && cards.get(id)?.el.classList.contains('collect-out'))))
    show('all',false);
}

function cleanHighlights() {
  for (const key of tones) globalThis.CSS?.highlights?.delete('collect-'+key);
}

export function prepareCollect() {
  if (!ready() && S.study?.collect) stop();
  const t=mode();
  if (docEl.classList.contains('collecting')) cleanHighlights();
  if (!t?.filter) return;
  // 筛选临时展开命中路径。另存用户折叠状态，已亲手合回的卡片不因刷新再打开。
  if (!t.previous) {
    t.expanded=new Set();
    t.previous=S.folds;
    S.folds={...S.folds};
  }
  const hits=new Set(S.doc.collect.matches[t.filter]);
  for (const key of hits) if (!t.hits?.has(key)) S.folds[key]=false;
  t.hits=hits;
}

function tools(t,data) {
  const paint=h('div.collect-buttons',{role:'group','aria-label':'选择画笔'},
    [...choices,'clear'].map(k=>button(labels[k],{'data-brush':k,'aria-pressed':String(t.brush===k)},()=>{
      cleared();
      t.brush=k;
      for (const b of bar.querySelectorAll('[data-brush]')) b.setAttribute('aria-pressed',String(b.dataset.brush===k));
    })));
  const filters=h('div.collect-buttons',{role:'group','aria-label':'按收录状态筛选'},
    ['all',...choices,'none'].map(k=>button([labels[k],k!=='all' && h('small',{},data.totals[k])],
      {'data-collect-filter':k,'aria-pressed':String((t.filter||'all')===k)},()=>show(k))));
  const help=data.blocked ? '文档有变化，核对后才能收录' : '点整卡，或划选一小段';
  bar.append(h('div.switch-page',{id:'collect-tools'},h('b',{},'画笔'),paint,
    h('span.collect-help',{},help),h('b',{title:'数量按全文计算，共享方法只计一次'},'全文筛选'),filters));
  if (data.stale.length) {
    const details=h('details.collect-stale.switch-page',{},
      h('summary',{},'原文已变化，待核对 '+data.stale.length+' 项'),
      h('p',{},'这些判断暂不计入筛选。可以取消后在正文重新划选。'));
    for (const row of data.stale) details.append(h('div',{},h('b',{},labels[row.choice]),
      h('span',{},row.quote),button(labels.clear,{},()=>write(targetOf(row),null))));
    bar.append(details);
  }
}

function badge(row,span=false) {
  const inherited=!row.choice && row.effective!=='none';
  const label=labels[row.effective];
  const title=span ? row.quote : inherited ? '跟随上级，点击可单独判断' : '用当前画笔标记';
  const el=button((span?'局部 · ':'')+label,{'data-choice':row.effective,title,
    'aria-label':(span?'局部':row.kind==='comment'?'批注':'整卡')+' · '+label+(inherited?'，跟随上级':'')},
    ()=>write(targetOf(row)));
  el.classList.add(span?'collect-span':'collect-badge');
  el.classList.toggle('inherits',inherited);
  return el;
}

export function commentBadge(c) {
  if (c.kind!=='com') return;
  const t=mode(), row=t && S.doc.collect.comments[c.id];
  c.el.querySelector(':scope > .collect-badge')?.remove();
  c.el.classList.toggle('collect-out',!!t?.filter && row?.effective!==t.filter && !S.drafts['r:'+c.id] && !S.drafts['e:'+c.id]);
  c.el.classList.toggle('collect-hit',!!t?.filter && row?.effective===t.filter);
  if (row) c.el.prepend(badge(row));
}

// 仅加高亮，不分割正文文本节点，继续使用批注原有的 UTF-16 坐标和公式定位。
function markSpan(host,row,marks,match) {
  const raw=partOf(row.key).raw;
  const s=fromCP(raw,row.start), e=fromCP(raw,row.end);
  const tone=match ? row.effective : 'except';
  for (const range of ranges(row.key,s,e,host)) {
    const leaf=range.leaf || range;
    if (!range.leaf || !marks || (leaf.matches('.tex') && s<=+leaf.dataset.s && e>=+leaf.dataset.e)) {
      if (!match && leaf.classList.contains('collect-hit')) continue;
      leaf.classList.toggle('collect-hit',match);
      leaf.classList.toggle('collect-except',!match);
      leaf.dataset.tint=tone;
    } else marks[tone].add(range);
  }
}

function decorate(host,key,row,spans,t,marks) {
  const {el,hd,bd}=host, visible=!t?.filter || t.hits.has(key);
  el.classList.toggle('collect-out',!visible);
  el.classList.toggle('collect-dim',!!t?.filter && visible && row?.effective!==t.filter);
  hd.querySelector(':scope > .collect-badge')?.remove();
  host.excerpts?.remove();
  if (!t || !visible) return;
  if (row) {
    const before=hd.querySelector(':scope > .split-open,:scope > .tools,:scope > a');
    hd.insertBefore(badge(row),before);
  }
  if (t.filter && el.matches('.method-embed') && !t.expanded.has(host)) {
    t.expanded.add(host);
    host.inn.hidden=false;
    hd.querySelector('.method-toggle').setAttribute('aria-expanded','true');
  }
  if (!spans) return;
  const list=h('div.collect-excerpts.no');
  for (const item of spans) {
    const match=!t.filter || t.filter===item.effective;
    markSpan(host,item,marks,match);
    if (match) list.append(badge(item,true));
  }
  if (list.childElementCount) {
    host.excerpts=list;
    bd.after(list);
  }
}

function emptyState(t) {
  if (!t.filter || (S.study.page ? t.hits.has(S.study.page) : t.hits.size)) return;
  const count=S.doc.collect.totals[t.filter];
  const msg=count ? '当前区域没有「'+labels[t.filter]+'」' : '全文没有「'+labels[t.filter]+'」';
  const box=h('section.collect-empty.no',{},h('strong',{},msg),
    h('p',{},count ? '其他区域还有 '+count+' 项，切换目录即可查看。' : '换一种筛选，或回到全部内容继续标记。'),
    button('查看全部',{},()=>show('all')));
  const top=docEl.querySelector('.block-head,.region-head');
  if (top) top.after(box); else docEl.prepend(box);
}

export function renderCollect() {
  const t=mode(), data=S.doc.collect;
  const old=docEl.classList.contains('collecting');
  for (const e of bar.querySelectorAll('#collect-tools,.collect-stale')) e.remove();
  const current=bar.querySelector('#collect-toggle');
  if (!ready()) current?.remove();
  else {
    const b=current || button('',{id:'collect-toggle',className:'switch-page'},toggle);
    if (!current) bar.querySelector('.edb')?.before(b);
    if (b.getAttribute('aria-pressed')!==String(!!t)) {
      b.textContent=t?'结束收录':'收录';
      b.setAttribute('aria-pressed',String(!!t));
    }
  }
  if (!old && !t) return;
  docEl.classList.toggle('collecting',!!t);
  docEl.querySelector('.collect-empty')?.remove();
  for (const leaf of docEl.querySelectorAll('[data-tint]')) {
    leaf.classList.remove('collect-hit','collect-except'); delete leaf.dataset.tint;
  }
  const marks=t && globalThis.CSS?.highlights && globalThis.Highlight ?
    Object.fromEntries(tones.map(k=>[k,new Highlight()])) : null;
  const spans=new Map();
  if (t) {
    tools(t,data);
    for (const row of data.spans) {
      if (!spans.has(row.key)) spans.set(row.key,[]);
      spans.get(row.key).push(row);
    }
  }
  for (const [k,n] of nodes) {
    for (const host of [n,...(n.hosts||[])]) decorate(host,k,data?.cards[k],spans.get(k),t,marks);
  }
  for (const c of cards.values()) commentBadge(c);
  if (marks) for (const k of tones) CSS.highlights.set('collect-'+k,marks[k]);
  for (const link of toc.querySelectorAll('[data-block],[data-go]'))
    link.classList.toggle('collect-muted',!!t?.filter && !t.hits.has(link.dataset.block||link.dataset.go));
  if (t) emptyState(t);
}

async function write(target,choice) {
  const t=mode();
  if (!t || S.ime) return;
  if (S.doc.collect.blocked) return toast('收录暂不可用，请先核对文档变化');
  if (t.pending) return toast('上一项还在保存，请稍后再点这项');
  const rev=S.doc.rev;
  t.pending=true;
  disarm();
  try {
    await act('/api/v2/collect',{target,choice:choice===undefined ? paintLabel(t) : choice,rev});
    if (t===mode()) cleared();
  } catch (e) {
    if (e.away || t!==mode()) return;
    if (e.off) toast('收录未确认。重新连接后请刷新核对。','刷新',refresh);
    else toast('收录未保存。'+(e.msg || '请刷新后重试。'),'刷新',refresh);
  } finally { t.pending=false; }
}

// 沿用批注弹条的原文选区。只在按下收录按钮时提交，不在拖选途中写入。
function selectionTool() {
  const t=mode(), sel=S.sel;
  if (!t || pop.hidden || !sel || sel.more || sel.s===undefined || pop.querySelector('#collect-pick')) return;
  const obj=S.doc.structure.by_key[sel.unit], p=partOf(sel.unit);
  if (!p || !obj?.valid || (!S.doc.collect.cards[sel.unit] && !['entry','attempt'].includes(obj.kind))) return;
  if (sel.s<=p.raw.indexOf('\n')) return;
  const target={kind:'span',owner:obj.id,start:toCP(p.raw,sel.s),end:toCP(p.raw,sel.e),quote:p.raw.slice(sel.s,sel.e)};
  const version=S.doc.rev;
  pop.prepend(button('选区'+(t.brush==='clear'?'取消判定':' · '+labels[t.brush]),{id:'collect-pick'},()=>{
    if (t!==mode() || sel!==S.sel || S.doc.rev!==version) return toast('页面已更新，请重新划选');
    write(target);
  }));
  const r=pop.getBoundingClientRect();
  if (r.right>innerWidth-8) pop.style.left=Math.max(0,pop.offsetLeft+innerWidth-r.right-8)+'px';
}

function rowAt(el) {
  if (el.closest('input,textarea,select,button,summary,a,details,.no,[contenteditable],.ed,.lk,.tools')) return;
  const c=el.closest('.card.com');
  if (c && side.contains(c)) {
    const record=[...cards.values()].find(x=>x.el===c);
    return record && S.doc.collect.comments[record.id];
  }
  const host=hostFor(el);
  if (host && docEl.contains(el)) return S.doc.collect.cards[unitFor(host)];
}

function click(e) {
  if (S.masked || e.button!==0 || inField(e.target)) return;
  if (mode() && e.target.closest('.mask-toggle') && !S.ime) {
    stop();
    cleanHighlights();
    return;
  }
  const run=registry.get(e.target.closest('button'));
  const t=mode();
  if (!run && !t) return;
  const row=!run && rowAt(e.target);
  if (!run && (!row || !getSelection().isCollapsed || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey)) return;
  e.preventDefault();
  e.stopImmediatePropagation();
  if (S.ime || composing(e) || S.move || S.tray) {
    if (run===toggle) toast(S.move ? '请先完成或取消批注定位，再切换收录' :
      S.tray ? '请先放好图片或取消放置，再切换收录' : '请先完成输入法选字，再切换收录');
    return;
  }
  if (run) run(); else write(targetOf(row));
}

export function initCollect({on,clean}) {
  on(document,'click',click,true);
  // 图片批注也只选这一条，不放大图片、不激活删除快捷键。
  on(side,'mouseup',e=>{
    if (mode() && !inField(e.target) && getSelection().isCollapsed && rowAt(e.target)) {
      S.down=false;
      e.stopPropagation();
    }
  },true);
  const observer=new MutationObserver(selectionTool);
  observer.observe(pop,{childList:true});
  clean(()=>{observer.disconnect();cleanHighlights();});
}
