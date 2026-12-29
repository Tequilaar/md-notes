let rvEl;
import { proof, preview } from './ui-approval.js';
import { R, esc, LABELS, $, bar, pop, toc, WHO, S, slim, h, btn, fromCP, partOf, composing, toast } from './ui-base.js';
import { done, act, sayErr, draft, refresh, off } from './ui-session.js';
import { updateHead, menuEl, closeMenu, menu } from './ui-bar.js';
import { nodes, lone, isItem, hidesAnswer, isKind, lineMd, sugParts, labelIn, labelRow, draw, here, back, reveal, goto, jump, filter } from './ui-reader.js';
import { row, own } from './ui-cards.js';

/* cur：现在看的是哪一条 {k: 条目, row: 表格里第几行（整条就是 null）, i: 它是文件里的第几段}；done：这一轮在这里定过的 {k, row, l: 定成了什么}，先定的在前；
   at：已经带到眼前的是哪一条，spot：那时页面滚在哪里；undo：正在撤销（undo() 里设的） */
const rvSame = (a, b) => !!a && !!b && a.k === b.k && a.row === b.row;
const rvTr = c => { const n = nodes.get(c.k); return (n && [...n.bd.querySelectorAll('tr[data-lab]')].find(r => r.dataset.l && +r.dataset.l.split(',')[0] === c.row && r.querySelector('.chip'))) || null; };
function rvRowName(c) {                                      /* 这一行叫什么：第一格里的字。第一格要是「标签」那一列或者空着，就往后找 */
  const tr = rvTr(c), t = tr && tr.closest('table'), th = t && t.rows[0] ? [...t.rows[0].cells].map(e => e.textContent.trim()) : [];
  const cell = tr && ([...tr.cells].find((e, i) => th[i] !== '标签' && e.textContent.trim()) || tr.cells[0]), s = cell ? cell.textContent.replace(/\s+/g, ' ').trim() : '';
  return s.length > 30 ? s.slice(0, 30) + '…' : s;
}
const rvBox = c => { const n = c && nodes.get(c.k); return (n && (c.row === null ? n.el : rvTr(c))) || null; };      /* 框起来的是哪一块：整条，或者表格里的那一行 */
function rvSeen() {                                          /* 现在这一条是不是真的在眼前：没被筛掉、没收起来；标题那一行（表格行就是这一行）整个在顶栏和下面这一条之间，或者它在中间露着一大截。只露一条边不算 */
  const c = S.rv.cur, box = rvBox(c);
  if (!box || !box.getClientRects().length) return false;
  const top = bar.getBoundingClientRect().bottom, bot = rvEl.hidden ? innerHeight : rvEl.getBoundingClientRect().top, r = box.getBoundingClientRect(), t = (c.row === null ? nodes.get(c.k).hd : box).getBoundingClientRect();
  return (t.height > 0 && t.top >= top - 1 && t.bottom <= bot + 1) || Math.min(r.bottom, bot) - Math.max(r.top, top) >= Math.min(r.height, 120);
}
/* 能不能给它定：在眼前；或者页面还停在刚才把它带到的地方（窗口太矮、放不下它的标题时，不至于永远定不了） */
const rvHere = () => rvSeen() || (rvSame(S.rv.at, S.rv.cur) && S.rv.spot !== null && Math.abs(scrollY - S.rv.spot) < 3 && !!rvBox(S.rv.cur) && rvBox(S.rv.cur).getClientRects().length > 0);
function rvNow(c, d = S.doc) {                               /* 这一条（或这一行）现在算哪个标签：条目按页面画标签的那条规矩，行看服务数的。不在了就是 null */
  const p = d.parts.find(p => p.key === c.k);
  if (!p || !isItem(p)) return null;
  if (c.row === null) return R.own(p);
  const r = ((d.counts && d.counts.row_labels[c.k]) || []).find(r => r[0] === c.row);
  return r ? r[1] : null;
}
function rvQueue() {                                         /* 这一轮要过的，按文件里的顺序：还是待定的，加上这一轮在这里定过的（done: true）。哪一行算哪个标签用服务给的。
                                                               页面上没有标签按钮的行不列（多半是「标签」那一格里写了别的字）；其中算待定的有几行记在 miss 里，照实告诉你 */
  const d = S.doc, v = S.rv, out = [], rl = d.counts.row_labels || {}, was = c => v.done.some(x => rvSame(x, c));
  out.miss = 0;
  d.parts.forEach((p, i) => {
    if (!isItem(p)) return;
    const c = { k: p.key, row: null, i };
    if (R.own(p) === LABELS[1]) out.push(c); else if (was(c)) out.push({ ...c, done: true });
    if (v.rows) for (const [n, l] of rl[p.key] || []) {
      const r = { k: p.key, row: n, i };
      if (!rvTr(r)) { if (l === LABELS[1]) out.miss++; continue; }
      if (l === LABELS[1]) out.push(r); else if (was(r)) out.push({ ...r, done: true });
    }
  });
  return out;
}
function rvNear(q, c) {                                      /* c 定好了、或者不在了：接着看它后面的第一条待定；后面没有了就停在最后一条待定。刚打开（c 是 null）：从正在读的地方往下找 */
  let i = 0, row = -2;
  if (c) { const j = S.doc.parts.findIndex(p => p.key === c.k); if (j >= 0) { i = j; row = c.row === null ? -1 : c.row; } else i = c.i || 0; }      /* 那一段不在了（删了，或者改了编号）：从它原来的位置接着，不回到最前面 */
  else { const a = here(); i = a && a.k ? S.doc.parts.findIndex(p => p.key === a.k) : 0; }
  const todo = q.filter(x => !x.done);
  return todo.find(x => x.i > i || (x.i === i && (x.row === null ? -1 : x.row) > row)) || todo.at(-1) || null;
}
const rvDone = (c, l) => { const v = S.rv; v.done = v.done.filter(x => !rvSame(x, c)); v.done.push({ k: c.k, row: c.row, l }); };      /* 记下：这一条在这一轮定过了 */
const rvLine = (s, p) => p.raw.slice(0, fromCP(p.raw, s.pos.s)).split('\n').length - 1;      /* 这条建议说的是段内第几行 */
function rvAsks(c) {                                         /* 这一条上还没决定的标签建议。不过表格行时，行上的建议也列在条目这里 */
  const p = partOf(c.k);
  return S.doc.suggestions.filter(s => s.unit === c.k && s.state === 'open' && s.kind !== 'delete' && s.pos && (labelIn(s) ? c.row === null : s.pos.s !== undefined && labelRow(s) && (c.row === null ? !S.rv.rows : rvLine(s, p) === c.row)));
}
function rvFit() { const v = S.rv, d = S.doc; if (v.on && (!d || v.id !== S.id || !d.counts)) { v.on = false; v.cur = null; v.done = []; } }      /* 回了首页、换了文件，或者这份不再是小抄：关掉 */
function rvSync() {
  const v = S.rv, d = S.doc;
  rvFit();
  document.documentElement.classList.toggle('rv', v.on); rvEl.hidden = !v.on;
  document.querySelectorAll('.rvc').forEach(e => e.classList.remove('rvc'));
  if (!v.on) { v.sig = ''; v.at = v.recheck = null; return; }
  // 另一窗口给当前项定过标签，也保留在这一轮里，避免焦点落到下一条。
  if (rvSame(v.recheck, v.cur)) {
    const label = rvNow(v.cur);
    if (label && label !== LABELS[1]) rvDone(v.cur, label);
  }
  const moved = [];                                          /* 这一轮定过的条目，标签又变了：又是待定的，不再算定过的。是撤销弄回去的，就回到那一条；是你在标题旁自己改的，这里不跟着跳 */
  v.done = v.done.filter(x => { const l = rvNow(x); if (l && l !== x.l) moved.push(x); x.l = l; return !!l && l !== LABELS[1]; });
  const q = rvQueue(), todo = q.filter(x => !x.done), back = v.undo ? moved.filter(x => q.some(y => rvSame(x, y))).at(-1) : null;
  v.cur = q.find(x => rvSame(x, back || v.cur)) || rvNear(q, v.cur);      /* 还在队里：换成新的一份（它在文件里的位置可能变了）；不在了：接着看后面的 */
  const c = v.cur, i = q.indexOf(c), pos = todo.indexOf(c), p = c && partOf(c.k), nI = todo.filter(x => x.row === null).length, nR = todo.length - nI, asks = c ? rvAsks(c) : [], now = c && c.done ? rvNow(c) : '';
  const bad = s => s.pos.st === 'gone' || s.pos.st === 'lost' || s.pos.st === 'twice' || !!s.pos.locked;
  const sig = JSON.stringify([nI, nR, q.length, q.miss, i, pos, c && [c.k, c.row, now], p && [p.title, p.hash], v.rows, v.busy, v.twice, d.counts.rows[LABELS[1]], asks.map(s => [s.id, s.why, bad(s), s.preview])]);
  if (sig !== v.sig) {
    v.sig = sig;
    const key = (label, k, fn, cls, props) => { const b = btn(label, fn, cls, { disabled: v.busy, ...props }); b.append(h('kbd', {}, k)); return b; };
    const lab = (n, k) => key(LABELS[n], k, () => rvSet(LABELS[n]), `l-${n}` + (now === LABELS[n] ? ' on' : ''), now ? { 'aria-pressed': String(now === LABELS[n]) } : {});
    const rowsBtn = btn('也过表格行', () => { v.rows = !v.rows; rvSync(); }, 'rvr' + (v.rows ? ' on' : ''), { 'aria-pressed': String(v.rows), title: '打开以后，表格里还是待定的行也一行一行过；每一行单独定' });
    const shut = btn('关', () => review(false), 'bare', { title: '关掉（Esc）', 'aria-label': '关掉过标签' });
    const miss = v.rows && q.miss ? h('div.rva.rvx', {}, h('span', {}, `表格里另有 ${q.miss} 行也算待定，可是这里过不到：那一行「标签」格里写了别的字，页面上没有标签按钮。要定它，打开「编辑」改那一格`)) : null;
    const left = `待定 ${nI} 条` + (v.rows ? ` + ${nR} 行` : ''), unit = c && c.row !== null ? '行' : '条';
    rvEl.replaceChildren(...(c ? [
      h('div.rvm', {},
        h('span.rvp', { role: 'status' }, `${left} · ` + (c.done ? `这一${unit}已经是「${now}」` : `第 ${pos + 1} ${v.rows ? '个' : '条'}`)),
        h('span.rvn', { title: p.title, html: c.row === null ? lineMd(p.title) : esc(`${p.id} 表格里的一行：${rvRowName(c)}`) }),
        lab(0, '1'), lab(2, '3'), key('先留着', '空格', () => rvStep(1), '', { title: c.done ? '不改它，看下一条' : '先不定，还是待定，看下一条' }),
        key('上一条', '←', () => rvStep(-1), 'bare', { disabled: v.busy || i <= 0, title: '回到上一条；刚定过的也回得去，还能改' }), key('下一条', '→', () => rvStep(1), 'bare', { disabled: v.busy || i >= q.length - 1 }), rowsBtn, shut),
      ...asks.map(s => h('div.rva', {}, h('span', { title: s.why || '' }, `${WHO[s.by] || s.by} 建议${labelIn(s) ? '' : `把表格里「${rvRowName({ k: c.k, row: rvLine(s, p) })}」这一行`}改成「${labelIn(s) || sugParts(s).b.trim()}」` + (s.why ? `：${s.why}` : '')),
        preview(s, v.twice === s.id), btn(v.twice === s.id ? '看过了，接受' : '接受', e => rvDecide(s, true, e.currentTarget.closest('.rva')), 'main approve', { disabled: v.busy || bad(s), title: bad(s) ? '这条建议现在对不上原文了，到右边那张卡片上看' : '' }),
        btn('退回', () => rvDecide(s, false), 'refuse', { disabled: v.busy, title: '直接退回。在右边那张卡片上写过原因的话，会一起带上' }))),
      miss,
    ] : [h('div.rvm', {}, h('span.rvp', { role: 'status' }, !v.rows ? '没有待定的条目了' + (d.counts.rows[LABELS[1]] ? `；表格里还有 ${d.counts.rows[LABELS[1]]} 行待定` : '') : '没有待定的条目和表格行了'),
      q.length ? key('上一条', '←', () => rvStep(-1), 'bare', { title: '回到刚定过的那一条，还能改' }) : null, rowsBtn, shut)]).filter(Boolean));      /* 没写标签的行跟着条目，条目都定完了，就没有哪一行还算待定而又过不到 */
  }
  const el = rvBox(c);
  if (el) el.classList.add('rvc');
  document.documentElement.style.setProperty('--rvh', rvEl.offsetHeight + 'px');      /* 「撤销」那条提示让到它上面 */
  if (c && !rvSame(v.at, c) && !v.go) { v.go = true; Promise.resolve().then(rvShow); }      /* 换了一条：等这一轮画完、读到的位置放回去以后，再滚过去 */
}
function rvShow() {                                          /* 把现在这一条带到眼前；它被标签筛掉了、收起来了，都先放出来。筛选是这里换掉的，就说一声 */
  const v = S.rv, c = v.cur, n = c && nodes.get(c.k);
  v.go = false;
  if (!v.on || !n) return;
  v.at = c;
  const off = c.row === null ? null : rvTr(c), l = S.filter;
  if (l && (n.el.closest('.off') || (off && off.classList.contains('off')))) { filter(''); toast(`按「${l}」看时这一${c.row === null ? '条' : '行'}不显示，先回到「全部」`); }
  jump(c.k);
  const tr = c.row === null ? null : rvTr(c), r = tr && tr.getClientRects().length ? tr.getBoundingClientRect() : null;
  if (r && (r.top < bar.offsetHeight + 8 || r.bottom > innerHeight - rvEl.offsetHeight - 40)) scrollBy(0, r.top - innerHeight * .4);
  v.spot = scrollY;
  rvSync();                                                /* 换过筛选的话，框重新画上 */
}
function review(on) {                                        /* 打开或关掉「过标签」。打开时从正在读的地方开始；上次看的那一条还在眼前，就接着它 */
  const v = S.rv;
  if (on && !(S.doc && S.doc.counts)) return;
  if (on) {
    if (v.id !== S.id) { v.cur = null; v.rows = false; }
    if (v.cur && !rvSeen()) v.cur = null;
    v.id = S.id; v.twice = null; v.done = []; closeMenu();
    const a = document.activeElement; if (a && a !== document.body && !a.closest('input,textarea,select,[contenteditable]')) a.blur();      /* 焦点留在刚点的按钮上的话，空格会再按它一次 */
  }
  v.on = !!on; v.sig = ''; v.at = v.spot = null; updateHead();
}
function rvStep(d) {                                         /* 上一条、下一条：这一轮定过的也走得到。先留着也是它：什么都不改 */
  const v = S.rv, q = v.on && !v.busy ? rvQueue() : [], j = v.cur ? q.findIndex(x => rvSame(x, v.cur)) + d : d < 0 ? q.length - 1 : q.length;
  if (!q.length) return;
  if (j < 0 || j >= q.length) return void toast(d > 0 ? '后面没有待定的了' : '前面没有待定的了');
  v.cur = q[j]; v.twice = v.recheck = null; rvSync();
}
const rvIme = () => S.ime && !!toast('先把正在打的字打完，再点一次');      /* 正在组字时页面先不动，定了也看不出来：这一下不算 */
function rvBack() { S.rv.at = null; rvShow(); toast('这一条刚才不在眼前，先带你回到它。看清楚了，再定一次'); }      /* 不替你给没看着的条目定标签 */
function rvSet(value) {                                      /* 你定了：这一条（或这一行）改成 value。走的就是点标签按钮的那条路，一次一条，能撤销 */
  const v = S.rv, c = v.cur, p = c && partOf(c.k);
  if (!v.on || v.busy || !p || rvIme()) return;
  if (v.recheck) {
    v.recheck = null;
    if (!rvHere()) return void rvBack();
    return void toast('刚刚在别处改过。这一次没有动标签，请看清当前内容再定一次');
  }
  if (!rvHere()) return void rvBack();
  const unit = c.row === null ? '条' : '行', name = `${p.id || p.title}${c.row === null ? '' : ' 表格里的一行'}`, was = S.doc.undo_id;
  if (rvNow(c) === value) return void toast(`这一${unit}已经是「${value}」了`);
  v.busy = true; rvSync();
  act('/api/label', { unit: c.k, value, row: c.row, base: p.hash }).then(
    j => {
      v.busy = false;
      if (rvNow(c, j.doc) === value) { rvDone(c, value); v.cur = rvNear(rvQueue(), c); rvSync(); return done(`${name}：${value}`, j.undo_id); }      /* 看服务给的那一份：等答复时又开始组字的话，页面上的还没换 */
      rvSync();                                              /* 服务说改了，可这一行算的还不是这个标签：照实说，不说定好了 */
      const say = `${name}：现在算的还不是「${value}」。这张表格的写法工具改不对，请打开「编辑」自己改`;
      if (j.undo_id !== was) done(say, j.undo_id); else toast(say);
    },
    e => {
      v.busy = false; rvSync();
      if (e.status !== 409) return void sayErr(e);
      refresh().then(() => {                                 /* 这一段刚刚在别处变过（另一个窗口、AI）。没有改它；它已经不是待定的话，留在这一条上说清楚，不悄悄跳到下一条去 */
        if (rvSame(v.recheck, c)) v.recheck = null;
        const now = v.on && S.doc ? rvNow(c) : null;
        if (!now || now === LABELS[1]) return void toast(e.msg);
        rvDone(c, now); v.cur = { k: c.k, row: c.row }; rvSync();
        toast(`${name} 刚刚在别处改过，现在是「${now}」。这一次没有动它；还要改，就在这一${unit}上再定一次`);
      });
    });
}
function rvDecide(s, ok, row) {                                   /* 这一条上的一条 AI 建议：接受或者退回，一次一条 */
  const revision = S.drafts['b:' + s.id];
  const v = S.rv, c = v.cur, k = 'b:' + s.id, why = !ok && (S.drafts[k] || {}).text || '';      /* 右边卡片上写过原因（刷新过页面也算）：一起带上。不要的，在卡片上点「取消」就没有了 */
  if (!v.on || v.busy || !c || rvIme()) return;
  if (ok && !rvHere()) return void rvBack();
  if (ok && (S.masked || !row?.isConnected || s.preview?.blocked)) return;
  if (ok && (!row.querySelector('details.compare[open]') || (s.pos.touched && v.twice !== s.id))) {
    v.twice = s.id;
    v.sig = '';
    rvSync();
    return;
  }
  v.busy = true; rvSync();
  act('/api/decide', {to: s.id, ok, why, ...proof(s)}).then(
    j => {
      v.busy = false; v.twice = null; if (S.back === s.id) S.back = null; if (S.drafts[k] && S.drafts[k] === revision) draft(k, null);
      const now = ok ? rvNow(c, j.doc) : null;
      if (now && now !== LABELS[1]) { rvDone(c, now); v.cur = rvNear(rvQueue(), c); }      /* 接受以后这一条定下来了：和自己定的一样，接着看下一条，「上一条」回得来 */
      rvSync(); if (ok) done('接受了这条标签建议', j.undo_id); else toast(why.trim() ? '已退回这条建议，你写的原因也带上了' : '已退回这条建议');
    },
    e => { v.busy = false; if (e.code === 'touched') { v.twice = s.id; rvSync(); } else { rvSync(); sayErr(e); refresh(); } });
}
/* 键盘：只在「过标签」开着的时候管这几个键。正在打字（输入框、下拉、可编辑的地方）、输入法正在组字、按着 ⌘ ⌃ ⌥ 的时候都不管；
   定标签的键按住不放不连发；前面有菜单、选字后的小条、选中的批注卡时，Esc 先归它们。空格和左右键在这里用掉，不让页面跟着滚。
   没有可过的了（待定的都定完了）：这几个键和平时一样，只有左方向键还能回到刚定过的那一条。 */
const rvTyping = x => !!x && x.nodeType === 1 && (x.isContentEditable || !!x.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"])'));
function rvKey(e) {
  const v = S.rv;
  if (!v.on || !S.doc || bar.hidden) return;
  if (composing(e) || S.ime) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (rvTyping(e.target) || rvTyping(document.activeElement)) return;
  const front = !!menuEl || !pop.hidden || !!S.tray || !!S.move || !!S.active || (slim.matches && !toc.hidden);
  if (e.key === 'Escape') { if (!front) review(false); return; }
  const k = e.key === ' ' || e.code === 'Space' ? ' ' : e.key, fn = e.shiftKey ? null : new Map([['1', () => rvSet(LABELS[0])], ['3', () => rvSet(LABELS[2])], [' ', () => rvStep(1)], ['ArrowRight', () => rvStep(1)], ['ArrowLeft', () => rvStep(-1)]]).get(k);
  if (!fn || menuEl || !pop.hidden) return;
  if (k === ' ' && e.target.closest && e.target.closest('button,a[href],summary,[role=button],[role=menuitem]')) return;      /* 焦点在某个按钮上：空格本来就是按下它 */
  if (!v.cur && !(k === 'ArrowLeft' && rvQueue().length)) return;
  e.preventDefault();
  if (e.repeat && k !== 'ArrowRight' && k !== 'ArrowLeft') return;
  fn();
}

/* ---- 查找：连收起的内容、公式和批注一起找 ---- */
const SYM = { forall: '∀', exists: '∃', neg: '¬', lnot: '¬', land: '∧', wedge: '∧', lor: '∨', vee: '∨', Rightarrow: '⇒', implies: '⇒', to: '→', rightarrow: '→', leftrightarrow: '↔', Leftrightarrow: '⇔', iff: '⇔', equiv: '≡', models: '⊨', vdash: '⊢', le: '≤', leq: '≤', ge: '≥', geq: '≥', ne: '≠', neq: '≠', in: '∈', notin: '∉', cup: '∪', cap: '∩', subseteq: '⊆', emptyset: '∅', cdot: '·', times: '×', sum: '∑', prod: '∏', alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', theta: 'θ', lambda: 'λ', mu: 'μ', pi: 'π', sigma: 'σ', infty: '∞', mid: '|', bot: '⊥', top: '⊤' };
const norm = s => s.replace(/\\([a-zA-Z]+)/g, (m, c) => SYM[c] || (/^(text|mathrm|mathbf|mathit|mathcal|left|right|quad|qquad|operatorname)$/.test(c) ? '' : c)).replace(/\\[,;:! ]/g, '').replace(/!?\[([^\]\n]*)\]\([^)\n]*\)/g, '$1').replace(/^[ \t]*\|?[ \t:|-]*-[ \t:|-]*$/gm, '').replace(/\*\*/g, '').replace(/(?<![\w*^])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])/g, '$1').replace(/[$`{}\\]/g, '');      /* A*、b^* 的星号要留着 */
const key = s => norm(s).replace(/\s+/g, '').toLowerCase();
let hits = [], hit = 0;
export function clearSearch() { hits = []; hit = 0; }
function search(inp) {
  if (S.masked) return;
  const q = key(inp.value), out = [];
  if (!q && S.doc.structure) {
    for (const {p} of R.toc(S.doc.parts,false,S.doc.structure)) {
      out.push({k:p.key, t:norm(R.readingName(p,S.readRoles)), d:p.level, g:''});
    }
  }
  else if (!q) for (const p of S.doc.parts) { if (p.level && (S.doc.parts.some(isKind) ? p.level <= 3 : p.level <= 3 || isItem(p) || lone(p))) out.push({ k: p.key, t: norm(p.title), d: p.level, g: LABELS.includes(p.label) ? p.label : '' }); }
  else {
    for (const p of S.doc.parts) {
      const obj = S.doc.structure?.by_key[p.key];
      const t = norm(R.readingRaw(p.raw,obj)), i = t.replace(/\s+/g, '').toLowerCase().indexOf(q);
      if (i < 0) continue;
      const own = key(p.title).includes(q), up = S.doc.parts.slice(0, S.doc.parts.indexOf(p)).reverse().find(x => x.id && x.level < p.level);
      let a = 0; for (let n = 0; n < i; a++) if (!/\s/.test(t[a])) n++;
      const inner = nodes.get(p.key).inn;
      const closed = obj ? obj.kind === 'answer' && !!inner.closest('[hidden]') : hidesAnswer(p) && inner.hidden;
      out.push({ k: p.key, t: (up && !p.id ? (S.readRoles.get(up.key)?.badge || up.id) + ' · ' : '') + (norm(R.readingName(p,S.readRoles)) || '开头'), s: closed ? '在解答里（没有显示出来）' : own ? '' : '…' + t.slice(Math.max(0, a - 12), a + 46).replace(/\s+/g, ' '), w: own ? 0 : 1 });
    }
    out.sort((a, b) => a.w - b.w);
    for (const c of S.doc.comments) if ([c, ...c.replies].some(m => key(m.text).includes(q))) out.push({ c: c.id, t: '批注', s: norm(c.text).slice(0, 60), done: c.status === 'resolved' });
  }
  const more = q ? out.length - 120 : 0;
  hits = q ? out.slice(0, 120) : out; hit = 0;
  const m = menu(inp, hits.length ? hits.map((x, i) => btn('', () => { hit = i; choose(); }, [x.d ? 'd' + Math.min(3, x.d) : '', i === 0 && q ? 'on' : ''].filter(Boolean).join(' '), { onmousedown: e => e.preventDefault(), html: `<span>${esc(x.t)}${x.s ? `<small>${esc(x.s)}</small>` : ''}</span>${x.g ? `<span class="g">${esc(x.g)}</span>` : ''}` })) : [h('div.none', {}, '没有找到')]);
  if (more > 0) m.append(h('div.none', {}, `还有 ${more} 条没列出来，再多打几个字`));
  m.style.width = '380px'; m.dataset.find = '1'; m.addEventListener('mousedown', e => e.preventDefault());
}
function choose() {
  const x = hits[hit], q = $('#bar input').value.trim();
  closeMenu(); $('#bar input').blur();
  if (!x) return;
  if (x.c) { if (x.done) { S.done = true; draw(); } goto(x.c); }
  else { if (S.doc.structure) jump(x.k); else reveal(x.k); if (q) toast(`在「${x.t}」里`); }
}
function searchKey(e) {
  if (composing(e)) return;
  if (e.key === 'Escape') { e.target.value = ''; closeMenu(); e.target.blur(); return; }
  if (e.key === 'Enter') { e.preventDefault(); choose(); return; }
  if (!/^Arrow(Up|Down)$/.test(e.key) || !menuEl || !hits.length) return;
  e.preventDefault();
  hit = (hit + (e.key === 'ArrowDown' ? 1 : -1) + hits.length) % hits.length;
  [...menuEl.children].forEach((b, i) => b.classList.toggle('on', i === hit));
  menuEl.children[hit].scrollIntoView({ block: 'nearest' });
}

/* ---------------------------------------------------------------- 选中的字 ↔ 原文的位置 */

export { rvFit, rvSync, review, key, hit, search, searchKey };

export function initReview({on, resize, clean}) {
  S.rv = { on: false, rows: false, cur: null, done: [], at: null, spot: null, busy: false, undo: false, twice: null, recheck: null, id: null, sig: '', go: false };
  rvEl = h('div', { id: 'rv', hidden: true, role: 'region', 'aria-label': '过标签', onmousedown: e => e.preventDefault() });      /* 点这里的按钮不把键盘焦点带走：点完可以接着按键 */
  document.body.append(rvEl);
  clean(() => rvEl.remove());
  resize(rvEl, () => { if (S.rv.on) document.documentElement.style.setProperty('--rvh', rvEl.offsetHeight + 'px'); });      /* 窗口变窄，这一条会折成几行：卡片和提示跟着让上去 */
  on(document, 'keydown', rvKey, true);
}
