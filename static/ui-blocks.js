/* 题型是一段连续的阅读范围。切换只动视图，不拆文件，不改批注和作答。 */
import { S, R, h, btn, docEl, slim, bar } from './ui-base.js';
import { nodes, draw, jump, back, here, showToc } from './ui-reader.js';
import { disarm } from './ui-approval.js';
import { leaveSplit } from './ui-split.js';

export const pages = d => d?.structure && !Object.keys(d.structure.by_key).length ? [] :
  d?.practice?.topics || d?.pages || [];
export function automatic(d) {
  const list = pages(d);
  return list.length > 1 && list.some(p => p.numbered) &&
    (!!d.sheet || !!d.practice || list.filter(p => p.code).length > 1);
}

export function firstPage(d) {
  const list = pages(d);
  try {
    const k = sessionStorage.getItem('block:'+d.id);
    if (k === '' || list.some(x => x.key === k)) return k;
  } catch { /* 私密窗口仍可切换 */ }
  return automatic(d) ? list[0].key : '';
}

function remember(k) {
  S.study.page = k;
  if (R.regions(S.doc.structure).some(r => r.key === k)) return;
  try { sessionStorage.setItem('block:'+S.id, k); } catch { /* 只在本次打开有效 */ }
}

// 从专门区域再去另一处查阅，仍能回到最初那一块。普通翻页不建立返回链。
function origin(k) {
  const t = S.study, list = pages(S.doc);
  if (!S.doc.structure || t.page === k) return;
  const current = list.find(x => x.key === t.page);
  if (current) t.origin = {key:current.key, pos:here()};
  if (t.origin?.key === k || !k) t.origin = null;
}

function returnButton(list) {
  const previous = S.study.origin;
  const block = list.find(x => x.key === previous?.key);
  if (!block) return null;
  return btn('返回 '+block.code, () => {
    if (S.ime || S.masked) return;
    setPage(block.key);
    S.hold = null;
    back(previous.pos);
  }, 'bare');
}

export function nearest() {
  const list = pages(S.doc), key = S.at;
  const order = new Map(S.doc.parts.map((p,i) => [p.key,i]));
  return list.find(x => x.keys.includes(key)) ||
    list.find(x => order.get(x.key) > (order.get(key) ?? -1)) || list[0];
}

export function setPage(k) {
  const t = S.study;
  if (S.ime || S.masked) return;
  leaveSplit();
  if (R.regions(S.doc.structure).some(r => r.key === k)) origin(k);
  else t.origin = null;
  if (!t.page) t.full = {pos:here(), y:scrollY, folds:{...S.folds}};
  if (!k && t.full) S.folds = {...t.full.folds};
  disarm();
  S.active = S.hold = S.stay = S.go = S.sel = null;
  getSelection().removeAllRanges();
  remember(k);
  if (k) S.folds[k] = false;
  draw();
  if (k) {
    jump(k);
    nodes.get(k)?.el.classList.remove('flash');
    const head = docEl.querySelector('.block-head');
    if (head) {
      scrollTo(0, Math.max(0,scrollY+head.getBoundingClientRect().top-bar.offsetHeight-16));
      S.stay = null;
      S.hold = {k, y:scrollY};
    }
  } else if (t.full?.pos) back(t.full.pos);
  else scrollTo(0,t.full?.y || 0);
}

export function scopeFor(k) {
  if (!S.study || S.masked) return;
  const zone = R.regions(S.doc.structure).find(x => x.keys.includes(k));
  if (!S.study.page && !zone) return;
  const page = zone?.key || pages(S.doc).find(x => x.keys.includes(k))?.key || '';
  if (page === S.study.page) return;
  if (!S.study.page) S.study.full = {pos:here(), y:scrollY, folds:{...S.folds}};
  origin(page);
  disarm();
  remember(page);
  draw();
}

export function regionButton(region) {
  const button = btn(region.title, () => {
    setPage(region.key);
    if (slim.matches) showToc(false,true);
  },'region-link switch-page',{'data-special':region.kind,'aria-current':S.study.page === region.key ? 'page' : null});
  button.studyKey = 'region:'+region.kind;
  return button;
}

export function blockButton(page) {
  const current = page.key === S.study.page;
  const button = btn('', () => {
    setPage(page.key);
    if (slim.matches) showToc(false,true);
  },'block-link',{'data-block':page.key,title:page.title,'aria-current':current ? 'page' : null});
  button.studyKey = 'block:'+page.key;
  const title = page.title.slice(page.code.length).replace(/^[\s·:：、.]+/,'');
  if (page.code) button.append(h('b',{},page.code));
  if (title) button.append(h('span',{},title));
  return button;
}

function navigation(section,list) {
  const i = list.indexOf(section);
  // 复用筛选时确定的条目集合（含单行表格标签）。原序号、总数和统计范围都不变。
  const choice = S.doc.collect && S.study.collect?.filter;
  const matches = page => choice ? S.doc.collect.blocks[page.key]?.[choice] > 0 :
    !S.shown || page.keys.some(k => S.shown.items.has(k));
  const adjacent = step => {
    for (let j = i + step; j >= 0 && j < list.length; j += step) if (matches(list[j])) return list[j];
  };
  const navButton = (to,name,cls) => {
    const button = btn('',()=>setPage(to.key),cls,{disabled:!to,title:to?.title});
    const end = choice ? (cls === 'prev' ? '前面没有匹配的块' : '后面没有匹配的块') :
      (cls === 'prev' ? '已是第一块' : '已是最后一块');
    button.append(h('small',{},name),h('strong',{},to?.title || (S.shown ? '没有更'+(cls === 'prev' ? '靠前' : '靠后')+'的「'+S.filter+'」' : end)));
    return button;
  };
  const top = h('div.block-head.no',{},
    h('span.block-count',{},'第 '+(i+1)+' / '+list.length+' 块'),
    h('span.progress',{'aria-hidden':'true'},h('i',{style:'width:'+100*(i+1)/list.length+'%'})),
    returnButton(list),
    btn('回全文',()=>setPage(''),'bare'));
  const bottom = h('nav.block-nav.no',{'aria-label':'切换题型'},
    navButton(adjacent(-1),'上一块','prev'),navButton(adjacent(1),'下一块','next'));
  if (!choice && !matches(section)) top.append(h('small',{},'本块没有「'+S.filter+'」'));
  docEl.prepend(top);
  docEl.append(bottom);
}

export function restrictPage() {
  const t = S.study;
  if (!t) return;
  const list = pages(S.doc);
  const region = R.regions(S.doc.structure).find(x => x.key === t.page);
  let page = region || list.find(x => x.key === t.page);
  if (t.page && !page) {
    // 标题改名且编号唯一时留在本块。删除时回全文，避免误跳到相邻题型。
    const matches = t.code && list.filter(x => x.code === t.code);
    if (matches?.length === 1) page = matches[0];
    remember(page?.key || '');
  }
  t.code = page?.code;
  const keys = new Set(page?.keys);
  const parent = page && nodes.get(page.key)?.el;
  for (const [k,n] of nodes) {
    const up = parent && !keys.has(k) && n.el.contains(parent);
    n.el.classList.toggle('topic-up', !!up);
    n.el.classList.toggle('topic-out', !!(parent && !keys.has(k) && !up));
    if (up) n.inn.hidden = false;
  }
  docEl.querySelectorAll(':scope > .block-head,:scope > .block-nav,:scope > .region-head').forEach(e => e.remove());
  if (parent && region) {
    docEl.prepend(h('div.region-head.switch-page.no',{},h('span',{},'专门区域'),returnButton(list),
      btn('回全文',()=>setPage(''),'bare')));
  } else if (parent) navigation(page,list);
}

export function blockMenu(d, item) {
  if (!pages(d).length) return null;
  return S.study.page ? item('回全文',()=>setPage(''),'连续阅读所有章节') :
    item('按题型分块',()=>setPage(nearest().key),'一次阅读一块，页底换块');
}
