import { toolsFor } from './ui-maintain.js';
import { prepareCollect, renderCollect, revealCollected } from './ui-collect.js';
import { disarm } from './ui-approval.js';
import { renderDirectory } from './ui-practice.js';
import { restrictPage, scopeFor } from './ui-blocks.js';
import { references, linkRow, pinMethods, shortIssues, methods, referenceHints, wholeLabel } from './ui-structure.js';
import { syncSplit, unseat, leaveSplit, focusCard, markSplit } from './ui-split.js';
import { closePeek, refreshPeek } from './ui-peek.js';
import { maskedPage, compareAnswer } from './ui-mask.js';
import { R, esc, LABELS, bar, stage, docEl, toc, WHO, S, slim, h, btn, fromCP, partOf, toast } from './ui-base.js';
import { done, call, run, off } from './ui-session.js';
import { head, updateHead, menu, item, notices } from './ui-bar.js';
import { key } from './ui-review.js';
import { lookMarks, cards, row, syncCards, later, layout, pick, aside } from './ui-cards.js';
import { compose, edit, editor, addForm, placeForm } from './ui-editor.js';

/* ---------------------------------------------------------------- 正文 */
const nodes = new Map();                                    /* 段名 → {el, sig, …}，没变的段不重画 */
const { isEx, lone, isItem, hidesAnswer } = R;              /* 哪一段是条目、例题、解答：和导出共用，写在 render.js。lone：题型下面「题目」里的一道，各自收起 */
const { KINDS, isKind, CODE } = R;
const isFold = (k, p) => S.folds[k] !== undefined ? S.folds[k] :
  S.doc.structure ? nodes.get(k)?.stored || S.readRoles.get(k)?.kind === 'answer' : S.doc.sheet && !!p && (hidesAnswer(p) || lone(p));

/* 建议里没变的头尾不重复显示；不在公式、粗体中间切开 */
function trim(a, b) {
  const even = s => [/(?<!\\)\$\$?/g, /\*\*/g, /`/g].every(r => (s.match(r) || []).length % 2 === 0) && (s.match(/\[/g) || []).length === (s.match(/\]/g) || []).length;
  const word = /[A-Za-z0-9\\]/;
  let p = 0, q = 0;
  while (p < a.length && p < b.length && a[p] === b[p]) p++;
  while (p && (!even(a.slice(0, p)) || (word.test(a[p - 1]) && (word.test(a[p] || '') || word.test(b[p] || ''))))) p--;
  while (q < a.length - p && q < b.length - p && a[a.length - 1 - q] === b[b.length - 1 - q]) q++;
  while (q && (!even(a.slice(a.length - q)) || (word.test(a[a.length - q]) && (word.test(a[a.length - q - 1] || '') || word.test(b[b.length - q - 1] || ''))))) q--;
  return [p, q];
}
const lineMd = s => R.line(s, S.id);                         /* 里面的位置是建议自己的，不是正文的 */
function sugParts(s) {
  const k = [s.old, s.new, s.pos && s.pos.s].join('\n');
  if (!(s._t && s._t.k === k)) s._t = { k, ...widen(s) };
  return s._t;
}
/* 只给了公式里的一截（例如 P \\land Q），就把两边补到整条公式，卡片上才画得出来 */
function widen(s) {
  let pre = '', suf = '';
  const p = s.pos && s.pos.unit !== null && s.pos.s !== undefined && partOf(s.pos.unit);
  if (p) {
    const a = fromCP(p.raw, s.pos.s), b = a + s.old.length;
    for (const m of R.part(p.raw, { level: p.level }).body.matchAll(/ data-s="(\d+)" data-e="(\d+)" data-(?:c=|a title)/g)) {
      const x = +m[1], y = +m[2];
      if (a > x && a < y) pre = p.raw.slice(x, a);
      if (b > x && b < y) suf = p.raw.slice(b, y);
    }
  }
  const A = pre + s.old + suf, B = pre + s.new + suf, [q, r] = trim(A, B);
  return { p: q - pre.length, q: r - suf.length, a: A.slice(q, A.length - r), b: B.slice(q, B.length - r) };
}
/* 纯粹改标签的建议 → 新标签；别的返回空 */
function labelIn(s) {
  const m = /^标签[：:][ \t]*(\S+)$/.exec(s.new.split('\n').at(-1).trim());
  return m && LABELS.includes(m[1]) && (/^标签[：:][ \t]*\S*$/.test(s.old.trim()) && !s.new.trim().includes('\n') || s.new === s.old + '\n' + m[0]) ? m[1] : '';
}
/* 改公式表里某一行的标签 */
function labelRow(s) {
  if (s.kind === 'delete' || !/^\s*(?:>\s*)*\|/.test(s.old)) return false;
  const t = sugParts(s); return LABELS.includes(t.b.trim()) && ['', ...LABELS].includes(t.a.trim());
}
/* 标签建议对着的那个标签按钮：条目的在标题旁，行的在那一行最后 */
function chipOf(s, n) {
  if (s.kind === 'delete' || s.state !== 'open' || !s.pos) return null;
  if (labelIn(s)) return n.hd.querySelector('.chip');
  if (s.pos.s === undefined || !labelRow(s)) return null;
  const raw = partOf(s.unit).raw, ln = raw.slice(0, fromCP(raw, s.pos.s)).split('\n').length - 1;
  const tr = [...n.bd.querySelectorAll('tr[data-l]')].find(r => +r.dataset.l.split(',')[0] === ln);
  return tr ? tr.querySelector('.chip') : null;
}
function inserts(p) {
  const out = [];
  for (const s of S.doc.suggestions) {
    if (s.unit !== p.key || s.kind === 'delete' || s.state !== 'open' || !s.pos || s.pos.s === undefined || labelIn(s) || labelRow(s)) continue;      /* 标签建议标在标签按钮上，不往正文里插字 */
    const d = sugParts(s), at = fromCP(p.raw, s.pos.s) + s.old.length - d.q;
    if (d.b.trim() && !/\n|\|/.test(d.b)) out.push({ at, html: `<ins class="no" data-g="${esc(s.id)}">${lineMd(d.b)}</ins>` });
  }
  return out;
}
function build(p) {
  const lv = p.level, el = h('section.pt.lv' + lv, { 'data-k': p.key }), hd = h('div.hd'), inn = h('div.in'), bd = h('div.bd'), kids = h('div.kids');
  if (lv) el.append(hd);
  el.append(inn); inn.append(bd, kids);
  return { el, hd, inn, bd, kids, sig: null };
}
/* 分开编号和标题，原有中文、公式和批注继续按原文偏移定位。 */
function cardTitle(t, p, role) {
  if (!role?.card) return;
  const leaf = t.firstElementChild, id = role.kind ? role.id : p.id;
  if (id && leaf?.hasAttribute('data-s') && leaf.childNodes.length === 1 &&
      leaf.firstChild.nodeType === 3 && leaf.textContent.startsWith(id)) {
    const start = Number(leaf.dataset.s), raw = leaf.textContent;
    const prefix = id + (raw.slice(id.length).match(/^[\s·:：]*/)[0]);
    const code = h('span.unit-id',{'data-s':start,'data-e':start+prefix.length},prefix);
    if (role.badge && !role.kind) code.classList.add('original-id');
    leaf.before(code);
    leaf.dataset.s = start+prefix.length;
    leaf.textContent = raw.slice(prefix.length);
    if (!leaf.textContent) leaf.remove();
  }
}
function fill(n, p) {
  const ed = S.drafts['p:' + p.key], ins = inserts(p), ask = S.doc.suggestions.filter(s => s.unit === p.key && s.state === 'open' && s.kind !== 'delete' && (labelIn(s) || labelRow(s)));
  const role = S.readRoles.get(p.key);
  const view = S.doc.structure, object = view?.by_key[p.key];
  const links = references(view, object);
  const sig = JSON.stringify([p.raw, p.label, role, p.locked, !!ed, ins, ask.map(s => s.id), S.doc.sheet, fresh(p),
    !!view, object?.valid, object?.range, object?.meta_range, object?.issue_ids, links]);
  if (n.sig === sig) return;
  n.sig = sig; n.el.classList.toggle('locked', !!p.locked); n.el.classList.toggle('fo', !!S.doc.sheet && (lone(p) || hidesAnswer(p) || !!role?.local));
  n.el.classList.toggle('unit-card', !!role?.card);
  if (role?.kind) n.el.dataset.kind = role.kind;
  else delete n.el.dataset.kind;
  if (role?.local) n.el.classList.add('fo');
  n.el.classList.toggle('unit-local', !!role?.local);
  n.el.classList.toggle('unit-group', !!role?.divider);
  const it = S.doc.sheet && isItem(p) ? R.own(p) : '';
  let r;
  try { r = R.part(p.raw, { f: S.id, level: p.level, label: it, ins, refs: S.refs, object }); } catch (e) { r = { head: esc(p.title), body: `<p class="def">这一段排版出错，下面是原文：</p><pre>${esc(p.raw)}</pre>` }; console.error(e); }
  const tools = h('span.tools.no', {}, !view && btn('编辑', () => edit(p.key), 'bare e'), p.level ? btn(wholeLabel(p.key), () => compose({ unit: p.key }), 'bare') : null,
    S.doc.sheet && (it && p.level === 3 || role?.group === '题目') ? btn('＋例题', () => addForm('example', p.key), 'bare e') : null, S.doc.sheet && (p.level === 2 && !S.doc.parts.some(isKind) || role?.group && p.title !== '题目') ? btn('＋条目', () => addForm('item', p.key), 'bare e') : null,
    S.doc.sheet && p.level === 3 && !p.id && CODE.test(p.title) && S.doc.parts.some(isKind) ? btn('＋', e => menu(e.currentTarget, [...KINDS.filter(k => k !== '题目').map(k => item('加' + k, () => addForm('item@' + k, p.key))), item('加题目', () => addForm('example', p.key))]), 'bare e', { title: '往这个题型里加一条', 'aria-haspopup': 'menu' }) : null,
    p.level && !view ? btn('⋯', e => {
      const {stamp} = S.doc;
      menu(e.currentTarget, [item('删除这一段', () => run('/api/delete', { unit: p.key, stamp },
        j => done('已删除', j.undo_id)), '连同它下面的小标题，可以撤销')]);
    }, 'bare e', { 'aria-label': '更多' }) : null);
  if (view) tools.prepend(...toolsFor(p.key, object));
  if (p.level) {
    n.fold = h('button.fold.no', { type: 'button', 'aria-label': '收起或展开', onclick: () => setFold(p.key, !n.inn.hidden) });
    n.cnt = h('span.cnt.no', { onclick: () => { const c = [...cards.values()].find(c => c.unit === p.key && !c.hid); if (n.inn.hidden) setFold(p.key, false); else if (c) pick(c); } });
    const t = h('h' + p.level, { html: r.head });
    cardTitle(t, p, role);
    if (object?.issue_ids?.length) t.append(h('span.issue-id.no',{},shortIssues(object.issue_ids)));
    t.addEventListener('dblclick', () => 0);
    n.hd.replaceChildren(...[n.fold, role?.badge && h('span.unit-type.no',{},role.badge), t, it && h('span', { html: R.chip(it, {}, undefined, true) }).firstChild, n.cnt, fresh(p) && h('span.new.no', { title: '点一下表示看过了', onclick: e => { seen(p); e.target.remove(); } }, fresh(p)), tools].filter(Boolean));
  }
  n.links?.remove();
  n.links = null;
  if (ed && !view) n.bd.replaceChildren(editor(p, ed));
  else if (p.key === 'front') n.bd.replaceChildren(h('details.front', {}, h('summary', {}, '文件信息'), h('pre', {}, p.raw.trim())));
  else {
    n.bd.innerHTML = r.body;
    if (links.length) {
      n.links = linkRow(links);
      n.bd.after(n.links);
    }
    if (!p.level && r.body.trim()) { tools.classList.add('top'); n.bd.append(tools); }
    media(n.bd);
  }
  for (const s of ask) { const b = chipOf(s, n); if (b) b.classList.add('ask'); }
}
export function media(bd) {
  draws(bd);
  bd.querySelectorAll('img').forEach(i => { i.addEventListener('load', later); i.addEventListener('error', () => { if (!i.dataset.p) return; i.replaceWith(h('span.ext', { 'data-s': i.dataset.s, 'data-e': i.dataset.e, 'data-a': '' }, `找不到图片：${i.dataset.p}`)); later(); }); });
}
function draws(root) {
  root.querySelectorAll('figure.tikz').forEach(async f => {
    const pre = S.masked ? '' : R.tikzPre(S.doc.parts);
    try { const j = await call('/api/tikz', { code: f.dataset.code, pre }); f.replaceChildren(h('img', { src: j.src, alt: 'LaTeX 图', onload: later })); } catch (e) { f.replaceChildren(h('pre.bad.no', {}, e.msg), h('pre', {}, f.dataset.code)); }
    later();
  });
}
/* AI 新加的条目标「新」，看过就不再标 */
const seenSet = () => { try { return new Set(JSON.parse(localStorage['seen:' + S.id] || '[]')); } catch (e) { return new Set(); } };
const fresh = p => { const m = p.id && S.doc.merged.find(m => m.unit === p.id && m.by !== 'user' && m.by !== 'tool'); return m && !seenSet().has(m.id) ? `${WHO[m.by] || m.by} 新加` : ''; };
function seen(p) { const s = seenSet(); S.doc.merged.filter(m => m.unit === p.id).forEach(m => s.add(m.id)); localStorage['seen:' + S.id] = JSON.stringify([...s]); }

function draw() {
  prepareCollect();
  if (S.masked) return maskedPage();
  document.body.classList.toggle('practice', !!S.doc.practice);
  const d = S.doc, focus = keepFocus();
  S.refs = R.refsOf(d.parts);
  const at = R.nest(d.parts, d.sheet);
  S.readRoles = R.cardRoles(d.parts, d.sheet, at, d.structure);
  docEl.classList.toggle('reader-v2', !!d.structure);
  const now = (d.structure ? 'v2' : d.sheet) + d.parts.map(p => p.level + p.key).join('\n');
  if (now !== S.shape) {
    unseat();
    nodes.forEach(n => { if (n.pinned) pinMethods(n,false); });
  }
  for (const p of d.parts) { if (!nodes.has(p.key)) nodes.set(p.key, build(p)); const n = nodes.get(p.key); n.el.className = n.el.className.replace(/\blv\d/, 'lv' + p.level); fill(n, p); }
  if (now !== S.shape) {                                     /* 段的顺序或层级变了：重新搭一遍，每段的内容沿用 */
    S.shape = now;
    const keys = new Set(d.parts.map(p => p.key));
    for (const k of [...nodes.keys()]) if (!keys.has(k)) { nodes.get(k).el.remove(); nodes.delete(k); }
    const top = document.createDocumentFragment();      /* 谁放在谁下面：和导出共用，写在 render.js */
    nodes.forEach(n => { n.kids.textContent = ''; n.ex = null; });
    d.parts.forEach((p, i) => {
      const n = nodes.get(p.key), up = at[i].up < 0 ? null : nodes.get(d.parts[at[i].up].key);
      let box = up ? up.kids : top;
      if (at[i].ex) {                                        /* 一个条目的例题放进同一个可收起的板块 */
        if (!up.ex) {
          const key = 'ex:' + up.el.dataset.k, b = h('div.exb', {}), t = h('button.exh', { type: 'button', onclick: () => setFold(key, !b.hidden) });
          up.ex = { t, b, key };
          up.kids.append(h('div.exs', {}, t, b));
        }
        box = up.ex.b;
      }
      box.append(n.el);
    });
    docEl.replaceChildren(h('div' + (R.deep(d.parts, d.sheet) ? '.deep' : ''), {}, top));
  }
  if (d.structure || S.hasMethods) methods(nodes,{layout,compose,cardTitle,media});
  S.hasMethods = !!d.structure;
  if (!d.structure) for (const f of Object.keys(S.drafts)) if (f.startsWith('add:')) placeForm(f);
  compareAnswer();
  lookMarks();
  syncSplit();
  folds(); marks(); outline(); syncCards(); head(); notices(); renderCollect(); focus();
  referenceHints(nodes);
  markSplit();
  refreshPeek();
  layout();
}
function keepFocus() {
  const a = document.activeElement;
  const live=a?.closest('.live-editor')?.editor;
  if (live && a.dataset.d) {
    const k=a.dataset.d, {from,to}=live.selection();
    return ()=>{
      const next=document.querySelector(`[data-d="${CSS.escape(k)}"]`)?.closest('.live-editor')?.editor;
      if (next && (next!==live||!a.matches(':focus'))) next.focus(Math.min(from,next.value.length),Math.min(to,next.value.length));
    };
  }
  if (!a || !/^(TEXTAREA|INPUT)$/.test(a.tagName) || !a.dataset.d) return () => {};
  const k = a.dataset.d, s = a.selectionStart, e = a.selectionEnd;
  return () => { const b = document.querySelector(`[data-d="${CSS.escape(k)}"]`); if (b && b !== document.activeElement) { b.focus({ preventScroll: true }); try { b.setSelectionRange(s, e); } catch (x) { /* 不支持就算了 */ } } };
}

/* ---- 读到哪里：刷新、换文件、收起、按标签看，都停在原来那一段 ---- */
const visible = n => n && n.hd.isConnected && !n.el.classList.contains('topic-up') && !n.el.closest('.off,.topic-out,.collect-out') && !n.el.parentElement.closest('[hidden]');
function here(lim) {                                         /* 正在读的是哪一段（窗口上方三分之一处），它现在在什么高度 */
  if (S.split || S.masked || !S.doc || scrollY < 40) return null;
  let a = null;
  for (const p of S.doc.parts) { const n = p.level && nodes.get(p.key); if (!visible(n)) continue; const y = n.el.getBoundingClientRect().top; if (a && y > (lim ?? Math.max(bar.offsetHeight + 90, innerHeight * .35))) break; a = { k: p.key, y }; }
  return a || { px: scrollY };                               /* 一个标题都没有的文件 */
}
function back(a) {
  if (!a) return;
  if (a.px !== undefined) return void scrollTo(0, a.px);
  const i = S.doc.parts.findIndex(p => p.key === a.k);
  for (let j = i; j >= 0; j--) {
    const n = S.doc.parts[j].level && nodes.get(S.doc.parts[j].key);
    if (!visible(n)) continue;
    const y = j === i ? a.y : Math.max(a.y, bar.offsetHeight + 14);
    scrollTo(0, n.el.getBoundingClientRect().top + scrollY - y); S.stay = { k: S.doc.parts[j].key, y, at: scrollY, end: Date.now() + 4000 };
    return;
  }
}
function stay() {                                           /* 图和字体晚一点才到，把内容往下推：刚跳到的地方跟着回到原位 */
  const s = S.stay, n = s && S.doc && nodes.get(s.k);
  if (!s) return;
  if (!visible(n) || Date.now() > s.end || Math.abs(scrollY - s.at) > 3) { S.stay = null; return; }
  const d = n.el.getBoundingClientRect().top - s.y;
  if (Math.abs(d) > 2) { scrollBy(0, d); s.at = scrollY; if (S.hold) S.hold.y = scrollY; if (S.home) S.home.y = scrollY; if (S.fold) S.fold.y = scrollY; }
}
const saveAt = () => { if (S.id && S.doc && !S.masked) try { const a = S.split?.at || here(); if (a) sessionStorage['at:' + S.id] = JSON.stringify(a); else delete sessionStorage['at:' + S.id]; } catch (e) { /* 记不住就算了 */ } };
function resume() {
  let a = null; try { a = JSON.parse(sessionStorage['at:' + S.id] || 'null'); } catch (e) { /* 没有 */ }
  const n = a && nodes.get(a.k);
  if (n) { unfold(n.hd); if (n.inn.hidden && a.y < 0) setFold(a.k, false); layout(); }
  if (!n && !(a && a.px !== undefined)) return false;
  back(a); return true;
}

/* ---- 收起 / 展开 ---- */
function folds() {
  if (S.masked) return;
  for (const p of S.doc.parts) {
    const n = nodes.get(p.key);
    if (n.fold) {
      const group = S.readRoles.get(p.key)?.divider || (!!p.key && p.key === S.study?.page);
      const c = !group && isFold(p.key, p), empty = !n.bd.childNodes.length && !n.kids.childNodes.length;
      n.fold.hidden = !!group;
      if (n.pinned || n.el.dataset.kind === 'point') pinMethods(n, c && !S.split && n.el.dataset.kind === 'point');
      const name = R.readingName(p,S.readRoles);
      n.fold.setAttribute('aria-label',(c ? '展开' : '收起')+name);
      n.inn.hidden = c; n.fold.setAttribute('aria-expanded', String(!c)); n.fold.style.visibility = empty ? 'hidden' : '';
    }
    if (n.ex) { const c = S.folds[n.ex.key] !== false; n.ex.b.hidden = c; n.ex.t.setAttribute('aria-expanded', String(!c)); }
  }
  if (!S.split) restrictPage();
}
function setFold(k, v) {
  S.folds[k] = v;
  const answer = S.doc.structure?.by_key[k]?.answer_key;
  if (v && answer) S.folds[answer] = true;
  if (v) for (const x of S.doc.parts) if (hidesAnswer(x) && S.doc.sheet && (k === 'ex:' + (x.key.split(/e\d+\//)[0]) || x.key.startsWith(k + '/'))) delete S.folds[x.key];     /* 收起例题时，里面的解答也一起收起 */
  if (!S.doc.sheet && !S.doc.structure) try { localStorage['fold:' + S.id] = JSON.stringify(S.folds); } catch (e) { /* 存不了就算了 */ }
  folds(); layout();
}
function foldAll(v) {
  const a = S.fold && Math.abs(scrollY - S.fold.y) < 3 ? S.fold.a : here();
  const block = S.study?.page;
  for (const p of S.doc.parts) {
    const n = nodes.get(p.key);
    if (block && (p.key === block || n.el.matches('.topic-up,.topic-out'))) continue;
    if (!S.readRoles.get(p.key)?.divider && (block ? p.level : p.level > (S.doc.sheet ? 2 : 1))) S.folds[p.key] = v;
    if (n.ex) S.folds[n.ex.key] = v;
  }
  folds(); layout(); back(a); S.fold = { a, y: scrollY };
}
function unfold(el) {
  for (let x = el.closest('[hidden]'); x; x = el.closest('[hidden]')) {
    const s = x.closest('.pt'), ex = x.classList.contains('exb');
    S.folds[ex ? 'ex:' + s.dataset.k : s.dataset.k] = false;
    x.hidden = false;
  }
  folds();
}
const settle = k => { S.stay = { k, y: nodes.get(k).el.getBoundingClientRect().top, at: scrollY, end: Date.now() + 4000 }; };
function reveal(k, then) {
  if (S.masked) return;
  revealCollected(k);
  closePeek();
  leaveSplit();
  scopeFor(k);
  const n = nodes.get(k);
  if (!n) return;
  if (n.el.closest('.off,.topic-out')) filter('');
  unfold(n.hd.isConnected ? n.hd : n.bd); if (n.inn.hidden && (n.stored || lone(partOf(k)))) setFold(k, false); layout();
  n.el.scrollIntoView({ block: 'center' }); if (n.el.offsetHeight > innerHeight * .7) scrollTo({ top: n.el.getBoundingClientRect().top + scrollY - bar.offsetHeight - 14 });
  S.hold = { k, y: scrollY }; S.at = null; spot(); settle(k);
  n.el.classList.remove('flash'); void n.el.offsetWidth; n.el.classList.add('flash');
  if (then) then(n);
}
function goto(id) {
  disarm();
  revealCollected(cards.get(id)?.unit, id);
  const c = cards.get(id);
  if (!c) return;
  if (focusCard(c)) return;
  leaveSplit();
  if (c.unit != null) scopeFor(c.unit);
  const u = c.unit != null && nodes.get(c.unit);
  if (u) { if (u.el.closest('.off')) filter(''); u.focusedHost = null; unfold(u.bd); }
  pick(c);
  const y = c.box ? c.box.top + stage.getBoundingClientRect().top : c.el.getBoundingClientRect().top;
  if (y < 90 || y > innerHeight - 160) { S.go = { id, end: Date.now() + 1800 }; scrollBy({ top: y - innerHeight * .35, behavior: 'smooth' }); }
  else aside(c);
}

/* ---------------------------------------------------------------- 左边的目录 */
const rows = () => R.toc(S.doc.parts, S.doc.sheet);          /* 目录里列哪些标题：两层一直在，第三层只列现在这一节的。规则和导出共用，写在 render.js */
function outline() {
  if (S.doc.practice || S.study?.page || S.doc.structure) { S.tocSig = ''; renderDirectory(); S.at = null; spot(); return; }
  toc.classList.remove('study-toc');
  const rs = S.doc.parts.length > 1 ? rows() : [], sig = S.id + JSON.stringify(rs.map(r => [r.p.key, r.p.title, r.d, S.readRoles.get(r.p.key)?.badge]));
  toc.dataset.n = rs.length;
  if (rs.length < 2) { toc.hidden = true; toc.textContent = ''; S.tocSig = ''; return; }
  if (S.tocSig === '') showToc(!slim.matches && localStorage.toc !== '0', true);
  if (sig !== S.tocSig) {
    S.tocSig = sig; let up = '';
    toc.replaceChildren(...rs.map(r => {
      const nm = R.tocName(r.p), badge = S.readRoles.get(r.p.key)?.badge;
      if (r.d < 2) up = r.d ? r.p.key : '';
      const row = btn('', () => { jump(r.p.key); if (slim.matches) showToc(false, true); }, `t${r.d}` + (r.name ? ' tn' : ''), { 'data-go': r.p.key, 'data-u': r.d > 1 ? up : '', title: R.readingName(r.p,S.readRoles) });
      row.append(...[nm.code && h('b', {}, nm.code), h('span', { html: lineMd(badge && !lone(r.p) ? R.readingName(r.p,S.readRoles) : nm.text) })].filter(Boolean));
      return row;
    }));
  }
  tocCounts();
  S.at = null; spot();
}
function showToc(on, quiet) {
  toc.hidden = !on || +toc.dataset.n < 2 || !S.doc; document.body.classList.toggle('toc', !toc.hidden);
  if (!quiet && !S.split && !slim.matches) try { localStorage.toc = on ? '1' : '0'; } catch (e) { /* 记不住就算了 */ }
  const b = bar.querySelector('.tocb'); if (b) b.setAttribute('aria-expanded', String(!toc.hidden));
  if (on && S.split) markSplit(true);
  if (S.doc && !quiet) { layout(); S.at = null; spot(); }
}
function spot() {                                           /* 现在看到哪一节 */
  if (S.split || toc.hidden || !S.doc || S.masked) return;
  let k = S.hold && Math.abs(scrollY - S.hold.y) < 3 ? S.hold.k : null;
  if (!k) { S.hold = null; for (const p of S.doc.parts) { const n = p.level && nodes.get(p.key); if (!n || n.el.classList.contains('topic-up') || n.el.closest('.off,.topic-out,.collect-out') || n.el.parentElement.closest('[hidden]')) continue; if (n.hd.getBoundingClientRect().top > bar.offsetHeight + 82) break; k = p.key; } }
  const all = [...toc.querySelectorAll('button[data-go]')]; if (!all.length) return; let b = all.find(b => b.dataset.go === k);
  if (!b && k) { const i = S.doc.parts.findIndex(p => p.key === k); for (let j = i; j >= 0 && !b; j--) b = all.find(b => b.dataset.go === S.doc.parts[j].key); }
  b = b || all[0];
  if (S.at === b.dataset.go) return;
  S.at = b.dataset.go;
  const sec = b.dataset.u || b.dataset.go;
  for (const x of all) { x.classList.toggle('on', x === b); x.classList.toggle('sec', x.dataset.go === sec && x !== b); x.classList.toggle('shut', !!x.dataset.u && x.dataset.u !== sec); if (x === b) x.setAttribute('aria-current', 'true'); else x.removeAttribute('aria-current'); }
  const r = b.getBoundingClientRect(), t = toc.getBoundingClientRect();
  if (r.top < t.top + 30 || r.bottom > t.bottom - 60) toc.scrollTop += r.top - t.top - t.height * .4;
}
function jump(k) {                                          /* 跳过去，标题停在最上面 */
  if (S.masked) return;
  if (k !== S.study?.page) revealCollected(k);
  closePeek();
  leaveSplit();
  scopeFor(k);
  const n = nodes.get(k);
  if (!n) return;
  n.focusedHost = null;
  if (n.el.closest('.off,.topic-out')) filter('');
  if (n.hd.isConnected) unfold(n.hd);
  if (n.inn.hidden) setFold(k, false); else layout();
  scrollTo({ top: Math.max(0, n.el.getBoundingClientRect().top + scrollY - bar.offsetHeight - 14) });
  S.hold = { k, y: scrollY }; S.at = null; spot(); settle(k);
  n.el.classList.remove('flash'); void n.el.offsetWidth; n.el.classList.add('flash');
}

/* ---- 标签 ---- */
const rowText = tr => [...tr.cells].filter(c => !c.classList.contains('lc')).map(c => c.textContent).join('|');
function setShown(l, added) {                                 /* 按现在的标签，定下显示哪些条目和表格行。added：只看这几段，对得上的加进已经显示着的里面 */
  const was = S.shown, trs = p => [...nodes.get(p.key).bd.querySelectorAll('tr[data-lab]')], k = R.keep(S.doc.parts, l, p => trs(p).map(r => r.dataset.lab)), rows = new Set(added ? was.rows : []);
  for (const p of S.doc.parts) if (!added || added.has(p.key)) if (k.items.has(p.key)) trs(p).filter(r => k.row(r.dataset.lab)).forEach(r => rows.add(p.key + rowText(r)));
  S.shown = { items: k.items, rows };
  if (added) S.shown.items = new Set([...was.items, ...[...k.items].filter(x => added.has(x))]);
}
function filter(l) {
  const still = S.home && Math.abs(scrollY - S.home.y) < 3, a = still ? S.home.a : here();      /* 看完标签没滚动过：回到原来读的地方 */
  S.filter = l; S.shown = null;
  if (l) {                                                 /* 按现在的标签定一次；之后改了标签的先变灰，不马上消失。留下什么的规则在 render.js 的 keep，和导出共用 */
    setShown(l);
  }
  if (S.study?.page && !S.masked) restrictPage();
  marks(); updateHead(); layout(); if (a) back(a); else if (still) scrollTo(0, 0);
  S.home = l ? { a, y: scrollY } : null; S.at = null; spot();
  const hid = S.doc.comments.filter(c => c.status !== 'resolved' && !c.mark && c.pos.unit != null && nodes.get(c.pos.unit).el.closest('.off')).length;
  if (l && hid) toast(`另外有 ${hid} 条批注在没显示的条目里`);
}
function marks() {
  if (S.shown && S.added?.size) {
    setShown(S.filter, S.added);      /* 新来的条目对得上就一起显示，页底的可达块也跟着变。 */
    if (S.study?.page && !S.masked) restrictPage();
  }
  S.added = null;
  const f = S.shown, l = S.filter, off = f ? R.keep(S.doc.parts, l, null, f.items).off : null;
  for (const p of S.doc.parts) {
    const n = nodes.get(p.key), it = isItem(p);
    n.el.classList.toggle('off', !!f && off.has(p.key));
    const rs = [...n.bd.querySelectorAll('tr[data-lab]')];
    n.el.classList.toggle('stale', !!f && it && !rs.length && R.own(p) !== l);
    rs.forEach(r => { r.classList.toggle('off', !!f && !f.rows.has(p.key + rowText(r))); r.classList.toggle('stale', !!f && r.dataset.lab !== l); });
  }
  nodes.forEach(n => { if (n.ex) n.ex.t.parentElement.hidden = !!f && [...n.ex.b.children].every(c => c.classList.contains('off')); });      /* 里面的例题一道都不显示：「例题 N 道」那一条也不要 */
  if (!S.doc.practice && !S.study?.page) toc.querySelectorAll('[data-go]').forEach(b => { const n = nodes.get(b.dataset.go); b.hidden = !!n && !!n.el.closest('.off,.topic-out'); });
}
function labelMenu(chip) {
  const p = partOf(chip.closest('.pt').dataset.k), row = chip.dataset.row === undefined ? null : +chip.dataset.row, cur = chip.textContent;
  const set = v => run('/api/label', { unit: p.key, value: v, row, base: p.hash });
  menu(chip, [...LABELS.map(l => item(l, () => set(l), '', l === cur && !chip.classList.contains('weak'))), row !== null && item('跟着条目走', () => set(''), `现在条目是「${LABELS.includes(p.label) ? p.label : '待定'}」`)]);
}

/* ---- 数标签、过标签 ----
   每个标签有几条、几行，是服务数好放在 S.doc.counts 里的（mdnote_ops.label_counts），页面只管显示，不自己数；按标签看时留下什么，仍然只由 render.js 的 keep 定。
   过标签：一条一条看还是待定的条目。它自己什么都不定：每一次改标签都是你点的或者按的，一次一条，每一次都能撤销；AI 的标签建议在你点「接受」以前只是建议。哪里都没有一次定好几条的按钮。
   这一轮在这里定过的条目留在队里，「上一条」回得到它，还能改；它们不算在「待定 N 条」里。 */
const sayCounts = n => LABELS.map(l => `${l} ${n[l]}`).join(' · ');
function countOn(l) {                                        /* 顶栏「全部 / 必抄 / 待定 / 可删」上的数，和鼠标停上去时的说明 */
  const c = S.doc.counts;
  if (!c) return {};
  const sum = o => LABELS.reduce((a, x) => a + o[x], 0), rows = sum(c.rows);
  if (!l) return { 'data-n': sum(c.items), title: `条目一共 ${sum(c.items)} 条。` + (rows ? `表格里能单独带标签的行有 ${rows} 行，其中自己写了标签的 ${sum(c.rows_own)} 行，别的跟着条目。` : '') };
  return { 'data-n': c.items[l], title: `自己是「${l}」的条目有 ${c.items[l]} 条。` + (rows ? `表格行算下来是「${l}」的有 ${c.rows[l]} 行，其中自己写了「${l}」的 ${c.rows_own[l]} 行。` : '') + (c.shown[l] !== c.items[l] ? `按「${l}」看时显示 ${c.shown[l]} 条：条目里有一行是这个标签，整条就显示。` : '') };
}
function tocCounts() {                                       /* 目录里每个模块、题型后面：还有几条待定。鼠标停上去看三个数 */
  const by = new Map(((S.doc.counts || {}).groups || []).map(g => [g.key, g.items]));
  for (const b of toc.querySelectorAll('button[data-go]')) {
    const p = partOf(b.dataset.go), n = by.get(b.dataset.go);
    if (!p) continue;
    if (n && n[LABELS[1]]) b.dataset.n = n[LABELS[1]]; else delete b.dataset.n;
    b.title = R.readingName(p,S.readRoles) + (n ? '\n' + sayCounts(n) : '');
  }
}

export { nodes, lone, isItem, hidesAnswer, isKind, lineMd, sugParts, labelIn, labelRow, chipOf, draws, draw, keepFocus, here, back, stay, saveAt, resume, folds, setFold, foldAll, reveal, goto, showToc, spot, jump, filter, labelMenu, countOn };

export function initReader({on, resize}) {
  for (const t of ['pointerdown','focusin']) on(docEl,t,e=>{
    const el = e.target.closest('.method-store');
    const n = el && nodes.get(el.dataset.k);
    if (n?.focusedHost) { n.focusedHost = null; later(); }
  });
  for (const t of ['wheel', 'keydown', 'mousedown', 'touchstart']) on(window, t, () => { S.stay = S.go = null; }, { passive: true, capture: true });
  S.shape = '';
  history.scrollRestoration = 'manual';
  on(window, 'pagehide', saveAt); on(window, 'scrollend', () => { S.go = null; });
  S.spotRaf = 0; S.tocSig = '';
  resize(bar, () => document.documentElement.style.setProperty('--bh', bar.offsetHeight + 'px'));      /* 窄窗口里顶栏会变成两三行 */
}
