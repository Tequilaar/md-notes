import { esc, LABELS, $, TOKEN, VERSION, RELEASE, bar, notice, stage, docEl, side, wires, bands, pop, toc, S, h, btn, partOf, toast, clearToasts } from './ui-base.js';
import { head, notices, closeMenu } from './ui-bar.js';
import { nodes, draw, here, back, saveAt, resume, reveal } from './ui-reader.js';
import { resetPractice } from './ui-practice.js';
import { closeReading } from './ui-split.js';
import { disarm } from './ui-approval.js';
import { cards, pick } from './ui-cards.js';
import { homeOf, orphan, setEdit } from './ui-editor.js';
import { welcome, closeGuide } from './ui-guide.js';

/* 改了正文以后说一声，带一个「撤销」。只留最近一条；更早的在顶栏一次一次往回撤 */
function done(msg, id = S.doc.undo_id) { $('#toast').querySelectorAll('[data-u]').forEach(e => e.drop()); const e = toast(msg, '撤销', () => undo(id)); e.dataset.u = id; }
function undo(id, say) { S.rv.undo = true; return run('/api/undo', { id }, () => { $('#toast').querySelector(`[data-u="${CSS.escape(id)}"]`)?.drop(); if (say) toast(say); }).finally(() => { S.rv.undo = false; }); }      /* rv.undo：「过标签」开着时，撤销完回到被撤销的那一条 */
async function call(path, body, raw, signal) {
  let r, j;
  try {
    r = await fetch(path, body === undefined ? { cache:'no-store', signal } : { method: 'POST', headers: { 'X-Mdnote-Token': TOKEN, 'Content-Type': raw ? 'application/octet-stream' : 'application/json' }, body: raw ? body : JSON.stringify(body) });
    j = await r.json();
  } catch (e) {
    throw { msg: '连不上本机的服务。你写的字还在这一页，重新打开「MD 批注」后就能继续', off: true };
  }
  if (!j.ok) throw { msg: j.error || '出错了', status: r.status, ...j };
  return j;
}
/* 服务的答复来得有早有晚。drawn：这一页换过几次内容；opening：打开过几次文件、回过几次首页。
   问的时候记下 id 和 drawn，答复到了交给 use：已经换了文件，就不画；等的时候这一页换过别的内容，分不清哪一份新，就再问一次，不拿旧的盖住新的。
   画了就返回用上的那一份，没画返回 null */
let drawn = 0, opening = 0;
async function use(id, n, d, lim) {
  while (S.id === id && n !== drawn) { n = drawn; try { d = (await call('/api/doc?f=' + encodeURIComponent(id))).doc; } catch (e) { return null; } }
  if (S.id !== id || n !== drawn) return null;
  const a = here(lim); take(d); back(a);
  return d;
}
/* 改动类请求：成功就用返回的新内容刷新页面。等答复的时候换了文件：后面的事都不做（away），没做成就说一声是哪个文件里的 */
async function act(path, body) {
  if (S.masked) throw {away:true};
  const id = S.id, n = drawn, name = S.doc && S.doc.name;
  let j;
  try { j = await call(path, { f: id, stamp: S.doc?.stamp, ...body }); } catch (e) {
    if (S.id === id) throw e;
    toast(`刚才在「${name}」里做的那一下没有成：${e.msg}`); throw { away: true };
  }
  j.undo_id = j.doc.undo_id;                               /* 「撤销」撤的是这一次。use 可能又问了一次，那时最近的改动也许已经是另一处的了 */
  j.doc = await use(id, n, j.doc, bar.offsetHeight);
  if (!j.doc) throw { away: true };
  return j;
}
const sayErr = e => { if (!e.away) toast(e.msg); };
const run = (path, body, after) => act(path, body).then(after || (() => {}), e => { sayErr(e); if (e.status === 409) refresh(); });

/* ---------------------------------------------------------------- 草稿：每按一下键就记住，刷新、重启都不丢 */
function draft(k, v) {
  if (v === null) delete S.drafts[k]; else S.drafts[k] = { ...S.drafts[k], ...v };
  S.dirty[k] = { t: S.tick = Math.max(Date.now(), (S.tick || 0) + 1), v: v === null ? null : S.drafts[k] };       /* 每条单独记，同一个文件开两个窗口也不会互相盖掉 */
  try { localStorage['draft:' + S.id] = JSON.stringify({ ...stored(localStorage['draft:' + S.id]), [k]: S.dirty[k] }); return true; } catch (e) { return false; }
}
/* 字已经存好了，草稿不用留了。等答复的时候换了文件的话，去掉的是原来那个文件的草稿，不是现在这个的 */
function sent(id, k, revision) {
  if (S.id === id && S.drafts[k] !== revision) return false;
  try {
    const saved = stored(localStorage['draft:' + id])[k];
    if (saved?.v && JSON.stringify(saved.v) !== JSON.stringify(revision)) return false;
  } catch { if (S.id !== id) return false; }
  if (S.id === id) { draft(k, null); return true; }
  const e = { [k]: { t: S.tick = Math.max(Date.now(), (S.tick || 0) + 1), v: null } };
  try { localStorage['draft:' + id] = JSON.stringify({ ...stored(localStorage['draft:' + id]), ...e }); } catch (x) { /* 存不了就只靠服务器那份 */ }
  call('/api/drafts', { f: id, set: e }).catch(() => {});
}
function stored(x) {
  try { x = typeof x === 'string' ? JSON.parse(x) : x || {}; } catch (e) { return {}; }
  const out = {}, old = Date.now() - 7 * 864e5;
  for (const [k, e] of Object.entries(x)) if (k !== '_t' && e && typeof e === 'object') { const y = 'v' in e ? e : { t: x._t || 0, v: e }; if (y.v || y.t > old) out[k] = y; }
  return out;
}
function drafts(d) {                                        /* 浏览器一份、服务器一份，每条用较新的 */
  let a = {};
  try { a = stored(localStorage['draft:' + d.id]); } catch {}
  const b = stored(d.drafts), out = {};
  for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) { const x = !b[k] || (a[k] && a[k].t > b[k].t) ? a[k] : b[k]; if (x.v) out[k] = x.v; }
  return out;
}
function flush() {                                          /* 把还没送到服务器的草稿送过去 */
  if (!Object.keys(S.dirty).length || !S.id) return Promise.resolve();
  const set = S.dirty, id = S.id; S.dirty = {};
  return call('/api/drafts', { f: id, set }).catch(() => { if (S.id === id) S.dirty = { ...set, ...S.dirty }; });
}
const OLD = 'old:';                                         /* 接记录时两边在同一个地方都有没保存的字：先写的那份，服务器给它换成这个开头的名字 */
/* 刚接上搬家以前的记录：那里面没保存的字，这一页还不知道，拿过来。这一页已经有字的地方不动 */
function adopt(d) {
  let n = 0;
  for (const [k, e] of Object.entries(stored(d.drafts))) if (e.v && !S.drafts[k] && !(k in S.dirty)) {      /* 这一页刚放弃、还没来得及告诉服务器的，不算 */
    S.drafts[k] = e.v; n++;
    try { localStorage['draft:' + S.id] = JSON.stringify({ ...stored(localStorage['draft:' + S.id]), [k]: e }); } catch (x) { /* 存不了就只靠服务器那份 */ }
  }
  if (n && Object.keys(S.drafts).some(k => /^(p|add):/.test(k) && !orphan(k))) setEdit(true, true);      /* 有改到一半的正文：和刚打开时一样，把编辑打开 */
}

/* ---------------------------------------------------------------- 打开、刷新 */
async function open(id, first) {
  if (S.live && !S.live.leave()) return;
  let j;
  const n = ++opening;
  saveAt();
  try { j = await call('/api/begin', {f: id}); } catch (e) { return n === opening ? broken(id, e) : undefined; }
  if (n !== opening || (S.live && !S.live.leave())) return;                               /* 等的时候又点了别的文件，或者回了首页：听后点的 */
  closeGuide();
  closeReading(false);
  S.ime = false; S.wait = null;                            /* 原来的打字框马上就没了，组到一半的字不会再有「组完了」 */
  clearToasts(); S.lastRemoval = null; S.stay = S.home = S.fold = null;
  S.id = id; S.folds = {}; S.filter = ''; S.shown = null; S.active = null; S.last = null; S.drafts = drafts(j.doc); S.dirty = {}; S.move = null; S.hold = S.at = null; S.doc = j.doc; setEdit(Object.keys(S.drafts).some(k => /^(p|add):/.test(k) && !orphan(k)), true); S.doc = null;
  nodes.clear(); cards.forEach(c => c.el.remove()); cards.clear(); S.shape = ''; docEl.textContent = ''; stage.classList.remove('solo');
  if (!first) { history.pushState(null, '', '?f=' + id); scrollTo(0, 0); }
  document.title = j.doc.name;
  if (!j.doc.sheet) try { S.folds = JSON.parse(localStorage['fold:' + id] || '{}'); } catch (e) { /* 没有就算了 */ }
  resetPractice(j.doc);
  take(j.doc);
  watch();
  if (S.masked) return;
  if (location.hash.length > 1) reveal(decodeURIComponent(location.hash.slice(1))); else if (!resume()) scrollTo(0, 0);
}
function broken(id, e) {
  if (S.live) { S.live.pending=true;return toast(e.msg); }
  S.id = null; S.doc = null; home(h('p', {}, e.msg, ' ', e.state === 'cloud' ? btn('从 iCloud 取下来', async ev => { ev.target.disabled = true; ev.target.textContent = '正在取…'; const n = opening; try { await call(`/api/doc?f=${id}&fetch=1`); if (n === opening) open(id, true); } catch (x) { if (n === opening) broken(id, x); } }) : btn('重试', () => open(id, true))));
}
// 组字时暂存的刷新只交给原来的页面。弹窗移除或切到别的应用时可能收不到 compositionend。
export function finishComposition() {
  S.ime = false;
  if (!S.wait) return;
  const d = S.wait, n = drawn, id = S.id;
  S.wait = null;
  setTimeout(() => { if (id && S.id === id && n === drawn) take(d); }, 0);
}
function take(d) {
  if (S.live) { S.live.pending=true;return; }
  disarm();
  drawn++;
  if (S.ime) { S.wait = d; return; }                       /* 中文输入法正在组字，先不动页面 */
  const loose = x => !!x && x.notes.some(n => n.kind === 'moved'), linked = loose(S.doc) && !loose(d);
  const old = S.doc ? S.doc.parts : []; S.doc = d; S.held = false;
  const removed = S.lastRemoval;
  if (removed && (removed.doc !== S.id || removed.at !== d.undo_id ||
      d.comments.some(c => c.id === removed.id && !c.deleted_root))) S.lastRemoval = null;
  if (linked) adopt(d);
  if (!d.sheet && S.filter) { S.filter = ''; S.shown = null; }      /* 标签都没有了，按钮也就不画了：不能还藏着一部分正文 */
  S.added = S.shown ? new Set(d.parts.filter(p => !old.some(o => o.key === p.key)).map(p => p.key)) : null;
  for (const p of d.parts) {                               /* 正在改的这一段，别处只动了标签：把新标签放进正在改的字里，不算冲突 */
    const x = S.drafts['p:' + p.key], o = x && x.base !== p.hash && old.find(o => o.key === p.key && o.hash === x.base), t = o ? relabel(o.raw, p.raw, x.text) : null;
    if (t !== null) draft('p:' + p.key, { text: t, raw: p.raw.trimEnd(), base: p.hash });
  }
  for (const k of Object.keys(S.drafts)) if (k.startsWith('p:') && !partOf(k.slice(2))) {      /* 上级标题改了名：正在改的那一段只是换了名字，字跟过去 */
    const x = S.drafts[k], m = d.parts.filter(p => p.hash === x.base && !S.drafts['p:' + p.key]), at = d.parts[old.findIndex(p => 'p:' + p.key === k)], to = m.length === 1 ? m[0] : old.length === d.parts.length && m.includes(at) ? at : null;      /* 好几段一模一样：看它排在第几 */
    if (to) { draft('p:' + to.key, x); draft(k, null); }
  }
  if (old.length === d.parts.length) for (const k of Object.keys(S.drafts)) if (k.startsWith('add:') && !partOf(homeOf(k))) {
    const i = old.findIndex(p => p.key === homeOf(k)), p = d.parts[i], nk = p && `add:${k.split(':')[1]}:${p.key}`;
    if (p && p.level === old[i].level && !S.drafts[nk]) { draft(nk, S.drafts[k]); draft(k, null); }
  }
  for (const [k, x] of Object.entries(S.drafts)) if (k.startsWith('new:') && x.unit !== undefined) {
    const c = d.comments.find(c => c.id === k.slice(4));   /* 在另一个窗口里已经存过了 */
    if (c && c.text.trim() === (x.text || '').trim() && (x.tags || []).every(t => (c.tags || []).includes(t))) draft(k, null); else rebase(x);      /* 又添了快捷标签的不算存过：再存一次会补上 */
  }
  draw();
}
/* 一段从 a 变成 b，只动了一处标签（「标签：」那一行，或者表格里一行的标签那一格）：在 text 里照样动这一处，返回改好的字。别的情况返回 null */
function relabel(a, b, text) {
  const A = a.split('\n'), B = b.split('\n'), T = text.split('\n'), LINE = /^标签[：:]/;
  let i = 0; while (i < A.length && i < B.length && A[i] === B[i]) i++;
  const more = (P, Q, n) => (n === 1 || (n === 2 && Q[2] === '')) && i === 1 && LINE.test(Q[1]) && P.slice(1).join('\n') === Q.slice(1 + n).join('\n') && T[0] === A[0], add = B.length - A.length;      /* Q 比 P 只多了标题下面写标签的那一行（可能还带一个空行） */
  if (add > 0) return more(A, B, add) && !LINE.test(T[1] || '') ? [T[0], ...B.slice(1, 1 + add), ...T.slice(1)].join('\n') : null;      /* 原来没写标签，现在写了 */
  if (add < 0) return more(B, A, -add) && A.slice(1, 1 - add).every((x, n) => (T[1 + n] || '') === x) ? [T[0], ...T.slice(1 - add)].join('\n') : null;      /* 倒过来：那一行又没有了（撤销） */
  if (i === A.length || A.slice(i + 1).join('\n') !== B.slice(i + 1).join('\n')) return null;
  const c = A[i].split('|'), d = B[i].split('|'), k = c.length === d.length && c.length > 1 ? c.map((x, n) => n).filter(n => c[n] !== d[n]) : [], lab = s => ['', ...LABELS].includes(s.trim());
  if (!(LINE.test(A[i]) && LINE.test(B[i])) && !(k.length === 1 && lab(c[k[0]]) && lab(d[k[0]]))) return null;
  const at = T.indexOf(A[i]);                              /* 有两行一模一样：分不清是哪一行，照旧算冲突 */
  return at < 0 || A.indexOf(A[i]) !== A.lastIndexOf(A[i]) || T.indexOf(A[i], at + 1) >= 0 ? null : [...T.slice(0, at), B[i], ...T.slice(at + 1)].join('\n');
}
/* 正文变了，还没保存的批注跟着找新位置；找不准就标出来，由你重新选 */
function rebase(x) {
  const p = partOf(x.unit);
  if (!p) { x.lost = true; return; }
  if (x.base === p.hash || x.s === undefined) return;
  const at = [], pre = x.pre || '', suf = x.suf || '';
  for (let i = p.raw.indexOf(x.quote); i >= 0; i = p.raw.indexOf(x.quote, i + 1)) at.push([i, p.raw.slice(0, i).endsWith(pre), p.raw.slice(i + x.quote.length).startsWith(suf)]);
  const both = at.filter(z => z[1] && z[2]), one = at.filter(z => (pre && z[1]) || (suf && z[2])), hit = both.length === 1 ? both : one, a = hit.length === 1 ? hit[0][0] : -1;
  if (a >= 0) { x.s = a; x.e = a + x.quote.length; x.base = p.hash; x.lost = false; } else x.lost = true;
}
async function refresh() {
  const id = S.id, n = drawn;
  if (!id) return;
  try { const j = await call('/api/doc?f=' + encodeURIComponent(id)); return await use(id, n, j.doc); }      /* AI 在上面加了东西，正在读的那一行不跑掉 */ catch (e) { if (S.id !== id) return; if (e.state) broken(id, e); else toast(e.msg); }
}
// 切到另一屏后，浏览器仍会保留输入焦点。只让正在进行的交互推迟更新。
const typing = () => document.activeElement?.isContentEditable || /^(TEXTAREA|INPUT)$/.test(document.activeElement?.tagName);
const busy = () => !!S.live || S.ime || S.down || !pop.hidden ||
  (document.hasFocus() && (Date.now() - (S.over || 0) < 4000 || typing()));
let off = false, stale = false;
let controller, timer, serial = 0;
const held = () => busy() || (!getSelection().isCollapsed && !typing()) || (S.go && Date.now() < S.go.end);
function stopWatch() {
  serial++;
  controller?.abort();
  clearTimeout(timer);
}
function watch(immediate = false) {
  stopWatch();
  const id = S.id, generation = serial;
  if (!id || !S.doc || document.hidden) return;
  const live = () => generation === serial && S.id === id && !!S.doc;
  const again = (ms, check = false) => {
    if (live()) timer = setTimeout(() => watch(check), ms);
  };
  async function check() {
    const rev = S.doc.rev;
    const poll = immediate || S.pollOnly || off;
    const url = poll ? '/api/rev?f='+id : '/api/wait?f='+id+'&rev='+encodeURIComponent(rev);
    controller = new AbortController();
    const pending = controller;
    const timeout = setTimeout(() => pending.abort(), poll ? 4000 : 24000);
    try {
      const j = await call(url, undefined, false, pending.signal);
      if (!live()) return;
      if (off) { off = false; notices(); }
      if (!stale && VERSION && ((j.version || '') !== VERSION || (j.release || '') !== RELEASE)) {
        stale = true;
        notices();
      }
      if (j.rev !== S.doc.rev && rev === S.doc.rev) {
        disarm();
        if (held()) {
          if (!S.held) { S.held = true; updateSignal('有新内容'); }
          return again(300, true);
        }
        const n = drawn, {doc} = await call('/api/doc?f='+id, undefined, false, pending.signal);
        if (!live() || n !== drawn) return again(0);
        if (held()) { S.held = true; updateSignal('有新内容'); return again(300, true); }
        const changed = S.doc.practice?.score !== doc.practice?.score;
        // 自动同步可能先于用户的按键到达。保留当时正看的目标，交给过标签核对。
        const review = S.rv, current = review?.cur;
        if (review?.on && current && !review.busy &&
            partOf(current.k)?.hash !== doc.parts.find(p => p.key === current.k)?.hash) {
          review.recheck = current;
          review.twice = null;
        }
        await use(id, n, doc);
        if (live()) updateSignal(S.masked ? '有更新' : changed ? '错分已更新' : '已同步');
      }
    } catch (e) {
      if (!live()) return;
      // 页面重载会先中断长轮询。等卸载和切页事件完成，避免误报离线并挤动阅读位置。
      if (e.off && !off) {
        await new Promise(resolve => setTimeout(resolve,150));
        if (!live() || document.hidden) return;
        off = true;
        notices();
      }
      if (e.state && !held()) await refresh();
      return again(1200, true);
    } finally { clearTimeout(timeout); }
    again(S.pollOnly ? 1250 : 0);
  }
  check().catch(() => again(1200, true));
}
function updateSignal(text) {
  const b = $('#sync-state');
  if (!b) return;
  b.textContent = text;
  b.hidden = false;
  clearTimeout(S.signalTimer);
  if (!S.held) S.signalTimer = setTimeout(() => { b.hidden = true; }, 2500);
}

/* ---------------------------------------------------------------- 首页 */
let picking = false;
export async function pickFile() {
  const picker = window.webkit?.messageHandlers?.mdnotePick;
  if (picker && window === window.top) {
    try { picker.postMessage('pick'); } catch { toast('未能打开选择文件窗口，请重试'); }
    return;
  }
  if (picking) return;
  picking = true;
  const hint = toast('正在打开选择文件窗口…');
  try {
    const j = await call('/api/open', {});
    if (j.id) open(j.id);
  } catch (e) { toast(e.msg); }
  finally { picking = false; hint.drop(); }
}
async function home(extra) {
  if (S.live && !S.live.leave()) return;
  closeGuide();
  closeReading(false);
  stopWatch(); resetPractice({}); opening++; saveAt(); clearToasts(); S.lastRemoval = null; S.id = null; S.doc = null; S.ime = false; S.wait = null; document.title = 'MD 批注'; head(); toc.hidden = true; S.tocSig = ''; notice.textContent = ''; side.textContent = ''; cards.clear(); nodes.clear(); S.shape = ''; bands.textContent = wires.textContent = '';
  stage.classList.add('solo');
  const pick = btn('打开 MD 文件…', async () => {
    pick.disabled = true;
    try { await pickFile(); } finally { pick.disabled = false; }
  }, 'main');
  const list = h('ul', { hidden: true });
  const page=welcome(pick,list,extra);
  docEl.replaceChildren(page.root);
  try {
    const { files } = await call('/api/files');
    if (!page.root.isConnected) return;
    list.hidden = !files.length;
    page.ready(files.length);
    list.append(...files.map(f => h('li', {}, btn('', () => open(f.id), '', { html: `${esc(f.name)}<small>${esc(f.dir)}${f.state === 'missing' ? ' · 找不到这个文件了' : f.state === 'cloud' ? ' · 还在 iCloud' : ''}</small>` }),
      btn('移出', ev => call('/api/forget', { f: f.id }).then(() => {
        ev.target.closest('li')?.remove();
        if (!list.childElementCount) {list.hidden=true;page.ready(0);}
      }), 'bare', { title: '只从这张列表里移走，不动文件' }))));
  } catch (e) { toast(e.msg); }
}

export { done, undo, call, drawn, use, act, sayErr, run, draft, sent, flush, OLD, open, take, refresh, off, stale, home };

export function initSession({on, clean}) {
  const timer = setInterval(flush, 1000);
  clean(() => { clearInterval(timer); stopWatch(); });
  on(window, 'pagehide', () => {
    if (Object.keys(S.dirty).length && S.id) fetch('/api/drafts', { method: 'POST', keepalive: true, headers: { 'X-Mdnote-Token': TOKEN, 'Content-Type': 'application/json' }, body: JSON.stringify({ f: S.id, set: S.dirty }) });
  });
  for (const name of ['focus','pageshow','online','visibilitychange']) {
    on(window, name, () => watch(true));
  }
  on(window, 'blur', () => {
    S.down = false; S.over = 0;
    closeMenu();
    finishComposition();
  });
  on(window, 'pagehide', stopWatch, true);
}
