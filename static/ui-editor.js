import { mount } from './ui-live.js';
import { compare, localActions } from './ui-maintain.js';
import { R, stage, docEl, side, pop, tray, toc, S, slim, h, btn, toCP, partOf, composing, newId, toast } from './ui-base.js';
import { done, call, drawn, use, act, sayErr, run, draft, sent, open, finishComposition, refresh } from './ui-session.js';
import { menuEl, closeMenu, onMenuButton, modifier, shortcut } from './ui-bar.js';
import { hostFor, unitFor } from './ui-structure.js';
import { openPeek } from './ui-peek.js';
import { nodes, isItem, isKind, draw, here, folds, setFold, reveal, goto, showToc, jump, labelMenu } from './ui-reader.js';
import { ATOM, source, cards, row, syncCards, grow, once, saveNew, saveReply, later, layout, hot, under, pick } from './ui-cards.js';

/* ---------------------------------------------------------------- 选中 → 批注 */
function hidePop() { pop.hidden = true; S.sel = null; }
function showPop(sel, q) {
  S.sel = sel;
  const p = partOf(sel.unit);
  const edits = !S.edit || p.locked || S.move ? [] : S.doc.structure
    ? localActions(sel) : [btn('编辑', () => edit(sel.unit, sel.s))];
  pop.replaceChildren(...[S.move && btn('连到这里', () => moveTo(sel), 'main'), btn('批注', () => { S.move = null; compose(sel); }), !S.move && sel.s !== undefined && (marked(sel) ? btn('去掉标记', () => unmark(sel)) : btn('标记', () => mark(sel))), ...edits].filter(Boolean));
  pop.hidden = false;
  const o = stage.getBoundingClientRect();
  pop.style.left = Math.max(4, Math.min(q.left - o.left, docEl.offsetWidth - pop.offsetWidth)) + 'px';
  pop.style.top = Math.max(q.top - o.top - pop.offsetHeight - 7, 58 - o.top) + 'px';
}
/* ---- 标记：只上色，不带字，也没有卡片 ---- */
const marked = sel => S.hl.find(m => m.unit === sel.unit && m.s <= sel.s && m.e >= sel.e);
const mark = async sel => {
  const f = S.id, p = partOf(sel.unit), near = S.hl.filter(m => m.unit === sel.unit && m.s <= sel.e && m.e >= sel.s), s = Math.min(sel.s, ...near.map(m => m.s)), e = Math.max(sel.e, ...near.map(m => m.e));      /* 和旧标记碰到了：连成一个 */
  if (sel.more) toast('一次只能标一段之内的字，只标了前面这段');
  getSelection().removeAllRanges(); hidePop();
  try {
    await call('/api/comment', { f, unit: sel.unit, text: '', mark: true, start: toCP(p.raw, s), end: toCP(p.raw, e), base: p.hash });
    for (const m of near) await call('/api/remove', { f, to: m.id });
  } catch (x) { toast(x.msg); }
  refresh();
};
const unmark = async sel => { const m = marked(sel); getSelection().removeAllRanges(); hidePop(); if (m) run('/api/remove', { to: m.id }, () => toast('标记去掉了', '撤销', () => run('/api/unremove', { to: m.id }))); };
function tidy(e) {                                         /* 拖出了纸的边缘：选区收回到这一行的行首或行尾 */
  if (e.target.closest?.('.live-editor') || document.activeElement?.closest('.live-editor')) return;
  const s = getSelection(), o = docEl.getBoundingClientRect(), x = Math.max(o.left + 34, Math.min(e.clientX, o.right - 36));
  if (!S.doc || s.isCollapsed || !docEl.contains(s.anchorNode) || (e.clientX >= o.left && e.clientX <= o.right) || !document.caretRangeFromPoint) return;
  const r = document.caretRangeFromPoint(x, e.clientY);
  if (r && docEl.contains(r.startContainer)) s.extend(r.startContainer, r.startOffset);
}
let lastSelection;
function probe(fallback = false) {
  if (S.masked || S.ime) return;
  if (S.live || document.activeElement?.closest('.live-editor')) return hidePop();
  const s = getSelection();
  if (!S.doc || !s.rangeCount || s.isCollapsed) return hidePop();
  const r = s.getRangeAt(0);
  // 搜索框或批注框可能仍有焦点，以实际选区为准。
  const field = node => inField(node.nodeType === 1 ? node : node.parentElement);
  if (!docEl.contains(r.commonAncestorContainer) || field(r.startContainer) || field(r.endContainer)) return hidePop();
  const sel = source(r);
  if (!sel) return hidePop();
  // Esc 只收起浮条。选区没有变时，重复通知不能再把它打开。
  const key = JSON.stringify([S.id, sel.unit, sel.s, sel.e]);
  if (fallback && lastSelection === key) return;
  lastSelection = key;
  const q = [...r.getClientRects()].find(q => q.width > 1 && q.height > 2) || r.getBoundingClientRect();
  showPop(sel, q);
}
function compose(sel, text) {
  const p = partOf(sel.unit), k = 'new:' + newId();
  if (sel.more) toast('一条批注只能在一段之内，只标了前面这段');
  draft(k, { unit: sel.unit, text: text || '', at: Date.now(), ...(sel.s === undefined ? {} : { s: sel.s, e: sel.e, base: p.hash, quote: p.raw.slice(sel.s, sel.e), pre: p.raw.slice(Math.max(0, sel.s - 20), sel.s), suf: p.raw.slice(sel.e, sel.e + 20), view: sel.view }) });
  getSelection().removeAllRanges(); hidePop();
  syncCards(); pick(cards.get(k));
  cards.get(k).el.querySelector('textarea').focus({ preventScroll: true });
  return k;
}
function moveTo(sel) {
  const id = S.move, p = partOf(sel.unit); S.move = null; S.hint?.drop();
  getSelection().removeAllRanges(); hidePop();
  if (id.startsWith('new:')) { draft(id, { unit: sel.unit, s: sel.s, e: sel.e, base: p.hash, quote: p.raw.slice(sel.s, sel.e), pre: p.raw.slice(Math.max(0, sel.s - 20), sel.s), suf: p.raw.slice(sel.e, sel.e + 20), view: sel.view, lost: false }); draw(); pick(cards.get(id)); return; }
  run('/api/reanchor', { to: id, unit: sel.unit, start: toCP(p.raw, sel.s), end: toCP(p.raw, sel.e), base: p.hash, view: sel.view }, () => goto(id));
}
function leave(k) {
  const x = S.drafts[k];
  if (!x) return;
  if (S.ime) return void setTimeout(() => leave(k), 60);
  if (k.startsWith('new:')) saveNew(k); else if (k.startsWith('r:')) saveReply(k.slice(2));
}
export function link(a) {
  const u = a.dataset.href || '';
  if (/^(https?|mailto):/i.test(u)) return void window.open(u, '_blank', 'noopener,noreferrer');
  let t = u; try { t = decodeURIComponent(u); } catch (x) { /* 原样 */ }
  if (t.startsWith('#')) {
    const id = t.slice(1), view = S.doc.structure;
    if (view?.duplicates.includes(id)) return toast('编号重复，无法确定跳到哪一处，请先核对');
    if (!a.hasAttribute('data-original') && openPeek(id)) return;
    const p = R.target(S.doc.parts, id, view);
    if (!p) return toast(view ? '找不到这个编号或标题' : '找不到这个标题');
    history.replaceState({ y:scrollY, at:here() }, '');
    history.pushState({ k:p.key }, '');
    return jump(p.key);
  }
  t = t.replace(/^file:\/\//, '').replace(/#.*$/, '');
  if (/\.(md|markdown)$/i.test(t)) return call('/api/open', { path: t.startsWith('/') ? t : S.doc.dir + '/' + t }).then(j => open(j.id), x => toast(x.msg));
  toast('这是本机文件：' + t);
}

/* ---------------------------------------------------------------- 编辑、加条目 */
/* 编辑开关：关着只能批注、标记、改标签；开着才能改正文 */
/* 没写完的字，对应的那一段已经不在了（改名、删掉）：不丢，放到最上面的提醒里 */
const homeOf = k => k.startsWith('p:') ? k.slice(2) : k.split(':').slice(2).join(':');
function orphan(k) {
  if (/^(p|add):/.test(k)) return !partOf(homeOf(k));
  if (!/^(r|e|b):/.test(k)) return false;
  const id = k.slice(2);
  if (k.startsWith('b:')) return !S.doc.suggestions.some(s=>s.id===id && s.state==='open');
  const items = [...S.doc.comments.filter(c=>!c.deleted_root && !c.mark && (S.done || c.status!=='resolved')),
    ...S.doc.suggestions];
  return !items.some(c => (c.id === id && (!c.kind || c.state === 'returned')) ||
     (k.startsWith('e:') && c.replies?.some(r=>r.id===id)));
}
/* 找回来：那个框可能又打开了，要重新画；框里新写的也留一条路 */
function restore(k, old) {
  const now = S.drafts[k];
  document.querySelector(`[data-form="${CSS.escape(k)}"]`)?.remove(); nodes.forEach(n => { if (k === 'p:' + n.el.dataset.k) n.sig = null; }); cards.forEach(c => { c.drawn = null; });
  draft(k, old); draw();
  if (now && [now.title, now.text].some((x, i) => (x || '').trim() && x !== [old.title, old.text][i] && x !== now.raw)) toast('换成了刚才放弃的那份', '换回来', () => restore(k, now));
}
function copy(t) { navigator.clipboard.writeText(t).then(() => toast('已复制'), () => toast('没能复制，请再点一次')); }
function setEdit(on, quiet) {
  // 旧稿留下的草稿不能替新版开编辑，也不能在关闭新版编辑时被清掉。
  if (!on && S.live && !S.live.leave()) return;
  if (quiet && S.doc?.structure) on = false;
  if (!on && !quiet && !S.doc?.structure) {
    const left = S.doc.parts.find(p => { const x = S.drafts['p:' + p.key]; return x && x.text !== p.raw.trimEnd() && x.text !== x.raw; }), form = Object.keys(S.drafts).find(k => k.startsWith('add:') && !orphan(k) && (S.drafts[k].title || S.drafts[k].text || '').trim());
    if (left || form) { const k = left ? left.key : homeOf(form); S.folds[k] = false; folds(); reveal(k); return toast('这里还有没保存的字。先保存或取消，再关掉编辑'); }
    for (const k of Object.keys(S.drafts)) if (/^(p|add):/.test(k) && !orphan(k)) draft(k, null);
    document.querySelectorAll('[data-form]').forEach(f => f.remove());
  }
  if (S.doc?.structure && S.edit !== on) getSelection().removeAllRanges();
  S.edit = on; document.body.classList.toggle('editing', on); hidePop();
  if (!quiet && S.doc) { if (document.activeElement) document.activeElement.blur(); draw(); }
}
function edit(k, at) {
  if (S.doc.structure) return compare(k);
  const p = partOf(k);
  if (p.locked) return toast('这一段在工具外被改过，先决定那处改动');
  getSelection().removeAllRanges(); hidePop();
  if (!S.drafts['p:' + k]) draft('p:' + k, { text: p.raw.trimEnd(), raw: p.raw.trimEnd(), base: p.hash });
  S.folds[k] = false;                                      /* 收着的题目、解答：先展开，不然看不到编辑框 */
  draw();
  nodes.get(k).bd.querySelector('.live-editor')?.editor.focus(at);
}
function editor(p, x) {
  const k = 'p:' + p.key, id = S.id;
  const end = () => { draft(k, null); draw(); };
  const save = () => once(k, async () => {
    if (S.id !== id) return; const n = drawn;
    const sentDraft = S.drafts[k];
    try { const j = await call('/api/save', { f: id, unit: p.key, base: S.drafts[k].base, text: t.value });
      if (!sent(id, k, sentDraft) && id === S.id && S.drafts[k]) {
        const saved = j.doc.parts.find(q => q.key === p.key);
        if (saved && saved.raw.trimEnd() === sentDraft.text.trimEnd()) draft(k, {base: saved.hash, raw: saved.raw.trimEnd()});
      }
      await use(id, n, j.doc); } catch (e) {
      if (e.code !== 'conflict') { msg.textContent = e.msg; return; }
      msg.textContent = '这一段刚刚被别处改过。上面是你写的，下面是文件里现在的：';
      row.after(h('pre.cur', {}, e.current), h('div.row', {}, btn('用我写的', async () => { await refresh(); if (S.id !== id) return; draft(k, { base: partOf(p.key).hash }); save(); }), btn('放弃我写的', () => { const old = S.drafts[k]; end(); toast('已放弃修改', '找回来', () => restore(k, old)); })));
    }
    layout();
  });
  const t = mount({
    key:k, text:x.text, label:'编辑 '+(p.title||'开头'), save,
    change:text=>draft(k,{text}),
    escape:()=>{
      if (t.value===p.raw.trimEnd()) end();
      else msg.textContent='还没保存。要放弃请点「取消」';
    },
    cancel:()=>{
      const old=S.drafts[k];
      end();
      if (old.text!==p.raw.trimEnd()) toast('已放弃修改','找回来',()=>restore(k,old));
    }
  });
  const {root,row,msg}=t;
  return root;
}
function addForm(kind, unit) {
  const k = `add:${kind}:${unit}`;
  if (!S.drafts[k]) draft(k, { title: '', text: '', operation:newId() });
  if (kind === 'example') S.folds['ex:' + unit] = false;      /* 旧格式：条目下面的例题 */
  S.folds[unit] = false;
  draw();
  const input = document.querySelector(`[data-d="${CSS.escape(k + ':t')}"]`);
  if (!input) return;
  const form = input.closest('[data-form]');
  const r = form.getBoundingClientRect();
  // 新增框整个放进视野，给底部的保存提醒留出位置。
  if (r.bottom > innerHeight - 108 || r.top < 80) form.scrollIntoView({block:'center'});
  input.focus({preventScroll:true});
}
// 只在新增原文能逐字核对时，把迟到的续写接到刚存好的条目上。
function continueAdded(k, revision, doc, merged) {
  const x = S.drafts[k], key = merged?.unit;
  if (!x || x.operation !== revision.operation || !key) return;
  const p = doc.parts.find(x => x.key === key);
  const old = revision.text.trim(), raw = p?.raw.trimEnd();
  if (k.startsWith('add:item') && p && old && raw.endsWith(old) && !S.drafts['p:'+key] &&
      p.title === key+' '+revision.title.trim() && !x.title.includes('\n')) {
    const prefix = raw.slice(0, -old.length);
    const heading = prefix.indexOf('\n');
    if (heading >= 0) {
      const updated = '#'.repeat(p.level)+' '+key+' '+x.title.trim()+prefix.slice(heading)+x.text;
      draft('p:'+key, {text:updated,raw,base:p.hash});
      draft(k,null);
      return true;
    }
  }
  draft(k,{savedUnit:key});
  return false;
}

function placeForm(k) {
  const [, what, ...u] = k.split(':'), [kind, to] = what.split('@'), unit = u.join(':'), n = nodes.get(unit), x = S.drafts[k], type = partOf(unit) && !isKind(partOf(unit)) && S.doc.parts.some(isKind);
  if (!n || document.querySelector(`[data-form="${CSS.escape(k)}"]`)) return;
  const msg = h('span.msg'), ex = kind === 'example', gone = () => { draft(k, null); f.remove(); layout(); };
  const save = () => once(k, async () => {
    if (S.drafts[k]?.savedUnit) {
      reveal(S.drafts[k].savedUnit);
      return;
    }
    if (!S.drafts[k].operation) draft(k,{operation:newId()});
    const id = S.id, n = drawn, revision = S.drafts[k];
    try {
      const j = await call('/api/add',{f:id,operation_id:revision.operation,kind,unit,to,title:ti.value,text:tx.value});
      const same = sent(id,k,revision), m = j.doc.merged.find(x=>x.id===j.id);
      if (!same && id===S.id && S.drafts[k]) continueAdded(k,revision,j.doc,m);
      if (same || (id===S.id && !S.drafts[k])) f.remove();
      if (!await use(id,n,j.doc)) return;
      if (same && m?.by==='user') {
        done(`放进去了，编号 ${m.unit}`, j.doc.undo_id);
        if (type) reveal(m.unit);
      } else if (m?.by==='user') {
        toast(`已保存为 ${m.unit}，后续输入留在草稿里`);
      }
    } catch (e) { msg.textContent = e.msg; }
  });
  const ti = h('input', { 'data-d': k + ':t', placeholder: ex ? '例题的名字' : '条目的名字', value: x.title, oninput: () => draft(k, { title: ti.value }) });
  const tx = h('textarea', { 'data-d': k, spellcheck: 'false', placeholder: ex ? '题目。写一行 --- 解答 ---，下面写解答' : '内容（Markdown，公式写 $…$）', value: x.text, oninput: () => { draft(k, { text: tx.value }); grow(tx); layout(); }, onkeydown: e => { if (!composing(e) && e.key === 'Enter' && modifier(e)) { e.preventDefault(); save(); } } });
  const f = h('div.ed.no', { 'data-form': k }, h('b', {}, ex ? '加例题' : '加' + (to || '条目')), ti, tx, h('div.row', {}, btn(x.savedUnit ? '查看已保存的 '+x.savedUnit : '加进去', save, 'main'), btn('取消', () => { const x = S.drafts[k]; gone(); if ((x.title || '').trim() || (x.text || '').trim()) toast('已放弃', '找回来', () => restore(k, x)); }), msg));
  if (type) n.kids.prepend(f); else (ex ? n.inn : n.kids).append(f);
}

/* ---------------------------------------------------------------- 图片 */
async function upload(file) { return (await call('/api/image?f=' + S.id, file, true)).path; }
const picks = dt => [...(dt && dt.files || [])].filter(f => /^image\//.test(f.type) || /\.(heic|heif|png|jpe?g|gif|webp)$/i.test(f.name));
async function images(files, target, sel) {
  const live=target?.closest?.('.live-editor');
  if (live) return live.editor.paste(files,upload);
  const t = target && target.closest && target.closest('textarea[data-d]'), id = S.id;
  if (target?.closest?.('#maintain') || (S.doc?.structure && !S.masked && !sel && !t))
    return toast('请先选中正文或打开批注，再贴图片');
  for (const f of files) {
    let p;
    try { p = await upload(f); } catch (e) { toast(e.msg); return; }
    if (S.id !== id) return void toast('换了文件，刚才那张图片没有放进去');
    if (S.masked) {
      S.study.pendingImage = p;
      return;
    }
    const md = `![](${p})`;
    if (t && t.isConnected) { const a = t.selectionStart, v = t.value, pre = v.slice(0, a), gap = pre && !pre.endsWith('\n') ? '\n' : ''; t.value = pre + gap + md + '\n' + v.slice(t.selectionEnd); const c = a + gap.length + md.length + 1; t.setSelectionRange(c, c); t.dispatchEvent(new Event('input', { bubbles: true })); } else if (sel) { const k = compose(sel, md + '\n'); const x = cards.get(k).el.querySelector('textarea'); x.setSelectionRange(x.value.length, x.value.length); sel = null; } else {
      const l = !inField(target) && !S.active && S.last && S.last.isConnected && !S.last.closest('[hidden],.off') ? S.last.getBoundingClientRect() : null;
      if (!S.edit) lock(p); else if (l && l.bottom > 50 && l.top < innerHeight) await put(p, S.last); else hold(p);
    }
  }
}
export function restoreImage(p) {
  if (!S.masked && p) hold(p);
}
function hold(p) {
  S.tray = p; document.body.classList.add('placing'); tray.hidden = false;
  tray.replaceChildren(h('img', { src: `/img?f=${S.id}&p=${encodeURIComponent(p)}&draft=1`, alt: '' }), h('span', {}, '图片已拿到，点一下要放在哪一段后面'), btn('不放了', drop));
}
function lock(p) {                                          /* 编辑关着：图片先拿着，不直接写进正文 */
  tray.hidden = false; const b = S.last && S.last.isConnected && !S.last.closest('[hidden],.off') ? S.last : null;
  const l = b && b.getBoundingClientRect(), near = l && l.bottom > 50 && l.top < innerHeight;
  tray.replaceChildren(h('img', { src: `/img?f=${S.id}&p=${encodeURIComponent(p)}&draft=1`, alt: '' }), h('span', {}, '编辑关着，图片还没放进正文'),
    btn('打开编辑，放进正文', () => { drop(); setEdit(true); const blk = near && b.isConnected ? b : null; if (blk) put(p, blk); else hold(p); }, 'main'), btn('不放了', drop));
}
function drop() { S.tray = null; document.body.classList.remove('placing'); tray.hidden = true; }
function place(el) {
  const b = el.closest('.bd > *, .hd');
  if (!b) return toast('点正文里的一段');
  const p = S.tray; drop(); put(p, b);
}
function lineOf(b) { for (let x = b; x; x = x.previousElementSibling) if (x.dataset.l) return +x.dataset.l.split(',')[1]; return 0; }
async function put(path, blk) {
  if (S.doc.structure) return toast('请把图片贴到批注中');
  const k = blk.closest('.pt').dataset.k, p = partOf(k), md = `![](${path})`, ex = S.doc.sheet && /e\d+(\/|$)/.test(k) && k.split('/')[0];
  let j;
  try {
    if (ex) { j = await act('/api/attempt', { unit: ex, md }); reveal(S.doc.parts.some(q => q.key === ex + '/我的做法') ? ex + '/我的做法' : ex); } else j = await act('/api/place', { unit: k, base: p.hash, line: lineOf(blk), md });
    done(ex ? `图片放进了 ${ex} 的「我的做法」` : '图片放好了', j.undo_id);
  } catch (e) { sayErr(e); if (!e.away) hold(path); }
}
const inField = t => t && t.closest && t.closest('textarea,input,[contenteditable]');

export { hidePop, probe, compose, homeOf, orphan, restore, copy, setEdit, edit, editor, addForm, placeForm, images, drop, inField };

export function initEditor({on}) {
  on(document, 'mousedown', e => {
    S.down = true;
    lastSelection = null;
    if (menuEl && !menuEl.contains(e.target) && !onMenuButton(e.target) && !e.target.closest?.('#bar input')) closeMenu();
    if (slim.matches && !toc.hidden && !toc.contains(e.target) && !(e.target.closest && e.target.closest('.tocb'))) showToc(false, true);      /* 盖在正文上的目录：点别处就收起 */
    if (pop.contains(e.target)) { e.preventDefault(); return; }
    hidePop();
    // 只想换块时保留半句回复，不能因为翻页就把它送进批注记录。
    const nav = '[data-block],.block-nav,.block-head,.switch-page,#toc [data-go],.tocb,' +
      'a[data-href^="#"],#bar [aria-haspopup="menu"],.menu,.split-open,.split-bar,.split-points,.split-questions,#peek,#maintain,.m-edit,.m-more' +
      (S.doc?.structure ? ',#bar .edb' : '') +
      (S.split || document.getElementById('peek') ? ',#bar input,#toc' : '');
    if (e.target.closest?.(nav)) return;
    /* 点别处：写了字的批注自动保存，空的收走 */
    const a = document.activeElement;
    if (a && a.tagName === 'TEXTAREA' && a.dataset.d && !a.closest('.card')?.contains(e.target) && a.closest('.card')) { const k = a.dataset.d; on(document, 'mouseup', () => setTimeout(() => leave(k), S.ime ? 60 : 0), { once: true }); }      /* 松开鼠标再收，不然下面的按钮会从鼠标底下跑掉 */
  }, true);
  on(window, 'pointercancel', () => { S.down = false; }, true);
  on(window, 'mouseup', e => {
    S.down = false;
    if (S.masked || S.ime || inField(e.target) || e.target === window) return;
    tidy(e);
    if (!pop.contains(e.target) && !(getSelection().isCollapsed && e.target.closest?.('#doc') && e.target.closest(ATOM))) setTimeout(probe, 0, true);
  }, true);
  // 松手后浏览器才给出选区时补查一次。拖选中、输入框里和已经打开的浮条都不打扰。
  on(document, 'selectionchange', e => {
    if (getSelection().isCollapsed) lastSelection = null;
    else if (!S.down && pop.hidden && !inField(e.target)) probe(true);
  });
  on(document, 'keydown', e => {
    if (e.key !== 'Escape' || pop.hidden || S.ime || composing(e) || !e.target.matches?.('#bar input,#side textarea')) return;
    e.preventDefault(); e.stopPropagation(); hidePop();  // 先收浮条，保留搜索词和批注草稿
  }, true);
  on(document, 'keyup', e => { if (e.shiftKey || e.key === 'Shift') probe(); });
  on(document, 'compositionstart', () => { S.ime = true; });
  on(document, 'compositionend', finishComposition);
  on(docEl, 'scroll', () => later(), true);              /* 宽公式左右滚动时，底色和线跟着走 */
  on(docEl, 'mousemove', e => { if (!e.buttons) S.down = false; if (!S.down && S.doc) { const c = under(e); hot(c ? c.id : null); } });
  on(docEl, 'mouseleave', () => hot(null));
  on(side, 'mouseover', e => { const el = e.target.closest('.card'), c = el && [...cards.values()].find(c => c.el === el); hot(c ? c.id : null); });
  on(side, 'mouseleave', () => hot(null));
  on(side, 'mousemove', () => { S.over = Date.now(); }); on(side, 'mouseleave', () => { S.over = 0; });      /* 鼠标正在批注上动：先不刷新，卡片不会从鼠标底下跑掉 */
  on(docEl, 'click', e => {
    if (!S.doc) return;
    const chip = e.target.closest('.chip');
    if (chip) return partOf(chip.closest('.pt').dataset.k).locked ? toast('这一段在工具外被改过，先决定那处改动') : labelMenu(chip);
    if (e.target.closest('button,.cnt,.new,.ed,summary')) return;
    if (S.tray) return place(e.target);
    const a = e.target.closest('a');
    if (!getSelection().isCollapsed) return;
    if (a) return link(a);
    const pt = e.target.closest('.pt'), blk = e.target.closest('.bd > *, .hd');
    if (pt && blk) S.last = blk;
    const at = e.target.closest(ATOM);
    const hitc = under(e), o = stage.getBoundingClientRect(), hm = !hitc && S.hl.find(m => m.bands.some(b => e.clientX - o.left >= b.l - 2 && e.clientX - o.left <= b.r + 2 && e.clientY - o.top >= b.t - 1 && e.clientY - o.top <= b.b + 1));
    if (hitc) return pick(hitc);
    if (hm && !(at && pt)) { const b = hm.bands[0]; return void setTimeout(() => showPop({ unit: hm.unit, s: hm.s, e: hm.e }, { left: b.l + o.left, top: b.t + o.top }), 1); }      /* 等松开鼠标那次检查过去，不然刚出来又被收走 */
    if (at && pt) return showPop({ unit: unitFor(hostFor(at)), s: +at.dataset.s, e: +at.dataset.e, view: '图' }, at.getBoundingClientRect());
    if (S.active) pick(null);
    const hd = pt && pt.classList.contains('fo') && e.target.closest('.hd');      /* 题目、解答：点标题那一行就能展开 */
    if (hd && hd.parentElement === pt) setFold(pt.dataset.k, !nodes.get(pt.dataset.k).inn.hidden);
  });
  on(side, 'click', e => { const a = e.target.closest('a[data-href]'); if (a && getSelection().isCollapsed) link(a); });
  on(document, 'keydown', e => { if (e.key === 'Enter' && e.target.matches && e.target.matches('a[data-href]')) link(e.target); });
  on(docEl, 'dblclick', e => {                   /* 编辑开着：双击哪里就改哪里 */
    if (!S.edit || !S.doc || e.target.closest('button,.ed,a,textarea,input')) return;
    if (S.doc.structure) {
      if (S.ime || S.move || S.tray || e.target.closest('select,summary,[contenteditable]')) return;
      const body = e.target.closest('.bd'), host = body && hostFor(body);
      if (host) {
        const sel=getSelection(), range=sel.rangeCount&&sel.getRangeAt(0);
        const pos=range && body.contains(range.startContainer) && !range.collapsed ? source(range) : null;
        compare(unitFor(host),null,body,pos?.s);
      }
      return;
    }
    const s = getSelection(), sel = s.rangeCount && !s.isCollapsed ? source(s.getRangeAt(0)) : null;
    if (sel) edit(sel.unit, sel.s);
  });
  for (const name of ['paste','drop']) on(document,name,e=>{
    if (!e.target.closest?.('.live-editor')) return;
    const data=e.clipboardData||e.dataTransfer;
    if (!data?.files.length) return;
    e.preventDefault();e.stopPropagation();
    const files=picks(data);
    if (files.length) images(files,e.target,null);
  },true);
  on(document, 'beforepaste', e => { if (S.doc && !inField(e.target)) e.preventDefault(); });      /* Safari：没点输入框时也允许粘贴 */
  on(document, 'paste', e => {
    if (S.masked) {
      if (e.clipboardData?.files.length) e.preventDefault();
      return;
    }
    if (e.target.closest?.('.live-editor')) return;
    const f = picks(e.clipboardData);
    if (!S.doc || !f.length) return;
    e.preventDefault();
    const c = !S.sel && !inField(e.target) && S.active && /^(com|new)$/.test(S.active.kind) && S.active.el.querySelector('textarea');      /* 选中了一条批注：图片进它的输入框 */
    images(f, c || e.target, S.sel);
  });
  on(document, 'dragover', e => { if (S.doc && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
  on(document, 'drop', e => {
    if (!S.doc || !e.dataTransfer.files.length) return;
    e.preventDefault();
    if (S.masked) return;
    const f = picks(e.dataTransfer);
    if (!f.length) return toast('这里只能放图片');
    const b = e.target.closest('.bd > *, .hd');
    if (b && !inField(e.target)) S.last = b;
    images(f, e.target, null);
  });
}
