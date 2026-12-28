/* 题型是一段连续的阅读范围。切换只动视图，不拆文件，不改批注和作答。 */
import { S, h, btn, docEl, slim, bar } from './ui-base.js';
import { nodes, draw, jump, back, here, showToc } from './ui-reader.js';
import { disarm } from './ui-approval.js';

export const pages = d => d?.practice?.topics || d?.pages || [];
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
  try { sessionStorage.setItem('block:'+S.id, k); } catch { /* 只在本次打开有效 */ }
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
  if (!S.study?.page || S.masked) return;
  const page = pages(S.doc).find(x => x.keys.includes(k))?.key || '';
  if (page === S.study.page) return;
  disarm();
  remember(page);
  draw();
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
  const navButton = (to,name,cls) => {
    const button = btn('',()=>setPage(to.key),cls,{disabled:!to,title:to?.title});
    button.append(h('small',{},name),h('strong',{},to?.title || (i === 0 ? '已是第一块' : '已是最后一块')));
    return button;
  };
  const top = h('div.block-head.no',{},
    h('span.block-count',{},'第 '+(i+1)+' / '+list.length+' 块'),
    h('span.progress',{'aria-hidden':'true'},h('i',{style:'width:'+100*(i+1)/list.length+'%'})),
    btn('回全文',()=>setPage(''),'bare'));
  const bottom = h('nav.block-nav.no',{'aria-label':'切换题型'},
    navButton(list[i-1],'上一块','prev'),navButton(list[i+1],'下一块','next'));
  docEl.prepend(top);
  docEl.append(bottom);
}

export function restrictPage() {
  const t = S.study;
  if (!t) return;
  const list = pages(S.doc);
  let page = list.find(x => x.key === t.page);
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
  docEl.querySelectorAll(':scope > .block-head,:scope > .block-nav').forEach(e => e.remove());
  if (parent) navigation(page,list);
}

export function blockMenu(d, item) {
  if (!pages(d).length) return null;
  return S.study.page ? item('回全文',()=>setPage(''),'连续阅读所有章节') :
    item('按题型分块',()=>setPage(nearest().key),'一次阅读一块，页底换块');
}
