import { armCard, proof, preview, removeComment } from './ui-approval.js';
import { commentBadge } from './ui-collect.js';
import { R, $, bar, stage, docEl, side, wires, bands, WHO, S, narrow, h, btn, toCP, fromCP, partOf, composing, when, moving, toast } from './ui-base.js';
import { call, drawn, use, act, sayErr, run, draft, sent, refresh, off } from './ui-session.js';
import { next, menu, item, modifier, shortcut } from './ui-bar.js';
import { nodes, isItem, sugParts, labelIn, labelRow, chipOf, draws, draw, keepFocus } from './ui-reader.js';
import { restore } from './ui-editor.js';
import { hostFor, unitFor, visibleHosts, hostCounts, wholeLabel } from './ui-structure.js';

function glyphs(leaf) {                                     /* 公式里每个画出来的字，对应 LaTeX 的哪一段 */
  if (leaf._g !== undefined) return leaf._g;
  const syms = leaf.dataset.c ? R.symbols(leaf.dataset.t, leaf.classList.contains('disp')) : null, chars = [], w = document.createTreeWalker(leaf, NodeFilter.SHOW_TEXT);
  let t;
  while ((t = w.nextNode())) for (let i = 0; i < t.length; i++) if (t.data[i] !== '\u200b') chars.push([t, i]);
  if (!syms) return (leaf._g = { chars, syms: null });
  let n = 0;
  const out = syms.map(s => { const a = n; n += s.g.length; return { s: +leaf.dataset.c + s.s, e: +leaf.dataset.c + s.e, a, b: n }; });
  return (leaf._g = { chars, syms: n === chars.length ? out : null, lo: Math.min(...out.map(m => m.s)), hi: Math.max(...out.map(m => m.e)) });
}
const ATOM = 'img[data-s],figure[data-s],.html[data-s],.ext[data-s],.bad[data-s]';
function source(r) {                                        /* 网页上的选区 → {unit, s, e, view} */
  let unit = null, s = Infinity, e = -1, more = false;
  const root = r.commonAncestorContainer, box = root.nodeType === 1 ? root : root.parentElement;
  let host;
  const add = (pt, a, b) => {
    if (!pt || more) return;
    if (!host) { host = pt; unit = unitFor(pt); }
    if (pt !== host) { more = true; return; }
    s = Math.min(s, a); e = Math.max(e, b);
  };
  const w = document.createTreeWalker(box, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, n => n.nodeType === 1 ? (n.hidden || n.classList.contains('no') || n.classList.contains('ed') ? NodeFilter.FILTER_REJECT : n.matches(ATOM) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP) : NodeFilter.FILTER_ACCEPT);
  const self = root.nodeType === 3 || (root.nodeType === 1 && root.matches(ATOM));      /* 选区就在一张图里 */
  for (let t = self ? root : w.nextNode(); t; t = self ? null : w.nextNode()) {
    if (!r.intersectsNode(t) || (t.nodeType === 3 && t.parentElement.closest('.no,.ed'))) continue;
    const el = t.nodeType === 1 ? t : t.parentElement, leaf = el.closest('[data-s]'), pt = hostFor(el);
    if (t.nodeType === 1) { add(pt, +t.dataset.s, +t.dataset.e); continue; }
    const a = t === r.startContainer ? r.startOffset : 0, b = t === r.endContainer ? r.endOffset : t.length;
    if (b <= a || !t.data.slice(a, b).trim()) continue;
    if (!leaf) { const l = el.closest('[data-l]'), p = pt && partOf(unitFor(pt)); if (l && p) { const [x, y] = l.dataset.l.split(','), ls = p.raw.split('\n'); add(pt, ls.slice(0, +x).join('\n').length + (+x ? 1 : 0), ls.slice(0, +y).join('\n').length); } continue; }
    const S0 = +leaf.dataset.s, E0 = +leaf.dataset.e;
    if (leaf.dataset.a !== undefined) add(pt, S0, E0);
    else if (leaf.classList.contains('tex')) {
      const g = glyphs(leaf), i = g.chars.findIndex(c => c[0] === t && c[1] >= a), j = g.chars.findLastIndex(c => c[0] === t && c[1] < b);
      if (i < 0 || j < i) continue;
      const y = g.syms && g.syms.filter(m => m.a <= j && m.b > i);
      if (y && y.length) add(pt, Math.min(...y.map(m => m.s)), Math.max(...y.map(m => m.e))); else add(pt, S0, E0);
    } else add(pt, S0 + a, S0 + b);
  }
  if (unit === null || e <= s) return null;
  const p = partOf(unit);
  if (!p) return null;
  /* 整条公式都选中了，就连两边的 $ 一起算 */
  const formulas = [...host.querySelectorAll('.tex')].filter(l=>hostFor(l)===host && l._g?.syms);
  formulas.forEach(l => { const g = l._g; if (s === g.lo) s = +l.dataset.s; if (e === g.hi) e = +l.dataset.e; });
  /* 只选了公式的头或尾：把落单的 $ 还回去 */
  formulas.forEach(l => { const a = +l.dataset.s, b = +l.dataset.e, g = l._g; if (s === a && e < g.hi && e > a) s = g.lo; if (e === b && s > g.lo && s < b) e = g.hi; });
  while (s < e && /\s/.test(p.raw[s])) s++;
  while (e > s && /\s/.test(p.raw[e - 1])) e--;
  const view = more ? p.raw.slice(s,e) : r.toString();
  return e > s ? { unit, s, e, more, view: view.replace(/\u200b/g, '').replace(/\s+/g, ' ').trim().slice(0, 400) } : null;
}
function ranges(unit, s, e, n=nodes.get(unit)) {             /* 原文的位置 → 网页上的字（或图） */
  const out = [];
  if (!n) return out;
  for (const root of [n.hd, n.bd]) for (const l of root.querySelectorAll('[data-s]')) {
    const a = +l.dataset.s, b = +l.dataset.e;
    if (b <= s || a >= e || (l.parentElement.closest('[data-s]') && !l.matches(ATOM))) continue;
    if (l.matches(ATOM)) { out.push(l); continue; }
    const r = document.createRange(); r.leaf = l;
    if (l.classList.contains('tex')) {
      const g = glyphs(l), y = g.syms && (s > g.lo || e < g.hi) ? g.syms.filter(m => m.s < e && m.e > s) : null;
      if (y && y.length) { const p = g.chars[y[0].a], q = g.chars[y.at(-1).b - 1]; r.setStart(p[0], p[1]); r.setEnd(q[0], q[1] + 1); } else r.selectNodeContents(l);
    } else if (l.dataset.a !== undefined) r.selectNodeContents(l);
    else { const t = l.firstChild; if (!t) continue; r.setStart(t, Math.max(0, s - a)); r.setEnd(t, Math.min(t.length, e - a)); }
    out.push(r);
  }
  return out;
}

/* ---- 高低一致的底色：每一行只看这一行的整体高度，普通行一律用同一个高度 ---- */
let STD = 24;
function rects(node) {
  const out = [], w = document.createTreeWalker(node.commonAncestorContainer || node, NodeFilter.SHOW_TEXT), g = document.createRange();
  for (let t = w.currentNode.nodeType === 3 ? w.currentNode : w.nextNode(); t; t = w.nextNode()) {
    if (node.intersectsNode && !node.intersectsNode(t)) continue;
    const a = t === node.startContainer ? node.startOffset : 0, b = t === node.endContainer ? node.endOffset : t.length;
    if (b <= a || !t.data.slice(a, b).replace(/[\u200b\s]/g, '')) continue;
    g.setStart(t, a); g.setEnd(t, b);
    for (const q of g.getClientRects()) if (q.width >= 1 && q.height >= 2) out.push(q);
  }
  return out;
}
const lineCache = new Map();
function linesOf(block) {
  let L = lineCache.get(block);
  if (L) return L;
  L = [];
  for (const q of rects(block).sort((a, b) => a.top - b.top)) {
    const l = L.at(-1);
    if (l && q.top < l.b - 3) { l.b = Math.max(l.b, q.bottom); l.t = Math.min(l.t, q.top); } else L.push({ t: q.top, b: q.bottom });
  }
  lineCache.set(block, L);
  return L;
}
function measure() {
  const p = h('p', { style: 'visibility:hidden;position:absolute;white-space:nowrap', html: `汉字 Ag ¬ ∀ ${R.tex('\\neg\\forall x_1\\,P(x)')}` });
  docEl.append(p);
  const q = rects(p);
  if (q.length) STD = Math.round(Math.max(...q.map(r => r.bottom)) - Math.min(...q.map(r => r.top))) + 1;
  p.remove();
}
const BLOCK = 'p,li,td,th,h1,h2,h3,h4,h5,h6,pre,.mb,.html,blockquote';
const WIDE = '.mb,.tw,pre';                                /* 会左右滚动的框 */
function band(rs) {
  const o = stage.getBoundingClientRect(), out = [], clip = new Map();
  const inside = (el, a, b) => { const w = el.closest(WIDE); if (!w) return [a, b]; if (!clip.has(w)) { const q = w.getBoundingClientRect(); clip.set(w, [q.left - o.left, q.right - o.left]); } const [l, r] = clip.get(w); return [Math.max(a, l), Math.min(b, r)]; };
  for (const r of rs) {
    if (r.nodeType === 1) { const q = r.getBoundingClientRect(); if (q.width) out.push({ l: q.left - o.left - 2, r: q.right - o.left + 2, t: q.top - o.top - 2, b: q.bottom - o.top + 2, img: true }); continue; }
    const block = r.leaf.closest(BLOCK) || r.leaf, L = linesOf(block);
    for (const q of rects(r)) {
      const y = (q.top + q.bottom) / 2, l = L.find(l => y >= l.t && y <= l.b) || { t: q.top, b: q.bottom };
      const e = out.find(x => x.line === l), [x0, x1] = inside(r.leaf, q.left - o.left, q.right - o.left);
      if (x1 - x0 < 1) continue;
      if (e) { e.l = Math.min(e.l, x0); e.r = Math.max(e.r, x1); continue; }
      const c = (l.t + l.b) / 2 - o.top, H = Math.max(STD, l.b - l.t);
      out.push({ line: l, l: x0, r: x1, t: c - H / 2, b: c + H / 2 });
    }
  }
  // ranges 每次只取同一正文或题内方法，整组共用一个栏的可见矩形。
  const pane=S.split && (rs[0]?.leaf || rs[0])?.closest('.split-pane');
  if (pane) {
    const q=pane.getBoundingClientRect();
    return out.filter(b=>{
      b.t=Math.max(b.t,q.top-o.top);
      b.b=Math.min(b.b,q.bottom-o.top);
      b.l=Math.max(b.l,q.left-o.left);
      b.r=Math.min(b.r,q.right-o.left);
      return b.t<b.b && b.l<b.r;
    });
  }
  return out;
}

/* ---------------------------------------------------------------- 「查过」和批注上的快捷标签
   「查过」：翻到这一条（或公式表的这一行）查了一次，就点一下。只记次数和日期，不改正文，所以「编辑」关着也能点。
   按钮的位置一直留着：没记过的时候看不见，鼠标移上来才出现。所以它出现、数字变多，都不会把字挤走，标题那一行也不会变高。
   哪里能记、记了几次、是哪几天，都是服务器算好放在 S.doc.looks 里的；快捷标签有哪几个在 S.doc.tags 里。
   S.doc.looks_lost：编号还在、却对不上的次数（这一条的标题在工具外面换过，或者表格的那一行不在了）。不算在数字里，只在条目的悬停提示里说一声。 */
const lookOf = (unit, line) => (S.doc.looks || []).find(l => l.unit === unit && (line === null ? l.row === null : l.line === line));
function lookSet(b, unit, line) {
  const l = lookOf(unit, line), n = l ? l.n : 0, text = n ? '查过 ' + n : '查过', days = n ? l.days.slice(-10) : [], off = line === null && (S.doc.looks_lost || {})[unit] || 0;
  const tip = (n ? `查过 ${n} 次：${l.days.length > days.length ? `更早的还有 ${l.days.length - days.length} 天，最近是 ` : ''}${days.map(([d, k]) => d + (k > 1 ? `（${k} 次）` : '')).join('、')}。又查了一次，就再点一下` : '翻到这里查了一次，就点一下：只记次数和日期，不改正文')
    + (off ? `。另有 ${off} 次是以前记在这个编号下面的，现在对不上了（标题换过，或者表格里的那一行不在了），没有算进来；记录没有丢，让 AI 运行 mdnote lookups 能看到` : '');
  if (b.textContent !== text) b.textContent = text;
  if (b.title !== tip) b.title = tip;
  b.classList.toggle('has', n > 0);
}
const lookBtn = (unit, line) => h('button.lk.no', { type: 'button', onclick: e => { if (e.detail) e.currentTarget.blur(); look(unit, line); } });      /* 用鼠标点的：键盘焦点不留在上面，不然接着按空格会再记一次 */
function lookMarks() {                                       /* 每次画完正文都补一遍：条目的放在标题那一行的右边，表格行的放在那一行的标签旁边 */
  for (const p of S.doc.parts) {
    const n = nodes.get(p.key);
    if (!n || !isItem(p)) continue;
    let b = n.hd.querySelector(':scope > .lk');
    if (!b) { b = lookBtn(p.key, null); const t = n.hd.querySelector(':scope > .tools'); if (t) t.before(b); else n.hd.append(b); }
    lookSet(b, p.key, null);
    for (const c of n.bd.querySelectorAll('td.lc > .chip[data-row]')) {
      let r = c.parentElement.querySelector('.lk');
      if (!r) { r = lookBtn(p.key, +c.dataset.row); c.after(r); }
      lookSet(r, p.key, +c.dataset.row);
    }
  }
}
async function look(unit, line) {
  let j;
  try { j = await act('/api/look', line === null ? { unit } : { unit, row: line, base: partOf(unit).hash }); } catch (e) { sayErr(e); if (e.status === 409) refresh(); return; }
  const l = lookOf(unit, line);
  $('#toast').querySelectorAll('[data-lk]').forEach(e => e.drop());      /* 只留最近一条的「撤销」 */
  const off = () => run('/api/unlook', { id: j.id }, () => toast('这一次不算了')), t = toast(`记下了：${unit}${l && l.row ? `「${l.row}」这一行` : ''} 查过一次`, '撤销', off);
  t.dataset.lk = j.id; t.dataset.at = j.undo_id || ''; t.back = () => { t.drop(); off(); };
}
/* ⌘Z 撤销的是最近做的那一件事：刚点的「查过」的提示还在，之后又没有改过正文，撤的就是这一次「查过」，不去动更早改的正文 */
const lastLook = () => { const t = S.doc && $('#toast').querySelector('[data-lk]'); return t && t.dataset.at === (S.doc.undo_id || '') ? t : null; };
/* 三个快捷标签：点一下选上，再点一下去掉，可以选几个。has() 现在选了哪些；flip(名字, 按钮) 点了以后做什么 */
const tagBar = (has, flip) => h('div.tags', { role: 'group', 'aria-label': '快捷标签' }, (S.doc.tags || []).map(t => h('button.tg', { type: 'button', title: t.tip, 'aria-pressed': String(has().includes(t.name)), onclick: e => flip(t.name, e.currentTarget) }, t.name)));
const draftTags = k => (S.drafts[k] && S.drafts[k].tags) || [];
function newTags(c) {                                        /* 还没保存的批注：记在草稿里，和字一起存 */
  return tagBar(() => draftTags(c.id), (t, b) => {
    const now = draftTags(c.id), next = now.includes(t) ? now.filter(x => x !== t) : [...now, t];
    draft(c.id, { tags: next }); b.setAttribute('aria-pressed', String(next.includes(t)));
    c.el.querySelector('textarea')?.focus({ preventScroll: true });
  });
}
function cardTags(d, on) {                                   /* 已经保存的批注：平时只显示选了的；点开这张卡片，三个都在，随时添上或去掉 */
  const has = d.tags || [];
  if (on) return tagBar(() => has, t => run('/api/tag', { to: d.id, tag: t, on: !has.includes(t) }));
  return has.length ? h('div.tags', {}, has.map(t => h('span.tg', {}, t))) : null;
}

/* ---------------------------------------------------------------- 批注卡 */
const cards = new Map();
const row = s => labelRow(s) ? (partOf(s.unit) || {}).label || '待定' : '';      /* 这一行没写标签时，跟着条目 */
const hasReason = s => !!S.drafts['b:' + s.id]?.text;
function wanted() {
  const d = S.doc, out = [];
  for (const [k, x] of Object.entries(S.drafts)) if (k.startsWith('new:')) out.push({ id: k, kind: 'new', unit: x.lost && !partOf(x.unit) ? null : x.unit, s: x.lost ? undefined : x.s, e: x.e, sig: String(!!x.lost), data: x });
  for (const p of d.pending) out.push({ id: 'p:' + p.key, kind: 'pend', unit: p.key, sig: JSON.stringify(p), data: p });
  for (const s of d.suggestions) {
    const raw = s.pos.unit != null ? partOf(s.pos.unit).raw : '', at = s.pos.s === undefined ? undefined : fromCP(raw, s.pos.s), t = sugParts(s);
    out.push({ id: s.id, kind: 'sug', unit: s.pos.unit, s: at === undefined ? undefined : at + t.p, e: at === undefined ? undefined : Math.max(at + t.p, at + s.old.length - t.q), cut: s.state === 'open', sig: JSON.stringify([s, S.back === s.id, hasReason(s), row(s)]), data: s });
  }
  for (const c of d.comments) {
    const filter = S.study?.collect?.filter;
    const included = filter && d.collect?.comments[c.id]?.effective === filter;
    if (c.mark || (c.status === 'resolved' && !c.deleted_root && !S.done && !included)) continue;
    const raw = c.pos.unit != null ? partOf(c.pos.unit).raw : '';
    out.push({ id: c.id, kind: 'com', unit: c.pos.unit, s: c.pos.s === undefined ? undefined : fromCP(raw, c.pos.s), e: c.pos.e === undefined ? undefined : fromCP(raw, c.pos.e), sig: JSON.stringify([c, !!S.drafts['r:' + c.id], !!S.drafts['e:' + c.id], c.replies.map(r => !!S.drafts['e:' + r.id])]), data: c });
  }
  return out;
}
function syncCards() {
  const want = wanted(), ids = new Set(want.map(w => w.id));
  for (const [id, c] of cards) if (!ids.has(id)) { c.el.remove(); cards.delete(id); if (S.active === c) S.active = null; }
  for (const w of want) {
    let c = cards.get(w.id);
    const sig = w.sig + (c && c === S.active);
    if (!c) { c = { el: h('div.card') }; c.el.addEventListener('mouseup', e => { if (!e.target.closest('button,textarea,a,summary') && getSelection().isCollapsed && e.button === 0) { pick(c); armCard(c, accept); } }); cards.set(w.id, c); side.append(c.el); }
    Object.assign(c, w);
    if (c.drawn !== sig) paint(c, sig);
  }
}
function paint(c, sig) {
  const focus = keepFocus();
  c.drawn = sig || c.sig + (c === S.active);
  c.el.className = 'card ' + c.kind + (c === S.active ? ' on' : '') + (c.data.status === 'resolved' ? ' done' : '');
  c.el.replaceChildren(...VIEW[c.kind](c, c.data, c === S.active));
  commentBadge(c);
  c.el.querySelectorAll('textarea').forEach(grow);
  draws(c.el);
  c.el.querySelectorAll('img').forEach(i => { i.addEventListener('load', later); if (i.closest('.tx')) i.addEventListener('click', () => window.open(i.src, '_blank', 'noopener')); });
  focus();
}
const grow = t => { t.style.height = 'auto'; t.style.height = t.scrollHeight + 2 + 'px'; };
/* 打字框。k 是草稿的名字，save 在 ⌘Enter 时执行 */
function field(k, ph, save, cancel) {
  const thumbs = h('div.thumbs');
  const show = () => { const im = [...(S.drafts[k] && S.drafts[k].text || '').matchAll(/!\[[^\]]*\]\((images\/[^)\s]+)\)/g)].map(m => m[1]), now = im.join(); if (thumbs.dataset.n === now) return; thumbs.dataset.n = now; thumbs.replaceChildren(...im.map(p => h('img', { src: `/img?f=${S.id}&p=${encodeURIComponent(p)}&draft=1`, alt: '', onload: later }))); };
  const t = h('textarea', { rows: 1, placeholder: ph, 'aria-label': ph, 'data-d': k, value: (S.drafts[k] && S.drafts[k].text) || '',
    oninput: () => { draft(k, { text: t.value }); grow(t); show(); layout(); },
    onkeydown: e => {
      if (composing(e)) return;
      if (e.key === 'Enter' && (modifier(e) || e.ctrlKey)) { e.preventDefault(); save(); }
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (cancel) cancel(); else t.blur(); }
    } });
  t._save = save; show();
  return [t, thumbs];
}
const saving = new Set();
async function once(k, f) { if (saving.has(k)) return; saving.add(k); try { await f(); } catch (e) { const c = [...cards.values()].find(c => c.el.querySelector(`[data-d="${CSS.escape(k)}"]`)); if (c) { c.el.querySelector('.err')?.remove(); c.el.append(h('div.err', {}, e.msg || String(e))); layout(); } else toast(e.msg || String(e)); if (e.status === 409) refresh(); } finally { saving.delete(k); } }

const who = (m, ...x) => h('div.who', {}, h('span', {}, `${WHO[m.by] || m.by} · ${when(m.at)}`), ...x);
function words(m) {                                         /* 一条话；AI 给了精简版就先看精简版 */
  const stop = () => { const k = 'e:' + m.id, x = S.drafts[k]; draft(k, null); draw(); if (x && x.text.trim() && x.text !== m.text) toast('已放弃修改', '找回来', () => restore(k, x)); };
  if (S.drafts['e:' + m.id]) return h('div', {}, ...field('e:' + m.id, '改这条', () => saveEdit(m), stop), h('div.act', {}, btn('保存', () => saveEdit(m), 'main'), btn('取消', stop)));
  const tx = h('div.tx', { html: R.one(m.short || m.text, S.id) });
  if (!m.short) return tx;
  let full = false;
  return h('div', {}, tx, btn('看原话', e => { full = !full; tx.innerHTML = R.one(full ? m.text : m.short, S.id); e.target.textContent = full ? '看精简版' : '看原话'; draws(tx); layout(); }, 'bare'));
}
const saveEdit = m => once('e:' + m.id, async () => { const id = S.id, revision = S.drafts['e:' + m.id], t = revision.text; if (!t.trim()) throw { msg: '内容是空的' }; await call('/api/edit', { f: id, to: m.id, text: t }); sent(id, 'e:' + m.id, revision); await refresh(); });
function own(m, c) {
  return m.by === 'user' ? btn('⋯', e => { e.stopPropagation(); menu(e.currentTarget, [item('修改', () => { draft('e:' + m.id, { text: m.text }); S.active = c; draw(); c.el.querySelector(`[data-d="${CSS.escape('e:' + m.id)}"]`)?.focus(); }), m.status === 'open' && item('只给自己看', () => run('/api/ask', { to: m.id, ask: false }), '不用 AI 回答'), item('删除', () => removeComment(m.id))]); }, 'bare', { 'aria-label': '修改或删除' }) : null;
}
const lostNote = (c, d) => c.kind === 'com' && d.anchor && c.s === undefined ? h('div.act', {}, h('span.q', {}, `原来选的是「${(d.anchor.view || d.anchor.quote).slice(0, 80)}」，现在${{ deleted: '被删掉了', unsure: '有好几处像，拿不准是哪处', gone: '所在的段落不在了' }[d.pos.st] || '找不到了'}。`), btn('重新选位置', () => moving(d.id))) : c.kind === 'com' && d.pos.st === 'gone' ? h('div.q', {}, `说的是整段「${d.unit.replace(/ {2}（已删除）$/, '')}」，这一段已经不在了。`, btn('重新选位置', () => moving(d.id))) : null;

const VIEW = {
  new: (c, d) => [h('div.who', {}, h('span', {}, d.lost ? '原文变了，请重新选位置' : d.s === undefined ? wholeLabel(d.unit) : '新批注'), d.lost ? btn('重新选', () => moving(c.id), 'bare') : null),
    ...field(c.id, `打字、听写，或 ${shortcut}V 贴图`, () => saveNew(c.id), () => { if (!(S.drafts[c.id].text || '').trim() && !draftTags(c.id).length) { draft(c.id, null); draw(); } else c.el.querySelector('textarea').blur(); }),
    newTags(c),
    h('div.act', {}, btn('保存', () => saveNew(c.id), 'main', { title: '写给自己看的，AI 不会来回答' }), btn('问 AI', () => saveNew(c.id, true), '', { title: '保存，并且要 Claude 或 Codex 回答' }), btn('放弃', () => { const x = S.drafts[c.id]; draft(c.id, null); draw(); if ((x.text || '').trim() || (x.tags || []).length) toast('已放弃', '找回来', () => { draft(c.id, x); draw(); }); }), h('kbd', {}, `${shortcut}↩ 保存`))],
  com: (c, d, on) => {
    if (d.deleted_root) return [
      who(d, btn('找回来', () => run('/api/unremove', {to:d.id}), 'bare')), words(d),
      ...d.replies.map(r => h('div.re', {}, who(r), words(r))) ];
    const out = [who(d, d.status === 'answered' ? h('span.dot', { title: '有新回答，等你看' }) : null, d.status === 'open' ? h('span.tag', {}, '问 AI') : null, own(d, c), d.status === 'note' ? null : d.status === 'resolved' ? btn('重新打开', () => run('/api/state', { to: d.id, state: 'open' }), 'bare') : btn('✓', e => { e.stopPropagation(); run('/api/state', { to: d.id, state: 'resolved' }, () => toast('已解决', '撤销', () => run('/api/state', { to: d.id, state: 'open' }))); }, 'bare', { title: '解决了，收起来', 'aria-label': '标为已解决' })), lostNote(c, d),
      d.pos.st === 'changed' || d.was ? h('div.q', {}, `原来写的是「${(d.was || d.anchor.view || d.anchor.quote).slice(0, 80)}」`) : null,
      d.text || !(d.tags || []).length || S.drafts['e:' + d.id] ? words(d) : null, cardTags(d, on)];      /* 只点了快捷标签、没写字的：不画一条空话 */
    for (const r of d.replies) out.push(h('div.re', {}, who(r, own(r, c)), words(r)));
    if (on || S.drafts['r:' + d.id]) { const send = () => saveReply(d.id); out.push(h('div.re.in', {}, ...field('r:' + d.id, d.status === 'note' ? '再补一句…' : '回复…', send))); }
    if (on && d.status === 'note') out.push(h('div.act', {}, btn('问 AI', () => run('/api/ask', { to: d.id, ask: true }), 'bare', { title: '要 Claude 或 Codex 回答这一条' })));
    return out.filter(Boolean);
  },
  sug: (c, s, on) => {
    const t = sugParts(s), lab = s.kind !== 'delete' && labelIn(s), isRow = labelRow(s);
    const body = s.kind === 'delete' ? h('div', {}, `建议删掉整段「${s.unit}」`, s.pos.kids ? h('b', {}, `，连同下面的 ${s.pos.kids} 道例题`) : null) : lab || isRow ? h('div', {}, '标签：', h('del', {}, t.a.trim().replace(/^标签[：:]/, '') || (isRow ? `${row(s)}（跟着条目）` : '待定')), ' → ', h('ins', {}, t.b.trim().replace(/^标签[：:]/, '')))
      : h('div', {}, t.a.trim() ? h('div', {}, h('span.q', {}, '原文'), h('div.tx', { html: R.one(t.a, S.id) })) : null, t.b.trim() ? h('div', {}, h('span.q', {}, t.a.trim() ? '改成' : '加上'), h('div.tx', { html: R.one(t.b, S.id) })) : h('div.q', {}, '（删掉这几个字）'));
    if (s.state !== 'open') return [who(s), h('div.q', {}, `你退回的建议${s.reason ? `（你说：${s.reason}）` : ''}，对方回答了`), body,
      ...s.replies.map(r => h('div.re', {}, who(r, own(r, c)), words(r))),
      on || S.drafts['r:' + s.id] ? h('div.re.in', {}, ...field('r:' + s.id, '回复…', () => saveReply(s.id))) : null,
      h('div.act', {}, btn('知道了', () => run('/api/state', { to: s.id, state: 'resolved' }), 'main'))].filter(Boolean);
    const err = s.pos.st === 'gone' ? '这一段已经不在了' : s.pos.st === 'lost' ? '原文已经变了，对不上' : s.pos.st === 'twice' ? '原文现在出现了不止一次' : s.pos.locked ? '这一段在工具外被改过，先决定那处改动' : '';
    const noBack = () => { const x = S.drafts['b:' + s.id]; S.back = null; draft('b:' + s.id, null); draw(); if (x && (x.text || '').trim()) toast('已放弃', '找回来', () => { S.back = s.id; restore('b:' + s.id, x); }); };
    return [who(s), h('div.q', {}, lab || isRow ? '建议改标签' : '建议修改', s.why ? `：${s.why}` : ''), s.before === null || s.before === undefined ? null : h('div.q', {}, `重新提的。上次你退回时说：${s.before || '（没写原因）'}`), body, preview(s, true), err ? h('div.err', {}, err) : null,
      ...s.replies.map(r => h('div.re', {}, who(r, own(r, c)), words(r))),
      S.back === s.id ? h('div.re.in', {}, ...field('b:' + s.id, '哪里不对？可以不写', () => giveBack(s.id), noBack), h('div.act', {}, btn('退回', () => giveBack(s.id), 'main refuse'), btn('取消', noBack)))
        : h('div.act', {}, btn(c.twice ? '看过了，接受' : '接受', () => accept(c), 'main approve', { disabled: !!err || !!s.preview?.blocked }), btn(hasReason(s) ? '退回（有草稿）' : '退回', () => { S.back = s.id; S.active = c; draw(); c.el.querySelector('textarea')?.focus({ preventScroll: true }); }, 'refuse'), c.twice ? h('span.q', {}, '提出以后这一段又改过') : null)].filter(Boolean);
  },
  pend: (c, p) => [h('div.who', {}, h('span', {}, p.kind === 'missing' ? '这一段从文件里不见了' : '这一段在工具外被直接改过')), p.kind === 'missing' ? h('div.q', {}, '页面上还留着你认可的内容。') : h('div.dl', {}, diff(p.old, p.new)),
    h('div.act', {}, btn(p.kind === 'missing' ? '恢复' : '恢复原来的', () => run('/api/pending', { unit: p.key, keep: false, seen: { [p.key]: p.v } }), p.kind === 'missing' ? 'main' : ''), btn(p.kind === 'missing' ? '确实不要了' : '保留新的', () => run('/api/pending', { unit: p.key, keep: true, seen: { [p.key]: p.v } }), p.kind === 'missing' ? '' : 'main'))],
};
function diff(a, b) {                                       /* 按行比较，只列变了的行 */
  const A = a.trimEnd().split('\n'), B = b.trimEnd().split('\n'), n = A.length, m = B.length;
  if (n * m > 400000) return [h('div', {}, '改动很大，请打开文件对比')];
  const L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = [];
  for (let i = 0, j = 0; i < n || j < m;) if (i < n && j < m && A[i] === B[j]) { i++; j++; } else if (j >= m || (i < n && L[i + 1][j] >= L[i][j + 1])) out.push(h('div.d', {}, '− ' + A[i++])); else out.push(h('div.a', {}, '＋ ' + B[j++]));
  return out;
}
const saveNew = (k, ask) => once(k, async () => {
  const id = S.id;
  let n, j, revision;
  const send = async () => {
    const x = revision = S.drafts[k], p = partOf(x.unit);
    if (x.lost) throw { msg: '原文变了，先重新选一下位置' };
    const cp = x.s === undefined ? {} : { start: toCP(p.raw, x.s), end: toCP(p.raw, x.e), base: x.base, view: x.view };
    n = drawn; j = await call('/api/comment', { f: id, id: k.slice(4), unit: x.unit, text: x.text || '', ask: !!ask, tags: x.tags || [], ...cp });
  };
  if (!(S.drafts[k].text || '').trim() && !draftTags(k).length) { draft(k, null); return draw(); }
  try { await send(); } catch (e) {                          /* 这一段刚变过（多半是你自己刚改了它的标签）：换上新的内容，批注跟着找到新位置，再存一次。找不准的还是请你重新选 */
    if (e.code !== 'conflict' || S.id !== id) throw e;
    await refresh();
    if (S.id !== id || !S.drafts[k]) return;
    await send();
  }
  const same = sent(id, k, revision);
  if (!same && S.id === id && S.drafts[k]) {
    draft('e:' + j.id, {text: S.drafts[k].text});
    draft(k, null);
  }
  const was = same && S.active && S.active.id === k;
  if (await use(id, n, j.doc) && was && cards.get(j.id)) pick(cards.get(j.id));
});
const saveReply = id => once('r:' + id, async () => {
  const x = S.drafts['r:' + id], f = S.id, n = drawn;
  if (!x || !(x.text || '').trim()) return;
  const j = await call('/api/reply', { f, to: id, text: x.text });
  const same = sent(f, 'r:' + id, x);
  if (same && document.activeElement && document.activeElement.dataset.d === 'r:' + id) document.activeElement.blur();
  await use(f, n, j.doc);
});
async function accept(c) {
  if (S.masked || !c.el.isConnected || c.data.preview?.seen_base !== S.doc.stamp) return;
  const full = c.el.querySelector('.compare');
  if (!full?.open) { if (full) full.open = true; return; }
  const revision = S.drafts['b:' + c.id];
  try { await act('/api/decide', { to: c.id, ok: true, ...proof(c.data) }); if (revision && revision === S.drafts['b:' + c.id]) draft('b:' + c.id, null); } catch (e) { if (e.code === 'touched') { c.twice = true; paint(c); layout(); } else { sayErr(e); refresh(); } }
}
const giveBack = id => once('b:' + id, async () => { const revision = S.drafts['b:' + id], w = (revision || {}).text || ''; const f = S.id, n = drawn, j = await call('/api/decide', { f, to: id, ok: false, why: w, ...proof(cards.get(id)?.data) }); if (sent(f, 'b:' + id, revision) && S.back === id) S.back = null; await use(f, n, j.doc); });

/* ---- 摆放：当前这张对准自己的字，别的让开 ---- */
let raf = 0;
const later = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; layout(); }); };
function layout() {
  if (S.masked || !S.doc) return;
  lineCache.clear();
  const o = stage.getBoundingClientRect(), base = side.offsetTop, all = [...cards.values()], frag = [], paths = [];
  const count = new Map();
  for (const c of all) {
    const source = nodes.get(c.unit);
    const hosts = source && (c.kind==='com' || c.kind==='new') ? visibleHosts(source).filter(x=>!x.el.closest('.collect-out')) : [];
    const n = hosts[0] || source;
    c.bands = []; c.box = null; c.hid = false;
    if (c.el.classList.contains('collect-out')) { c.hid = true; continue; }
    if (!n) { c.box = { top: 0, l: 0, x: 0, y: 0, loose: true }; continue; }
    const tag = c.kind === 'sug' && chipOf(c.data, n), off = n.el.closest('.off,.topic-out,.collect-out') || n.el.classList.contains('topic-up');
    const rs = tag || c.s === undefined || c.kind === 'pend' ? [] : ranges(c.unit, c.s, c.e > c.s ? c.e : c.s + 1, n);
    const first = rs[0] && (rs[0].nodeType === 1 ? rs[0] : rs[0].leaf), at = tag || first || (n.hd.isConnected ? n.hd : n.bd);
    const shut = at.closest('[hidden]') || (at.closest('tr.off') ? at : null);
    if (off || shut) { c.hid = true; if (shut && !off && c.data.status !== 'resolved') for (let x = shut; x; x = x.parentElement && x.parentElement.closest('[hidden]')) { const s = x.closest('.pt'), k = x.classList.contains('exb') ? 'ex:' + s.dataset.k : s && s.dataset.k, v = count.get(k) || { com: 0, sug: 0, pend: 0, new: 0 }; v[c.kind]++; count.set(k, v); } continue; }
    if (narrow.matches && c.s === undefined && c.data.status !== 'resolved') { const v = count.get('=' + c.unit) || { com: 0, sug: 0, pend: 0, new: 0 }; v[c.kind]++; count.set('=' + c.unit, v); }      /* 窄窗口没有连线：说整段的，在标题旁写个数 */
    if (rs.length) c.bands = band(rs);
    if (c.cut && c.e <= c.s) c.bands = [];
    if (c.bands.length) { const z = c.bands.at(-1); c.box = { top: c.bands[0].t, f: c.bands[0].l, l: z.l, x: z.r, y: z.b }; }
    else if (first && first.closest(WIDE)) {               /* 选的那几个字滚到框外面去了：线停在框边上 */
      const q = first.closest(WIDE).getBoundingClientRect(); c.box = { top: q.top - o.top, l: q.left - o.left, x: q.right - o.left, y: q.bottom - o.top };
    } else if (!narrow.matches && ((c.kind === 'com' && c.data.pos.st === 'whole') ||
        (c.kind === 'new' && c.s === undefined && !c.data.lost))) {
      // 从本卡右边缘引线。只取子卡之前的高度，长卡也让输入框靠近入口。
      const q = n.el.getBoundingClientRect(), x = q.right - o.left;
      const child = n.embeds?.find(host => host.el.offsetHeight)?.el || n.kids;
      const end = child?.offsetHeight ? child.getBoundingClientRect().top : q.bottom;
      const y = q.top - o.top + Math.min((end - q.top) / 2, innerHeight / 4);
      c.box = { top: y - 12, l: x, x, y, edge: true };
    } else {
      let el = at;
      if (c.kind === 'sug' && c.s !== undefined && !first && !tag) { const i = n.bd.querySelector(`ins[data-g="${CSS.escape(c.id)}"]`), ln = partOf(c.unit).raw.slice(0, c.s).split('\n').length - 1; el = i || [...n.bd.querySelectorAll('[data-l]')].reverse().find(x => { const [a, b] = x.dataset.l.split(','); return +a <= ln && ln < +b; }) || at; }
      else if (el === n.hd) el = n.hd.querySelector('h1,h2,h3,h4,h5,h6') || el;
      const g = document.createRange(); g.selectNodeContents(el);
      const q = el.tagName === 'TR' || el === tag ? el.getBoundingClientRect() : (g.getClientRects()[0] || el.getBoundingClientRect());
      c.box = { top: q.top - o.top, l: q.left - o.left, x: Math.min(q.right, o.right) - o.left, y: q.bottom - o.top };
      const badge = at===n.hd && n.hd.querySelector('.collect-badge');
      if (badge) c.box.x = Math.max(c.box.x, badge.getBoundingClientRect().right-o.left);
    }
    const pane=S.split && at.closest('.split-pane');
    if (pane && !c.bands.length) {
      const rect=pane.getBoundingClientRect(), t=rect.top-o.top, b=rect.bottom-o.top;
      if (c.box.y<=t || c.box.top>=b || (first && !c.cut)) {
        if (S.active!==c) { c.hid=true; c.box=null; continue; }
        c.box.loose=true;
        c.box.top=Math.max(t,Math.min(c.box.top,b-c.el.offsetHeight));
      } else c.box.y=Math.min(b,c.box.y);
    }
    // 卡片和线已按当前阅读位置排好。其他可见的同源文字只补底色。
    if (c.s !== undefined) for (const extra of hosts.slice(1)) {
      c.bands.push(...band(ranges(c.unit,c.s,c.e,extra)));
    }
  }
  S.hl = S.doc.comments.filter(c => c.mark && c.pos.unit != null && c.pos.s !== undefined).map(c => {
    const n = nodes.get(c.pos.unit), raw = partOf(c.pos.unit).raw;
    const m = { id:c.id, unit:c.pos.unit, s:fromCP(raw,c.pos.s), e:fromCP(raw,c.pos.e) };
    m.bands = n ? visibleHosts(n).flatMap(host=>band(ranges(m.unit,m.s,m.e,host)
      .filter(r=>!(r.leaf || r).closest('[hidden],.off,.topic-out,.collect-out')))) : [];
    return m;
  });
  counts(count);
  if (S.doc.structure) hostCounts(nodes,cards);
  const L = all.filter(c => c.box);
  all.forEach(c => { c.el.style.visibility = c.hid ? 'hidden' : ''; if (c.hid) c.el.style.top = '0px'; c.el.toggleAttribute('inert', c.hid); });
  L.sort((a, b) => a.box.top - b.box.top || (a.box.f ?? a.box.l) - (b.box.f ?? b.box.l));
  if (!narrow.matches) {
    L.forEach(c => { c.h = c.el.offsetHeight; c.t = Math.max(0, c.box.top - base - 6); });
    let k = L.indexOf(S.active); if (k < 0) k = 0;
    if (k && L.slice(0, k).reduce((s, c) => s + c.h + 9, 0) > L[k].t) { const lo = L.slice(0, k).filter(c => c.box.loose), at = L[k]; if (lo.length) { L.splice(0, L.length, ...L.filter(c => !lo.includes(c))); k = L.indexOf(at); L.splice(k + 1, 0, ...lo); } }      /* 找不到位置的批注排在最上面；上面挤不下时让到选中的那张下面 */
    for (let i = 1; i < k; i++) L[i].t = Math.max(L[i].t, L[i - 1].t + L[i - 1].h + 9);
    for (let i = k + 1; i < L.length; i++) L[i].t = Math.max(L[i].t, L[i - 1].t + L[i - 1].h + 9);
    for (let i = k - 1; i >= 0; i--) L[i].t = Math.min(L[i].t, L[i + 1].t - L[i].h - 9);
    const up = L.length && !L.includes(S.active) ? Math.min(0, L[0].t) : 0;       /* 有选中的：它必须对准自己的字，上面放不下的先挪出去 */
    let end = 0;
    L.forEach(c => { c.t -= up; c.el.style.top = c.t + 'px'; end = Math.max(end, c.t + c.h); });
    side.style.minHeight = end + 'px';
  } else if (S.study?.page && S.active && !S.active.hid) {
    // 卡片贴在屏幕下方。按它实际占的高度给本块页底留位置。
    stage.style.setProperty('--card-height',side.offsetHeight+'px');
  }
  for (const c of L) {
    const on = c === S.active;
    for (const b of c.bands) {
      const i = h('i' + (c.cut ? '.cut' : on ? '.on' : ''));
      i.style.cssText = `left:${b.l - 1}px;top:${b.t}px;width:${b.r - b.l + 2}px;height:${b.b - b.t}px`;
      i.dataset.c = c.id; frag.push(i);
    }
    if (narrow.matches || c.box.loose) continue;
    const X = side.offsetLeft, m = X - 24, p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    const y = c.bands.length || c.box.edge ? c.box.y : c.box.y - 2, x = on && c.bands.length ? c.box.l : c.box.x;
    p.setAttribute('d', `M${x} ${y}H${Math.max(m, c.box.x)}L${X} ${base + c.t + 18}`);
    if (on) p.setAttribute('class', 'on');
    p.dataset.c = c.id;
    paths[on ? 'push' : 'unshift'](p);
  }
  for (const m of S.hl) for (const b of m.bands) { const i = h('i.key'); i.style.cssText = `left:${b.l - 1}px;top:${b.t}px;width:${b.r - b.l + 2}px;height:${b.b - b.t}px`; i.dataset.m = m.id; frag.unshift(i); }
  bands.replaceChildren(...frag); wires.replaceChildren(...paths);
  light();
}
/* 鼠标停在批注上，或停在正文里有底色的字上：这一条的线、底色、卡片一起亮，别的线变淡。只改颜色，什么都不挪动 */
function light() {
  const id = S.hot && cards.has(S.hot) && !cards.get(S.hot).hid ? S.hot : null, any = id || (S.active && !S.active.hid && S.active.id);
  wires.classList.toggle('dim', !!any);
  for (const e of [...wires.children, ...bands.children]) e.classList.toggle('hot', e.dataset.c === id);
  const p = id && [...wires.children].find(e => e.dataset.c === id);
  if (p) wires.append(p);                                  /* 亮的那条画在最上面 */
  cards.forEach((c, k) => c.el.classList.toggle('hot', k === id));
}
function hot(id) { if (S.hot !== id) { S.hot = id; light(); } }
function under(e) {                                        /* 鼠标下面是哪条批注的字；重叠时取选得最短的那条 */
  const o = stage.getBoundingClientRect(), x = e.clientX - o.left, y = e.clientY - o.top;
  return [...cards.values()].filter(c => c.bands && c.bands.some(b => x >= b.l - 2 && x <= b.r + 2 && y >= b.t - 1 && y <= b.b + 1)).sort((a, b) => (a.e - a.s) - (b.e - b.s))[0];
}
function counts(m) {
  const say = v => v ? [v.pend && `改动 ${v.pend}`, v.sug && `建议 ${v.sug}`, v.com + v.new && `批注 ${v.com + v.new}`].filter(Boolean).map(x => ' · ' + x).join('') : '';
  nodes.forEach((n, k) => {
    if (n.cnt) n.cnt.textContent = say(m.get(n.inn.hidden ? k : '=' + k)).slice(3);
    if (n.ex) { const num = n.ex.b.querySelectorAll(':scope > .pt').length, pic = n.ex.b.querySelector('img,figure') ? ' · 有图' : ''; n.ex.t.textContent = `例题 ${num} 道`; n.ex.t.append(h('span.cnt', {}, n.ex.b.hidden ? say(m.get(n.ex.key)) + pic : '')); }
  });
}
function pick(c, quiet) {
  const old = S.active;
  if (old === c) { layout(); return; }
  S.active = c;
  if (old && cards.has(old.id)) paint(old);
  if (c) paint(c);
  if (!quiet) { layout(); aside(c); }
}
function aside(c) {                                         /* 窄窗口：批注在屏幕下方，选中的那句别被它盖住 */
  if (!narrow.matches || !c || !c.box || c.box.loose || c.hid) return;
  const d = c.box.y + stage.getBoundingClientRect().top - c.el.getBoundingClientRect().top + 16;
  if (d > 0) scrollBy(0, Math.min(d, c.box.top + stage.getBoundingClientRect().top - bar.offsetHeight - 10));
}

export { ATOM, source, ranges, measure, band, lookMarks, lastLook, cards, row, syncCards, grow, once, own, saveNew, saveReply, later, layout, hot, under, pick, aside };
