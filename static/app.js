/* MD 批注的页面。左边目录，中间正文，右边批注卡，正文和卡片之间连线。正文的渲染和位置在 render.js。 */
(function () {
'use strict';
const R = MdRender.make(markdownit, katex), esc = R.esc, LABELS = R.LABELS;
const $ = s => document.querySelector(s), TOKEN = $('meta[name=mdnote-token]').content;
const VERSION = $('meta[name=mdnote-version]')?.content || '', RELEASE = $('meta[name=mdnote-release]')?.content || '', GUIDE = $('meta[name=mdnote-guide]')?.content || '';      /* 服务告诉页面：自己是哪一版、装的是哪一份，给 AI 的说明放在哪里 */
const bar = $('#bar'), notice = $('#notice'), stage = $('#stage'), docEl = $('#doc'), side = $('#side'), wires = $('#wires'), bands = $('#bands'), pop = $('#pop'), tray = $('#tray'), toc = $('#toc');
const WHO = { user: '我', claude: 'Claude', codex: 'Codex', gemini: 'Gemini', tool: '工具' };
const S = { id: null, doc: null, drafts: {}, folds: {}, filter: '', shown: null, done: false, active: null, sel: null, tray: null, down: false, ime: false, dirty: {}, last: null, find: null, edit: false, hl: [], at: null, hold: null };
const narrow = matchMedia('(max-width: 960px)'), slim = matchMedia('(max-width: 1180px)');      /* slim：三栏放不下，目录改成点一下才出来 */

/* ---------------------------------------------------------------- 小工具 */
function h(tag, props, ...kids) {
  const [t, ...c] = tag.split('.'), e = document.createElement(t || 'div');
  if (c.length) e.className = c.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'spellcheck') { e.spellcheck = v !== 'false'; continue; }
    if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'html') e.innerHTML = v;
    else if (k in e && k !== 'list') e[k] = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat().filter(x => x !== null && x !== undefined && x !== false));
  return e;
}
const btn = (label, onclick, cls = '', props = {}) => h('button' + (cls ? '.' + cls.split(' ').join('.') : ''), { type: 'button', onclick, ...props }, label);
const { toCP, fromCP } = R;                                  /* 服务器按字数，浏览器按 UTF-16 */
const partOf = k => S.doc.parts.find(p => p.key === k);
const pad = n => String(n).padStart(2, '0');
const composing = e => e.isComposing || e.keyCode === 229;      /* 输入法正在用这一下按键。Safari 的引擎里，回车选字的那一下是组完字以后才来的，只认得出 229 */
function when(iso) {
  const d = new Date(iso), n = new Date();
  if (isNaN(d)) return '';
  const t = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return d.toDateString() === n.toDateString() ? t : `${d.getMonth() + 1}/${d.getDate()} ${t}`;
}
function newId() {
  const d = new Date();
  return `c-${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}-${Math.random().toString(16).slice(2, 8).padEnd(6, '0')}`;
}
function moving(id) { S.hint?.drop(); S.move = id; S.hint = toast('选中正文里的几个字，再点「连到这里」', '算了', () => { S.move = null; }, 15000, () => { if (S.move === id) S.move = null; }); }
function toast(msg, act, fn, ms, end) {
  const e = h('div', {}, msg, act ? btn(act, () => { e.drop(); fn(); }) : null), kind = msg.replace(/\d+/g, '');
  if (!act) for (const o of [...$('#toast').children]) if (o.dataset.kind === kind) o.drop();      /* 同一种提醒只留最新的 */
  const tm = setTimeout(() => { e.remove(); if (end) end(); }, ms || (act ? 9000 : 4200));
  e.drop = () => { clearTimeout(tm); e.remove(); }; if (!act) e.dataset.kind = kind;
  $('#toast').append(e);
  return e;
}
const clearToasts = () => [...$('#toast').children].forEach(e => e.drop());      /* 换了文件：旧文件的「撤销」不能再点 */
/* 改了正文以后说一声，带一个「撤销」。只留最近一条；更早的在顶栏一次一次往回撤 */
function done(msg, id = S.doc.undo_id) { $('#toast').querySelectorAll('[data-u]').forEach(e => e.drop()); const e = toast(msg, '撤销', () => undo(id)); e.dataset.u = id; }
function undo(id, say) { S.rv.undo = true; return run('/api/undo', { id }, () => { $('#toast').querySelector(`[data-u="${CSS.escape(id)}"]`)?.drop(); if (say) toast(say); }).finally(() => { S.rv.undo = false; }); }      /* rv.undo：「过标签」开着时，撤销完回到被撤销的那一条 */
async function call(path, body, raw) {
  let r, j;
  try {
    r = await fetch(path, body === undefined ? { cache: 'no-store' } : { method: 'POST', headers: { 'X-Mdnote-Token': TOKEN, 'Content-Type': raw ? 'application/octet-stream' : 'application/json' }, body: raw ? body : JSON.stringify(body) });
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
  while (S.id === id && n !== drawn) { n = drawn; try { d = (await call('/api/doc?f=' + encodeURIComponent(id))).doc; } catch (e) { break; } }      /* 问不到（服务停了）：先用手上的，接上以后会自己刷新 */
  if (S.id !== id) return null;
  const a = here(lim); take(d); back(a);
  return d;
}
/* 改动类请求：成功就用返回的新内容刷新页面。等答复的时候换了文件：后面的事都不做（away），没做成就说一声是哪个文件里的 */
async function act(path, body) {
  const id = S.id, n = drawn, name = S.doc && S.doc.name;
  let j;
  try { j = await call(path, { f: id, ...body }); } catch (e) {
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
  S.dirty[k] = { t: Date.now(), v: v === null ? null : S.drafts[k] };       /* 每条单独记，同一个文件开两个窗口也不会互相盖掉 */
  try { localStorage['draft:' + S.id] = JSON.stringify({ ...stored(localStorage['draft:' + S.id]), [k]: S.dirty[k] }); } catch (e) { /* 存不了就只靠服务器那份 */ }
}
/* 字已经存好了，草稿不用留了。等答复的时候换了文件的话，去掉的是原来那个文件的草稿，不是现在这个的 */
function sent(id, k) {
  if (S.id === id) return draft(k, null);
  const e = { [k]: { t: Date.now(), v: null } };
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
  const a = stored(localStorage['draft:' + d.id]), b = stored(d.drafts), out = {};
  for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) { const x = !b[k] || (a[k] && a[k].t > b[k].t) ? a[k] : b[k]; if (x.v) out[k] = x.v; }
  return out;
}
function flush() {                                          /* 把还没送到服务器的草稿送过去 */
  if (!Object.keys(S.dirty).length || !S.id) return Promise.resolve();
  const set = S.dirty, id = S.id; S.dirty = {};
  return call('/api/drafts', { f: id, set }).catch(() => { if (S.id === id) S.dirty = { ...set, ...S.dirty }; });
}
setInterval(flush, 1000);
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
addEventListener('pagehide', () => {
  if (Object.keys(S.dirty).length && S.id) fetch('/api/drafts', { method: 'POST', keepalive: true, headers: { 'X-Mdnote-Token': TOKEN, 'Content-Type': 'application/json' }, body: JSON.stringify({ f: S.id, set: S.dirty }) });
});

/* ---------------------------------------------------------------- 打开、刷新 */
async function open(id, first) {
  let j;
  const n = ++opening;
  saveAt();
  try { j = await call('/api/doc?f=' + encodeURIComponent(id)); } catch (e) { return n === opening ? broken(id, e) : undefined; }
  if (n !== opening) return;                               /* 等的时候又点了别的文件，或者回了首页：听后点的 */
  S.ime = false; S.wait = null;                            /* 原来的打字框马上就没了，组到一半的字不会再有「组完了」 */
  clearToasts(); S.stay = S.home = S.fold = null;
  S.id = id; S.folds = {}; S.filter = ''; S.shown = null; S.active = null; S.last = null; S.drafts = drafts(j.doc); S.dirty = {}; S.move = null; S.hold = S.at = null; S.doc = j.doc; setEdit(Object.keys(S.drafts).some(k => /^(p|add):/.test(k) && !orphan(k)), true); S.doc = null;
  nodes.clear(); cards.forEach(c => c.el.remove()); cards.clear(); shape = ''; docEl.textContent = ''; stage.classList.remove('solo');
  if (!first) { history.pushState(null, '', '?f=' + id); scrollTo(0, 0); }
  document.title = j.doc.name;
  if (!j.doc.sheet) try { S.folds = JSON.parse(localStorage['fold:' + id] || '{}'); } catch (e) { /* 没有就算了 */ }
  take(j.doc);
  if (location.hash.length > 1) reveal(decodeURIComponent(location.hash.slice(1))); else if (!resume()) scrollTo(0, 0);
}
function broken(id, e) {
  S.id = null; S.doc = null; home(h('p', {}, e.msg, ' ', e.state === 'cloud' ? btn('从 iCloud 取下来', async ev => { ev.target.disabled = true; ev.target.textContent = '正在取…'; const n = opening; try { await call(`/api/doc?f=${id}&fetch=1`); if (n === opening) open(id, true); } catch (x) { if (n === opening) broken(id, x); } }) : btn('重试', () => open(id, true))));
}
function take(d) {
  drawn++;
  if (S.ime) { S.wait = d; return; }                       /* 中文输入法正在组字，先不动页面 */
  const loose = x => !!x && x.notes.some(n => n.kind === 'moved'), linked = loose(S.doc) && !loose(d);
  const old = S.doc ? S.doc.parts : []; S.doc = d; S.held = false;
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
  try { const j = await call('/api/doc?f=' + encodeURIComponent(id)); await use(id, n, j.doc); }      /* AI 在上面加了东西，正在读的那一行不跑掉 */ catch (e) { if (S.id !== id) return; if (e.state) broken(id, e); else toast(e.msg); }
}
const busy = () => S.ime || S.down || !pop.hidden || Date.now() - (S.over || 0) < 4000 || (document.activeElement && /^(TEXTAREA|INPUT)$/.test(document.activeElement.tagName));
let off = false, stale = false;
setInterval(async () => {
  if (!S.id || !S.doc || document.hidden || (S.go && Date.now() < S.go.end)) return;
  const id = S.id;
  try {
    const j = await call('/api/rev?f=' + id);
    if (S.id !== id) return;
    if (off) { off = false; notices(); }
    if (!stale && VERSION && ((j.version || '') !== VERSION || (j.release || '') !== RELEASE)) { stale = true; notices(); }      /* 工具换了版本（更新、退回，或者同一个版本号重装了一次），这一页还是原来的 */
    if (j.rev === S.doc.rev) { if (S.held) { S.held = false; head(); } return; }
    if (S.go && Date.now() < S.go.end) return;
    if (busy()) { if (!S.held) { S.held = true; head(); } } else refresh();
  } catch (e) { if (e.off && !off) { off = true; notices(); } else if (e.state && S.id === id && !busy()) refresh(); }
}, 2000);

/* ---------------------------------------------------------------- 首页 */
async function home(extra) {
  opening++; saveAt(); clearToasts(); S.id = null; S.doc = null; S.ime = false; S.wait = null; document.title = 'MD 批注'; head(); toc.hidden = true; tocSig = ''; notice.textContent = ''; side.textContent = ''; cards.clear(); nodes.clear(); shape = ''; bands.textContent = wires.textContent = '';
  stage.classList.add('solo');
  const pick = btn('打开 MD 文件…', async () => {
    pick.disabled = true;
    try { const j = await call('/api/open', {}); if (j.id) open(j.id); } catch (e) { toast(e.msg); }
    pick.disabled = false;
  }, 'main');
  const list = h('ul', { hidden: true });
  docEl.replaceChildren(h('div.home', {}, h('h1', {}, 'MD 批注'), extra || h('p', {}, '打开任意一个 Markdown 文件，在这里看、改、批注。'), pick, list));
  try {
    const { files } = await call('/api/files');
    list.hidden = !files.length;
    list.append(...files.map(f => h('li', {}, btn('', () => open(f.id), '', { html: `${esc(f.name)}<small>${esc(f.dir)}${f.state === 'missing' ? ' · 找不到这个文件了' : f.state === 'cloud' ? ' · 还在 iCloud' : ''}</small>` }),
      btn('移出', ev => call('/api/forget', { f: f.id }).then(() => ev.target.closest('li').remove()), 'bare', { title: '只从这张列表里移走，不动文件' }))));
  } catch (e) { toast(e.msg); }
}

/* ---------------------------------------------------------------- 顶栏 */
function waiting() {
  const d = S.doc;
  return [...d.pending.map(p => 'p:' + p.key), ...d.suggestions.map(s => s.id), ...d.comments.filter(c => c.status === 'answered').map(c => c.id)];
}
function head() {
  const d = S.doc;
  if (!d) { bar.hidden = true; rvSync(); return; }      /* 回到首页：下面那条「过标签」也收掉 */
  bar.hidden = false;
  if (bar.contains(document.activeElement) && document.activeElement.tagName === 'INPUT') return updateHead();
  const find = h('input', { type: 'search', placeholder: '查找或跳转', 'aria-label': '查找或跳转', autocomplete: 'off', oninput: e => search(e.target), onfocus: e => search(e.target), onkeydown: searchKey, onblur: () => { if (menuEl && menuEl.dataset.find) closeMenu(); } });
  bar.replaceChildren(
    btn('目录', () => showToc(toc.hidden), 'tocb', { title: '显示或收起左边的目录', 'aria-expanded': String(!toc.hidden), 'aria-controls': 'toc' }),
    btn('', e => fileMenu(e.currentTarget), 'name', { html: `<b>${esc(d.name)}</b><small><bdi>${esc(d.dir.replace(/^\/Users\/[^/]+/, '~'))}</bdi></small>`, title: d.dir }),
    h('span', { id: 'live' }), find, btn(S.edit ? '编辑中' : '编辑', () => setEdit(!S.edit), 'edb' + (S.edit ? ' on' : ''), { title: S.edit ? '点一下关掉，之后只能批注和标记' : '打开后才能改正文', 'aria-pressed': String(S.edit) }), btn('更多', e => moreMenu(e.currentTarget), '', { 'aria-haspopup': 'menu' }));
  updateHead();
}
function updateHead() {
  const d = S.doc, live = $('#live'), n = waiting().length;
  if (!live) return;
  rvFit();                                                 /* 先看「过标签」还该不该开着，「过标签」那个按钮才画得对 */
  live.replaceChildren(...[
    S.held && btn('有新内容，更新', refresh, 'todo'),
    d.undo && btn(`撤销「${d.undo}」`, () => undo(d.undo_id), 'bare', { title: '只撤销这一次改动（⌘Z）' }),
    n > 0 && btn(`待我看 ${n}`, next, 'todo'),
    d.sheet && h('span.seg', { role: 'group', 'aria-label': '按标签显示' }, ['', ...LABELS].map(l => btn(l || '全部', () => filter(l), S.filter === l ? 'on' : '', { 'aria-pressed': String(S.filter === l), ...countOn(l) }))),
    d.sheet && d.counts && btn('过标签', () => review(!S.rv.on), 'rvb' + (S.rv.on ? ' on' : ''), { title: '一条一条过还是待定的条目，每条由你定：必抄、可删，或者先留着', 'aria-pressed': String(S.rv.on), 'aria-controls': 'rv' }),
  ].filter(Boolean));
  rvSync();                                                /* 页面每画一次都经过这里：下面那条「过标签」跟着现在的内容走 */
}
let nth = -1;
function next() {
  const w = waiting();
  if (!w.length) return;
  nth = (nth + 1) % w.length;
  goto(w[nth]);
}
let menuEl = null;
function closeMenu() { if (menuEl) { menuEl.remove(); menuEl = null; } }
function menu(at, items) {
  closeMenu();
  menuEl = h('div.menu', { role: 'menu' }, items.filter(Boolean));
  document.body.append(menuEl);
  const r = at.getBoundingClientRect();
  menuEl.style.position = 'fixed';
  menuEl.style.left = Math.max(8, Math.min(r.left, innerWidth - menuEl.offsetWidth - 10)) + 'px';
  const below = r.bottom + 6 + menuEl.offsetHeight < innerHeight || r.top < menuEl.offsetHeight;
  menuEl.style.top = (below ? r.bottom + 6 : r.top - 6 - menuEl.offsetHeight) + 'px';
  return menuEl;
}
const item = (label, fn, small, on) => btn('', () => { closeMenu(); fn(); }, on ? 'on' : '', { role: 'menuitem', html: `<span>${esc(label)}${small ? `<small>${esc(small)}</small>` : ''}</span>` });
async function fileMenu(at) {
  const m = menu(at, [item('打开别的 MD 文件…', () => call('/api/open', {}).then(j => j.id && open(j.id), e => toast(e.msg))), item('回到首页', () => { history.pushState(null, '', '/'); home(); }), item('在 Finder 里显示', () => call('/api/reveal', { f: S.id })), item('去工作台', () => { location.href = 'http://127.0.0.1:8790/'; }), h('hr')]);
  const { files } = await call('/api/files').catch(() => ({ files: [] }));
  m.append(...files.filter(f => f.id !== S.id && f.state === 'ok').slice(0, 8).map(f => item(f.name, () => open(f.id), f.dir)));
}
function moreMenu(at) {
  const d = S.doc, solved = d.comments.filter(c => c.status === 'resolved').length;
  menu(at, [
    item('复制给 AI', copyForAI, '把一句话贴给 Claude 或 Codex，它就知道去哪里看'),
    item(S.done ? '不显示已解决的批注' : `显示已解决的批注（${solved}）`, () => { S.done = !S.done; draw(); }),
    h('hr'),
    item('全部收起', () => foldAll(true)), item('全部展开', () => foldAll(false)),
    h('hr'),
    item('导出…', () => exportForm(at), '做成一个自己就能看的 .html，能发给别人、在手机上看、打印'),
    item((d.strict ? '✓ ' : '') + '先同意再改', () => run('/api/mode', { strict: !d.strict }, () => toast(d.strict ? '已关掉：别的程序改了文件，这里会直接显示新内容' : '已打开：别的程序改了文件，会先问你')), d.strict ? 'AI 直接改了文件时，这里仍显示你认可的版本并问你' : '现在：文件被别的程序改了，会直接显示新内容'),
    VERSION && h('hr'), VERSION && h('div.none.ver', {}, 'MD 批注 ' + VERSION),
  ]);
}
/* 导出：只读。服务把一个 .html 写进数据文件夹的 exports，这里只是把几个选项送过去；选项和 mdnote export 的一样 */
function exportForm(at) {
  const d = S.doc, o = S.exp = { solutions: 'fold', examples: true, columns: 1, marks: false, pdf: false, ...S.exp, only: S.filter || '' };      /* 条目先跟着现在按哪个标签看 */
  const seg = (k, opts) => h('span.seg', { role: 'group' }, opts.map(([v, t]) => btn(t, e => { o[k] = v; [...e.currentTarget.parentElement.children].forEach(b => { const on = b === e.currentTarget; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); }); }, o[k] === v ? 'on' : '', { 'aria-pressed': String(o[k] === v) })));
  const row = (t, x) => h('div.frow', {}, h('span', {}, t), x);
  const tick = (k, t) => h('label.frow', {}, h('input', { type: 'checkbox', checked: !!o[k], onchange: e => { o[k] = e.target.checked; } }), h('span', {}, t));
  const msg = h('span.msg'), go = btn('导出', async () => {
    go.disabled = true; go.textContent = '正在导出…'; msg.textContent = '';
    try {
      const j = await call('/api/export', { f: S.id, ...o });
      if (menuEl === m) closeMenu();
      toast(`已导出：${j.name}${j.pdf ? '，还有一份 PDF' : ''}`, '在访达里显示', () => call('/api/export/reveal', { name: j.pdf || j.name }).catch(e => toast(e.msg)), 20000);
      if (j.notes.length) toast(j.notes.join('；'), '知道了', () => {}, 20000);
    } catch (e) { go.disabled = false; go.textContent = '导出'; if (m.isConnected) msg.textContent = e.msg; else toast('没有导出：' + e.msg, '知道了', () => {}, 20000); }      /* 表单已经收起来了：在下面说 */
  }, 'main');
  const m = menu(at.isConnected ? at : bar.lastElementChild, [      /* 「更多」开着的时候页面刷新过：顶栏的按钮换了一批 */
    h('b', {}, '导出成一个 .html'),
    d.sheet && row('条目', seg('only', [['', '全部'], ...LABELS.map(l => [l, l])])),
    d.sheet && row('解答', seg('solutions', [['fold', '收着'], ['show', '展开'], ['hide', '不要']])),
    row('打印', seg('columns', [[1, '一栏'], [2, '两栏'], [3, '三栏'], [4, '四栏']])),
    d.sheet && tick('examples', '带上例题和题目'),
    tick('marks', '把我做的标记画成底色'),
    tick('pdf', '再做一份 PDF（要有 Google Chrome）'),
    h('small', {}, '只有正文和标签，批注不在里面。不改 MD。文件放进本机数据文件夹的 exports，导出后可以在访达里显示。'),
    h('div.frow', {}, go, btn('取消', closeMenu), msg),
  ]);
  m.classList.add('form'); m.setAttribute('role', 'dialog'); m.setAttribute('aria-label', '导出');
}
function copyForAI() {
  const t = `请处理这个文件里等回答的批注。先运行：\nmdnote todo "${S.doc.path}"\n用法见 mdnote --help${GUIDE ? ' 和 ' + GUIDE : ''}。不要直接改 MD 正文，修改用 mdnote suggest 提出来，由我决定。`;
  navigator.clipboard.writeText(t).then(() => toast('已复制，贴给 Claude 或 Codex 就行'), () => toast('没能复制，请再点一次'));
}
function notices() {
  const d = S.doc, out = [];
  if (off) out.push(h('div.err', {}, h('span', {}, '本机的服务停了。你写的字还在这一页；从 Dock 重新打开「MD 批注」后会自动接上。')));
  if (stale) out.push(h('div', {}, h('span', {}, '工具换过版本了，这一页还是原来的。刷新以后才用上现在的版本；没保存的字会留着。'), btn('刷新', () => location.reload(), 'main')));
  if (d) {
    for (const n of d.notes) if (n.kind === 'moved') {      /* 文件搬过家或改过名：本机以前的记录还在旧路径名下，先问，不悄悄从头开始 */
      const unsure = n.from.length > 0 && n.from.every(x => x.unsure), one = n.from.length === 1 && !unsure && n.from[0], short = p => p.replace(/^\/Users\/[^/]+/, '~'), names = n.from.map(x => short(x.path)).join('、');
      const say = one ? `它看起来是从「${short(one.path)}」搬过来或改了名的。`
        : unsure ? `以前用过一个同名的文件「${names}」，现在那里找不到了；可是内容差得多，工具拿不准是不是同一份。是同一份的话，让 AI 运行 mdnote moved --changed 旧路径 新路径 接上。`      /* 拿不准的只提醒，不给按钮 */
        : '如果它是搬过来或改过名的，让 AI 运行 mdnote moved 旧路径 新路径 接上' + (n.from.length ? '；旧路径可能是：' + names : '') + '。';
      out.push(h('div', {}, h('span', {}, '本机没有这份文件以前的记录（认可的版本、旧版本、草稿）。' + say + '决定之前可以看和批注，先不能改正文。'),
        one && btn('接上原来的记录', async () => { await flush(); if (S.id === d.id) run('/api/moved', { from: one.id }, () => toast('接上了，以前的记录都在')); }, 'main'), btn('就从现在这一版开始', () => run('/api/fresh', {}))));
    }
    if (d.danger) out.push(h('div.err', {}, h('span', {}, '这个文件突然少了很多内容。下面显示的是你上次认可的版本，先决定要不要恢复。'), btn('恢复整个文件', () => run('/api/restore', {}), 'main'), btn('就用现在的', () => run('/api/mode', { strict: true, rev: d.rev }))));
    else if (d.pending.length) out.push(h('div', {}, h('span', {}, `有 ${d.pending.length} 处在工具外被直接改过，页面显示的还是你认可的版本。`), btn('逐个看', next), d.pending.some(p => p.kind === 'changed') && btn('改动全部保留', () => run('/api/pending', { keep: true, seen: Object.fromEntries(d.pending.map(p => [p.key, p.v])) }))));
    for (const n of d.notes) if (n.kind === 'lost') out.push(h('div', {}, h('span', {}, `批注文件里少了 ${n.n} 条以前的批注，本机还有一份。`), btn('补回来', () => run('/api/restore-log', {}))));
    for (const k of Object.keys(S.drafts).filter(k => orphan(k) || k.startsWith(OLD))) {
      const x = S.drafts[k], t = [x.title, x.text].filter(s => (s || '').trim()).join('\n\n');
      if (!t.trim() || x.text === x.raw) { draft(k, null); continue; }      /* 一个字都没改过 */
      out.push(h('div', {}, h('span', {}, k.startsWith(OLD) ? '搬家以前，你在这份文件里有一处字没保存；接上记录以前，你在同一个地方又写了别的。后写的还在原处，先写的是这一份：' : `你在「${homeOf(k).split('/').at(-1) || '开头'}」里写的字还没保存，现在找不到那一段了（可能删了，也可能改了名）：`, h('small', {}, t.replace(/\s+/g, ' ').slice(0, 90))), btn('复制', () => copy(t)), btn('丢掉', () => { const old = S.drafts[k]; draft(k, null); notices(); toast('已丢掉', '找回来', () => restore(k, old)); }, 'bare')));
    }
    if (d.refused.length && !sessionStorage['rf' + d.refused.at(-1).id]) out.push(h('div', {}, h('span', {}, d.refused.slice(-3).map(r => `${WHO[r.by] || r.by} 想加的「${r.title}」没能放进来：${r.why}`).join('；')), btn('复制内容', () => copy(d.refused.slice(-3).map(r => [r.title, r.text].filter(Boolean).join('\n\n')).join('\n\n'))), btn('知道了', () => { sessionStorage['rf' + d.refused.at(-1).id] = 1; notices(); }, 'bare')));
    if (d.problems.length) out.push(h('div', {}, h('span', {}, d.problems.slice(0, 3).join('；') + (d.problems.length > 3 ? `；还有 ${d.problems.length - 3} 条` : ''))));
  }
  notice.replaceChildren(...out);
}

/* ---------------------------------------------------------------- 正文 */
const nodes = new Map();                                    /* 段名 → {el, sig, …}，没变的段不重画 */
let shape = '';
const { isEx, lone, isItem, hidesAnswer } = R;              /* 哪一段是条目、例题、解答：和导出共用，写在 render.js。lone：题型下面「题目」里的一道，各自收起 */
const { KINDS, isKind, CODE } = R;
const isFold = (k, p) => S.folds[k] !== undefined ? S.folds[k] : S.doc.sheet && !!p && (hidesAnswer(p) || lone(p));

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
function fill(n, p) {
  const ed = S.drafts['p:' + p.key], ins = inserts(p), ask = S.doc.suggestions.filter(s => s.unit === p.key && s.state === 'open' && s.kind !== 'delete' && (labelIn(s) || labelRow(s)));
  const sig = JSON.stringify([p.raw, p.label, p.locked, !!ed, ins, ask.map(s => s.id), S.doc.sheet, fresh(p)]);
  if (n.sig === sig) return;
  n.sig = sig; n.el.classList.toggle('locked', !!p.locked); n.el.classList.toggle('fo', !!S.doc.sheet && (lone(p) || hidesAnswer(p)));
  const it = isItem(p) ? R.own(p) : '';
  let r;
  try { r = R.part(p.raw, { f: S.id, level: p.level, label: it, ins, refs: S.refs }); } catch (e) { r = { head: esc(p.title), body: `<p class="def">这一段排版出错，下面是原文：</p><pre>${esc(p.raw)}</pre>` }; console.error(e); }
  const tools = h('span.tools.no', {}, btn('编辑', () => edit(p.key), 'bare e'), p.level ? btn('批注', () => compose({ unit: p.key }), 'bare') : null,
    S.doc.sheet && (it && p.level === 3 || isKind(p) && p.title === '题目') ? btn('＋例题', () => addForm('example', p.key), 'bare e') : null, S.doc.sheet && (p.level === 2 && !S.doc.parts.some(isKind) || isKind(p) && p.title !== '题目') ? btn('＋条目', () => addForm('item', p.key), 'bare e') : null,
    S.doc.sheet && p.level === 3 && !p.id && CODE.test(p.title) && S.doc.parts.some(isKind) ? btn('＋', e => menu(e.currentTarget, [...KINDS.filter(k => k !== '题目').map(k => item('加' + k, () => addForm('item@' + k, p.key))), item('加题目', () => addForm('example', p.key))]), 'bare e', { title: '往这个题型里加一条', 'aria-haspopup': 'menu' }) : null,
    p.level ? btn('⋯', e => menu(e.currentTarget, [item('删除这一段', () => run('/api/delete', { unit: p.key }, j => done('已删除', j.undo_id)), '连同它下面的小标题；可以撤销')]), 'bare e', { 'aria-label': '更多' }) : null);
  if (p.level) {
    n.fold = h('button.fold.no', { type: 'button', 'aria-label': '收起或展开', onclick: () => setFold(p.key, !n.inn.hidden) });
    n.cnt = h('span.cnt.no', { onclick: () => { const c = [...cards.values()].find(c => c.unit === p.key && !c.hid); if (n.inn.hidden) setFold(p.key, false); else if (c) pick(c); } });
    const t = h('h' + p.level, { html: r.head });
    t.addEventListener('dblclick', () => 0);
    n.hd.replaceChildren(...[n.fold, t, it && h('span', { html: R.chip(it, {}, undefined, true) }).firstChild, n.cnt, fresh(p) && h('span.new.no', { title: '点一下表示看过了', onclick: e => { seen(p); e.target.remove(); } }, fresh(p)), tools].filter(Boolean));
  }
  if (ed) n.bd.replaceChildren(editor(p, ed));
  else if (p.key === 'front') n.bd.replaceChildren(h('details.front', {}, h('summary', {}, '文件信息'), h('pre', {}, p.raw.trim())));
  else {
    n.bd.innerHTML = r.body;
    if (!p.level && r.body.trim()) { tools.classList.add('top'); n.bd.append(tools); }
    draws(n.bd);
  }
  for (const s of ask) { const b = chipOf(s, n); if (b) b.classList.add('ask'); }
  n.bd.querySelectorAll('img').forEach(i => { i.addEventListener('load', later); i.addEventListener('error', () => { if (!i.dataset.p) return; i.replaceWith(h('span.ext', { 'data-s': i.dataset.s, 'data-e': i.dataset.e, 'data-a': '' }, `找不到图片：${i.dataset.p}`)); later(); }); });
}
function draws(root) {
  root.querySelectorAll('figure.tikz').forEach(async f => {
    const pre = R.tikzPre(S.doc.parts);
    try { const j = await call('/api/tikz', { code: f.dataset.code, pre }); f.replaceChildren(h('img', { src: j.src, alt: 'LaTeX 图', onload: later })); } catch (e) { f.replaceChildren(h('pre.bad.no', {}, e.msg), h('pre', {}, f.dataset.code)); }
    later();
  });
}
/* AI 新加的条目标「新」，看过就不再标 */
const seenSet = () => { try { return new Set(JSON.parse(localStorage['seen:' + S.id] || '[]')); } catch (e) { return new Set(); } };
const fresh = p => { const m = p.id && S.doc.merged.find(m => m.unit === p.id && m.by !== 'user' && m.by !== 'tool'); return m && !seenSet().has(m.id) ? `${WHO[m.by] || m.by} 新加` : ''; };
function seen(p) { const s = seenSet(); S.doc.merged.filter(m => m.unit === p.id).forEach(m => s.add(m.id)); localStorage['seen:' + S.id] = JSON.stringify([...s]); }

function draw() {
  const d = S.doc, focus = keepFocus();
  S.refs = R.refsOf(d.parts);
  const now = d.sheet + d.parts.map(p => p.level + p.key).join('\n');
  for (const p of d.parts) { if (!nodes.has(p.key)) nodes.set(p.key, build(p)); const n = nodes.get(p.key); n.el.className = n.el.className.replace(/\blv\d/, 'lv' + p.level); fill(n, p); }
  if (now !== shape) {                                     /* 段的顺序或层级变了：重新搭一遍，每段的内容沿用 */
    shape = now;
    const keys = new Set(d.parts.map(p => p.key));
    for (const k of [...nodes.keys()]) if (!keys.has(k)) { nodes.get(k).el.remove(); nodes.delete(k); }
    const top = document.createDocumentFragment(), at = R.nest(d.parts, d.sheet);      /* 谁放在谁下面：和导出共用，写在 render.js */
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
  for (const f of Object.keys(S.drafts)) if (f.startsWith('add:')) placeForm(f);
  lookMarks();
  folds(); marks(); outline(); syncCards(); head(); notices(); focus(); layout();
}
function keepFocus() {
  const a = document.activeElement;
  if (!a || !/^(TEXTAREA|INPUT)$/.test(a.tagName) || !a.dataset.d) return () => {};
  const k = a.dataset.d, s = a.selectionStart, e = a.selectionEnd;
  return () => { const b = document.querySelector(`[data-d="${CSS.escape(k)}"]`); if (b && b !== document.activeElement) { b.focus({ preventScroll: true }); try { b.setSelectionRange(s, e); } catch (x) { /* 不支持就算了 */ } } };
}

/* ---- 读到哪里：刷新、换文件、收起、按标签看，都停在原来那一段 ---- */
const visible = n => n && n.hd.isConnected && !n.el.closest('.off') && !n.el.parentElement.closest('[hidden]');
function here(lim) {                                         /* 正在读的是哪一段（窗口上方三分之一处），它现在在什么高度 */
  if (!S.doc || scrollY < 40) return null;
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
for (const t of ['wheel', 'keydown', 'mousedown', 'touchstart']) addEventListener(t, () => { S.stay = S.go = null; }, { passive: true, capture: true });
const saveAt = () => { if (S.id && S.doc) try { const a = here(); if (a) sessionStorage['at:' + S.id] = JSON.stringify(a); else delete sessionStorage['at:' + S.id]; } catch (e) { /* 记不住就算了 */ } };
function resume() {
  let a = null; try { a = JSON.parse(sessionStorage['at:' + S.id] || 'null'); } catch (e) { /* 没有 */ }
  const n = a && nodes.get(a.k);
  if (n) { unfold(n.hd); if (n.inn.hidden && a.y < 0) setFold(a.k, false); layout(); }
  if (!n && !(a && a.px !== undefined)) return false;
  back(a); return true;
}
history.scrollRestoration = 'manual';
addEventListener('pagehide', saveAt); addEventListener('scrollend', () => { S.go = null; });

/* ---- 收起 / 展开 ---- */
function folds() {
  for (const p of S.doc.parts) {
    const n = nodes.get(p.key);
    if (n.fold) {
      const c = isFold(p.key, p), empty = !n.bd.childNodes.length && !n.kids.childNodes.length;
      n.inn.hidden = c; n.fold.setAttribute('aria-expanded', String(!c)); n.fold.style.visibility = empty ? 'hidden' : '';
    }
    if (n.ex) { const c = S.folds[n.ex.key] !== false; n.ex.b.hidden = c; n.ex.t.setAttribute('aria-expanded', String(!c)); }
  }
}
function setFold(k, v) {
  S.folds[k] = v;
  if (v) for (const x of S.doc.parts) if (hidesAnswer(x) && S.doc.sheet && (k === 'ex:' + (x.key.split(/e\d+\//)[0]) || x.key.startsWith(k + '/'))) delete S.folds[x.key];     /* 收起例题时，里面的解答也一起收起 */
  if (!S.doc.sheet) try { localStorage['fold:' + S.id] = JSON.stringify(S.folds); } catch (e) { /* 存不了就算了 */ }
  folds(); layout();
}
function foldAll(v) {
  const a = S.fold && Math.abs(scrollY - S.fold.y) < 3 ? S.fold.a : here();
  for (const p of S.doc.parts) if (p.level > (S.doc.sheet ? 2 : 1)) S.folds[p.key] = v;
  nodes.forEach(n => { if (n.ex) S.folds[n.ex.key] = v; });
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
  const n = nodes.get(k);
  if (!n) return;
  if (n.el.closest('.off')) filter('');
  unfold(n.hd.isConnected ? n.hd : n.bd); if (n.inn.hidden && lone(partOf(k))) setFold(k, false); layout();
  n.el.scrollIntoView({ block: 'center' }); if (n.el.offsetHeight > innerHeight * .7) scrollTo({ top: n.el.getBoundingClientRect().top + scrollY - bar.offsetHeight - 14 });
  S.hold = { k, y: scrollY }; S.at = null; spot(); settle(k);
  n.el.classList.remove('flash'); void n.el.offsetWidth; n.el.classList.add('flash');
  if (then) then(n);
}
function goto(id) {
  const c = cards.get(id);
  if (!c) return;
  const u = c.unit && nodes.get(c.unit);
  if (u) { if (u.el.closest('.off')) filter(''); unfold(u.bd); }
  pick(c);
  const y = c.box ? c.box.top + stage.getBoundingClientRect().top : c.el.getBoundingClientRect().top;
  if (y < 90 || y > innerHeight - 160) { S.go = { id, end: Date.now() + 1800 }; scrollBy({ top: y - innerHeight * .35, behavior: 'smooth' }); }
  else aside(c);
}

/* ---------------------------------------------------------------- 左边的目录 */
let spotRaf = 0, tocSig = '';
new ResizeObserver(() => document.documentElement.style.setProperty('--bh', bar.offsetHeight + 'px')).observe(bar);      /* 窄窗口里顶栏会变成两三行 */
const rows = () => R.toc(S.doc.parts, S.doc.sheet);          /* 目录里列哪些标题：两层一直在，第三层只列现在这一节的。规则和导出共用，写在 render.js */
function outline() {
  const rs = S.doc.parts.length > 1 ? rows() : [], sig = S.id + JSON.stringify(rs.map(r => [r.p.key, r.p.title, r.d]));
  toc.dataset.n = rs.length;
  if (rs.length < 2) { toc.hidden = true; toc.textContent = ''; tocSig = ''; return; }
  if (tocSig === '') showToc(!slim.matches && localStorage.toc !== '0', true);
  if (sig !== tocSig) {
    tocSig = sig; let up = '';
    toc.replaceChildren(...rs.map(r => {
      const nm = R.tocName(r.p);
      if (r.d < 2) up = r.d ? r.p.key : '';
      const row = btn('', () => { jump(r.p.key); if (slim.matches) showToc(false, true); }, `t${r.d}` + (r.name ? ' tn' : ''), { 'data-go': r.p.key, 'data-u': r.d > 1 ? up : '', title: r.p.title });
      row.append(...[nm.code && h('b', {}, nm.code), h('span', { html: lineMd(nm.text) })].filter(Boolean));
      return row;
    }));
  }
  tocCounts();
  S.at = null; spot();
}
function showToc(on, quiet) {
  toc.hidden = !on || +toc.dataset.n < 2 || !S.doc; document.body.classList.toggle('toc', !toc.hidden);
  if (!quiet && !slim.matches) try { localStorage.toc = on ? '1' : '0'; } catch (e) { /* 记不住就算了 */ }
  const b = bar.querySelector('.tocb'); if (b) b.setAttribute('aria-expanded', String(!toc.hidden));
  if (S.doc && !quiet) { layout(); S.at = null; spot(); }
}
function spot() {                                           /* 现在看到哪一节 */
  if (toc.hidden || !S.doc) return;
  let k = S.hold && Math.abs(scrollY - S.hold.y) < 3 ? S.hold.k : null;
  if (!k) { S.hold = null; for (const p of S.doc.parts) { const n = p.level && nodes.get(p.key); if (!n || n.el.closest('.off') || n.el.parentElement.closest('[hidden]')) continue; if (n.hd.getBoundingClientRect().top > bar.offsetHeight + 82) break; k = p.key; } }
  const all = [...toc.children]; let b = all.find(b => b.dataset.go === k);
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
  const n = nodes.get(k);
  if (!n) return;
  if (n.el.closest('.off')) filter('');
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
  marks(); updateHead(); layout(); if (a) back(a); else if (still) scrollTo(0, 0);
  S.home = l ? { a, y: scrollY } : null; S.at = null; spot();
  const hid = S.doc.comments.filter(c => c.status !== 'resolved' && !c.mark && c.pos.unit && nodes.get(c.pos.unit).el.closest('.off')).length;
  if (l && hid) toast(`另外有 ${hid} 条批注在没显示的条目里`);
}
function marks() {
  if (S.shown && S.added && S.added.size) setShown(S.filter, S.added);      /* 按标签看的时候新来的条目：对得上就一起显示，不然按钮上的数多了，页面上却看不到 */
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
  toc.querySelectorAll('[data-go]').forEach(b => { const n = nodes.get(b.dataset.go); b.hidden = !!n && !!n.el.closest('.off'); });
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
  for (const b of toc.children) {
    const p = partOf(b.dataset.go), n = by.get(b.dataset.go);
    if (!p) continue;
    if (n && n[LABELS[1]]) b.dataset.n = n[LABELS[1]]; else delete b.dataset.n;
    b.title = p.title + (n ? '\n' + sayCounts(n) : '');
  }
}
/* cur：现在看的是哪一条 {k: 条目, row: 表格里第几行（整条就是 null）, i: 它是文件里的第几段}；done：这一轮在这里定过的 {k, row, l: 定成了什么}，先定的在前；
   at：已经带到眼前的是哪一条，spot：那时页面滚在哪里；undo：正在撤销（undo() 里设的） */
S.rv = { on: false, rows: false, cur: null, done: [], at: null, spot: null, busy: false, undo: false, twice: null, id: null, sig: '', go: false };
const rvEl = h('div', { id: 'rv', hidden: true, role: 'region', 'aria-label': '过标签', onmousedown: e => e.preventDefault() });      /* 点这里的按钮不把键盘焦点带走：点完可以接着按键 */
document.body.append(rvEl);
new ResizeObserver(() => { if (S.rv.on) document.documentElement.style.setProperty('--rvh', rvEl.offsetHeight + 'px'); }).observe(rvEl);      /* 窗口变窄，这一条会折成几行：卡片和提示跟着让上去 */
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
  if (!v.on) { v.sig = ''; v.at = null; return; }
  const moved = [];                                          /* 这一轮定过的条目，标签又变了：又是待定的，不再算定过的。是撤销弄回去的，就回到那一条；是你在标题旁自己改的，这里不跟着跳 */
  v.done = v.done.filter(x => { const l = rvNow(x); if (l && l !== x.l) moved.push(x); x.l = l; return !!l && l !== LABELS[1]; });
  const q = rvQueue(), todo = q.filter(x => !x.done), back = v.undo ? moved.filter(x => q.some(y => rvSame(x, y))).at(-1) : null;
  v.cur = q.find(x => rvSame(x, back || v.cur)) || rvNear(q, v.cur);      /* 还在队里：换成新的一份（它在文件里的位置可能变了）；不在了：接着看后面的 */
  const c = v.cur, i = q.indexOf(c), pos = todo.indexOf(c), p = c && partOf(c.k), nI = todo.filter(x => x.row === null).length, nR = todo.length - nI, asks = c ? rvAsks(c) : [], now = c && c.done ? rvNow(c) : '';
  const bad = s => s.pos.st === 'gone' || s.pos.st === 'lost' || s.pos.st === 'twice' || !!s.pos.locked;
  const sig = JSON.stringify([nI, nR, q.length, q.miss, i, pos, c && [c.k, c.row, now], p && [p.title, p.hash], v.rows, v.busy, v.twice, d.counts.rows[LABELS[1]], asks.map(s => [s.id, s.why, bad(s)])]);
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
        btn(v.twice === s.id ? '看过了，接受' : '接受', () => rvDecide(s, true), 'main', { disabled: v.busy || bad(s), title: bad(s) ? '这条建议现在对不上原文了，到右边那张卡片上看' : '' }),
        btn('退回', () => rvDecide(s, false), '', { disabled: v.busy, title: '直接退回。在右边那张卡片上写过原因的话，会一起带上' }))),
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
  v.cur = q[j]; v.twice = null; rvSync();
}
const rvIme = () => S.ime && !!toast('先把正在打的字打完，再点一次');      /* 正在组字时页面先不动，定了也看不出来：这一下不算 */
function rvBack() { S.rv.at = null; rvShow(); toast('这一条刚才不在眼前，先带你回到它。看清楚了，再定一次'); }      /* 不替你给没看着的条目定标签 */
function rvSet(value) {                                      /* 你定了：这一条（或这一行）改成 value。走的就是点标签按钮的那条路，一次一条，能撤销 */
  const v = S.rv, c = v.cur, p = c && partOf(c.k);
  if (!v.on || v.busy || !p || rvIme()) return;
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
        const now = v.on && S.doc ? rvNow(c) : null;
        if (!now || now === LABELS[1]) return void toast(e.msg);
        rvDone(c, now); v.cur = { k: c.k, row: c.row }; rvSync();
        toast(`${name} 刚刚在别处改过，现在是「${now}」。这一次没有动它；还要改，就在这一${unit}上再定一次`);
      });
    });
}
function rvDecide(s, ok) {                                   /* 这一条上的一条 AI 建议：接受或者退回，一次一条 */
  const v = S.rv, c = v.cur, k = 'b:' + s.id, why = !ok && (S.drafts[k] || {}).text || '';      /* 右边卡片上写过原因（刷新过页面也算）：一起带上。不要的，在卡片上点「取消」就没有了 */
  if (!v.on || v.busy || !c || rvIme()) return;
  if (ok && !rvHere()) return void rvBack();
  v.busy = true; rvSync();
  act('/api/decide', ok ? { to: s.id, ok: true, confirm: v.twice === s.id } : { to: s.id, ok: false, why }).then(
    j => {
      v.busy = false; v.twice = null; if (S.back === s.id) S.back = null; if (S.drafts[k]) draft(k, null);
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
document.addEventListener('keydown', rvKey, true);

/* ---- 查找：连收起的内容、公式和批注一起找 ---- */
const SYM = { forall: '∀', exists: '∃', neg: '¬', lnot: '¬', land: '∧', wedge: '∧', lor: '∨', vee: '∨', Rightarrow: '⇒', implies: '⇒', to: '→', rightarrow: '→', leftrightarrow: '↔', Leftrightarrow: '⇔', iff: '⇔', equiv: '≡', models: '⊨', vdash: '⊢', le: '≤', leq: '≤', ge: '≥', geq: '≥', ne: '≠', neq: '≠', in: '∈', notin: '∉', cup: '∪', cap: '∩', subseteq: '⊆', emptyset: '∅', cdot: '·', times: '×', sum: '∑', prod: '∏', alpha: 'α', beta: 'β', gamma: 'γ', delta: 'δ', epsilon: 'ε', theta: 'θ', lambda: 'λ', mu: 'μ', pi: 'π', sigma: 'σ', infty: '∞', mid: '|', bot: '⊥', top: '⊤' };
const norm = s => s.replace(/\\([a-zA-Z]+)/g, (m, c) => SYM[c] || (/^(text|mathrm|mathbf|mathit|mathcal|left|right|quad|qquad|operatorname)$/.test(c) ? '' : c)).replace(/\\[,;:! ]/g, '').replace(/!?\[([^\]\n]*)\]\([^)\n]*\)/g, '$1').replace(/^[ \t]*\|?[ \t:|-]*-[ \t:|-]*$/gm, '').replace(/\*\*/g, '').replace(/(?<![\w*^])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])/g, '$1').replace(/[$`{}\\]/g, '');      /* A*、b^* 的星号要留着 */
const key = s => norm(s).replace(/\s+/g, '').toLowerCase();
let hits = [], hit = 0;
function search(inp) {
  const q = key(inp.value), out = [];
  if (!q) for (const p of S.doc.parts) { if (p.level && (S.doc.parts.some(isKind) ? p.level <= 3 : p.level <= 3 || isItem(p) || lone(p))) out.push({ k: p.key, t: norm(p.title), d: p.level, g: LABELS.includes(p.label) ? p.label : '' }); }
  else {
    for (const p of S.doc.parts) {
      const t = norm(p.raw), i = t.replace(/\s+/g, '').toLowerCase().indexOf(q);
      if (i < 0) continue;
      const own = key(p.title).includes(q), up = S.doc.parts.slice(0, S.doc.parts.indexOf(p)).reverse().find(x => x.id && x.level < p.level);
      let a = 0; for (let n = 0; n < i; a++) if (!/\s/.test(t[a])) n++;
      const closed = hidesAnswer(p) && nodes.get(p.key).inn.hidden;
      out.push({ k: p.key, t: (up && !p.id ? up.id + ' · ' : '') + (norm(p.title) || '开头'), s: closed ? '在解答里（没有显示出来）' : own ? '' : '…' + t.slice(Math.max(0, a - 12), a + 46).replace(/\s+/g, ' '), w: own ? 0 : 1 });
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
  if (x.c) { if (x.done) { S.done = true; draw(); } goto(x.c); } else { reveal(x.k); if (q) toast(`在「${x.t}」里`); }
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
  const add = (pt, a, b) => { if (!pt) return; const k = pt.dataset.k; if (unit === null) unit = k; if (k !== unit) { more = true; return; } s = Math.min(s, a); e = Math.max(e, b); };
  const w = document.createTreeWalker(box, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT, n => n.nodeType === 1 ? (n.hidden || n.classList.contains('no') || n.classList.contains('ed') ? NodeFilter.FILTER_REJECT : n.matches(ATOM) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_SKIP) : NodeFilter.FILTER_ACCEPT);
  const self = root.nodeType === 3 || (root.nodeType === 1 && root.matches(ATOM));      /* 选区就在一张图里 */
  for (let t = self ? root : w.nextNode(); t; t = self ? null : w.nextNode()) {
    if (!r.intersectsNode(t) || (t.nodeType === 3 && t.parentElement.closest('.no,.ed'))) continue;
    const el = t.nodeType === 1 ? t : t.parentElement, leaf = el.closest('[data-s]'), pt = el.closest('.pt');
    if (t.nodeType === 1) { add(pt, +t.dataset.s, +t.dataset.e); continue; }
    const a = t === r.startContainer ? r.startOffset : 0, b = t === r.endContainer ? r.endOffset : t.length;
    if (b <= a || !t.data.slice(a, b).trim()) continue;
    if (!leaf) { const l = el.closest('[data-l]'), p = pt && partOf(pt.dataset.k); if (l && p) { const [x, y] = l.dataset.l.split(','), ls = p.raw.split('\n'); add(pt, ls.slice(0, +x).join('\n').length + (+x ? 1 : 0), ls.slice(0, +y).join('\n').length); } continue; }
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
  nodes.get(unit).el.querySelectorAll('.tex').forEach(l => { const g = l._g; if (g && g.syms && l.closest('.pt').dataset.k === unit) { const a = g.lo, b = g.hi; if (s === a) s = +l.dataset.s; if (e === b) e = +l.dataset.e; } });
  const half = l => l._g && l._g.syms;                       /* 只选了公式的头或尾：把落单的 $ 还回去 */
  nodes.get(unit).el.querySelectorAll('.tex').forEach(l => { if (!half(l) || l.closest('.pt').dataset.k !== unit) return; const a = +l.dataset.s, b = +l.dataset.e, g = l._g; if (s === a && e < g.hi && e > a) s = g.lo; if (e === b && s > g.lo && s < b) e = g.hi; });
  while (s < e && /\s/.test(p.raw[s])) s++;
  while (e > s && /\s/.test(p.raw[e - 1])) e--;
  return e > s ? { unit, s, e, more, view: r.toString().replace(/\u200b/g, '').replace(/\s+/g, ' ').trim().slice(0, 400) } : null;
}
function ranges(unit, s, e) {                               /* 原文的位置 → 网页上的字（或图） */
  const n = nodes.get(unit), out = [];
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
function wanted() {
  const d = S.doc, out = [];
  for (const [k, x] of Object.entries(S.drafts)) if (k.startsWith('new:')) out.push({ id: k, kind: 'new', unit: x.lost && !partOf(x.unit) ? null : x.unit, s: x.lost ? undefined : x.s, e: x.e, sig: String(!!x.lost), data: x });
  for (const p of d.pending) out.push({ id: 'p:' + p.key, kind: 'pend', unit: p.key, sig: JSON.stringify(p), data: p });
  for (const s of d.suggestions) {
    const raw = s.pos.unit ? partOf(s.pos.unit).raw : '', at = s.pos.s === undefined ? undefined : fromCP(raw, s.pos.s), t = sugParts(s);
    out.push({ id: s.id, kind: 'sug', unit: s.pos.unit, s: at === undefined ? undefined : at + t.p, e: at === undefined ? undefined : Math.max(at + t.p, at + s.old.length - t.q), cut: s.state === 'open', sig: JSON.stringify([s, S.back === s.id, row(s)]), data: s });
  }
  for (const c of d.comments) {
    if (c.mark || (c.status === 'resolved' && !S.done)) continue;
    const raw = c.pos.unit ? partOf(c.pos.unit).raw : '';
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
    if (!c) { c = { el: h('div.card') }; c.el.addEventListener('mouseup', e => { if (!e.target.closest('button,textarea,a') && getSelection().isCollapsed) pick(c); }); cards.set(w.id, c); side.append(c.el); }
    Object.assign(c, w);
    if (c.drawn !== sig) paint(c, sig);
  }
}
function paint(c, sig) {
  const focus = keepFocus();
  c.drawn = sig || c.sig + (c === S.active);
  c.el.className = 'card ' + c.kind + (c === S.active ? ' on' : '') + (c.data.status === 'resolved' ? ' done' : '');
  c.el.replaceChildren(...VIEW[c.kind](c, c.data, c === S.active));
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
      if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); save(); }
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
const saveEdit = m => once('e:' + m.id, async () => { const id = S.id, t = S.drafts['e:' + m.id].text; if (!t.trim()) throw { msg: '内容是空的' }; await call('/api/edit', { f: id, to: m.id, text: t }); sent(id, 'e:' + m.id); await refresh(); });
function own(m, c) {
  return m.by === 'user' ? btn('⋯', e => { e.stopPropagation(); menu(e.currentTarget, [item('修改', () => { draft('e:' + m.id, { text: m.text }); S.active = c; draw(); c.el.querySelector(`[data-d="${CSS.escape('e:' + m.id)}"]`)?.focus(); }), m.status === 'open' && item('只给自己看', () => run('/api/ask', { to: m.id, ask: false }), '不用 AI 回答'), item('删除', () => run('/api/remove', { to: m.id }, () => toast('批注删掉了', '找回来', () => run('/api/unremove', { to: m.id }))))]); }, 'bare', { 'aria-label': '修改或删除' }) : null;
}
const lostNote = (c, d) => c.kind === 'com' && d.anchor && c.s === undefined ? h('div.act', {}, h('span.q', {}, `原来选的是「${(d.anchor.view || d.anchor.quote).slice(0, 80)}」，现在${{ deleted: '被删掉了', unsure: '有好几处像，拿不准是哪处', gone: '所在的段落不在了' }[d.pos.st] || '找不到了'}。`), btn('重新选位置', () => moving(d.id))) : c.kind === 'com' && d.pos.st === 'gone' ? h('div.q', {}, `说的是整段「${d.unit.replace(/ {2}（已删除）$/, '')}」，这一段已经不在了。`, btn('重新选位置', () => moving(d.id))) : null;

const VIEW = {
  new: (c, d) => [h('div.who', {}, h('span', {}, d.lost ? '原文变了，请重新选位置' : d.s === undefined ? '批注整段' : '新批注'), d.lost ? btn('重新选', () => moving(c.id), 'bare') : null),
    ...field(c.id, '打字、听写，或 ⌘V 贴图', () => saveNew(c.id), () => { if (!(S.drafts[c.id].text || '').trim() && !draftTags(c.id).length) { draft(c.id, null); draw(); } else c.el.querySelector('textarea').blur(); }),
    newTags(c),
    h('div.act', {}, btn('保存', () => saveNew(c.id), 'main', { title: '写给自己看的，AI 不会来回答' }), btn('问 AI', () => saveNew(c.id, true), '', { title: '保存，并且要 Claude 或 Codex 回答' }), btn('放弃', () => { const x = S.drafts[c.id]; draft(c.id, null); draw(); if ((x.text || '').trim() || (x.tags || []).length) toast('已放弃', '找回来', () => { draft(c.id, x); draw(); }); }), h('kbd', {}, '⌘↩ 保存'))],
  com: (c, d, on) => {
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
    return [who(s), h('div.q', {}, lab || isRow ? '建议改标签' : '建议修改', s.why ? `：${s.why}` : ''), s.before === null || s.before === undefined ? null : h('div.q', {}, `重新提的。上次你退回时说：${s.before || '（没写原因）'}`), body, err ? h('div.err', {}, err) : null,
      ...s.replies.map(r => h('div.re', {}, who(r, own(r, c)), words(r))),
      S.back === s.id ? h('div.re.in', {}, ...field('b:' + s.id, '哪里不对？可以不写', () => giveBack(s.id), noBack), h('div.act', {}, btn('退回', () => giveBack(s.id), 'main'), btn('取消', noBack)))
        : h('div.act', {}, btn(c.twice ? '看过了，接受' : '接受', () => accept(c), 'main', { disabled: !!err }), btn('退回', () => { S.back = s.id; S.active = c; draw(); c.el.querySelector('textarea')?.focus({ preventScroll: true }); }), c.twice ? h('span.q', {}, '提出以后这一段又改过') : null)].filter(Boolean);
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
  let n, j;
  const send = async () => {
    const x = S.drafts[k], p = partOf(x.unit);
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
  sent(id, k); const was = S.active && S.active.id === k;
  if (await use(id, n, j.doc) && was && cards.get(j.id)) pick(cards.get(j.id));
});
const saveReply = id => once('r:' + id, async () => {
  const x = S.drafts['r:' + id], f = S.id, n = drawn;
  if (!x || !(x.text || '').trim()) return;
  const j = await call('/api/reply', { f, to: id, text: x.text });
  sent(f, 'r:' + id);
  if (document.activeElement && document.activeElement.dataset.d === 'r:' + id) document.activeElement.blur();
  await use(f, n, j.doc);
});
async function accept(c) {
  try { await act('/api/decide', { to: c.id, ok: true, confirm: !!c.twice }); if (S.drafts['b:' + c.id]) draft('b:' + c.id, null); } catch (e) { if (e.code === 'touched') { c.twice = true; paint(c); layout(); } else { sayErr(e); refresh(); } }
}
const giveBack = id => once('b:' + id, async () => { const w = (S.drafts['b:' + id] || {}).text || ''; const f = S.id, n = drawn, j = await call('/api/decide', { f, to: id, ok: false, why: w }); sent(f, 'b:' + id); if (S.back === id) S.back = null; await use(f, n, j.doc); });

/* ---- 摆放：当前这张对准自己的字，别的让开 ---- */
let raf = 0;
const later = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; layout(); }); };
function layout() {
  if (!S.doc) return;
  lineCache.clear();
  const o = stage.getBoundingClientRect(), base = side.offsetTop, all = [...cards.values()], frag = [], paths = [];
  const count = new Map();
  for (const c of all) {
    const n = c.unit === null || c.unit === undefined ? null : nodes.get(c.unit);
    c.bands = []; c.box = null; c.hid = false;
    if (!n) { c.box = { top: 0, l: 0, x: 0, y: 0, loose: true }; continue; }
    const tag = c.kind === 'sug' && chipOf(c.data, n), off = n.el.closest('.off'), rs = tag || c.s === undefined || c.kind === 'pend' ? [] : ranges(c.unit, c.s, c.e > c.s ? c.e : c.s + 1), first = rs[0] && (rs[0].nodeType === 1 ? rs[0] : rs[0].leaf), at = tag || first || (n.hd.isConnected ? n.hd : n.bd);
    const shut = at.closest('[hidden]') || (at.closest('tr.off') ? at : null);
    if (off || shut) { c.hid = true; if (shut && !off && c.data.status !== 'resolved') for (let x = shut; x; x = x.parentElement && x.parentElement.closest('[hidden]')) { const s = x.closest('.pt'), k = x.classList.contains('exb') ? 'ex:' + s.dataset.k : s && s.dataset.k, v = count.get(k) || { com: 0, sug: 0, pend: 0, new: 0 }; v[c.kind]++; count.set(k, v); } continue; }
    if (narrow.matches && c.s === undefined && c.data.status !== 'resolved') { const v = count.get('=' + c.unit) || { com: 0, sug: 0, pend: 0, new: 0 }; v[c.kind]++; count.set('=' + c.unit, v); }      /* 窄窗口没有连线：说整段的，在标题旁写个数 */
    if (rs.length) c.bands = band(rs);
    if (c.cut && c.e <= c.s) c.bands = [];
    if (c.bands.length) { const z = c.bands.at(-1); c.box = { top: c.bands[0].t, f: c.bands[0].l, l: z.l, x: z.r, y: z.b }; }
    else if (first && first.closest(WIDE)) {               /* 选的那几个字滚到框外面去了：线停在框边上 */
      const q = first.closest(WIDE).getBoundingClientRect(); c.box = { top: q.top - o.top, l: q.left - o.left, x: q.right - o.left, y: q.bottom - o.top };
    } else {
      let el = at;
      if (c.kind === 'sug' && c.s !== undefined && !first && !tag) { const i = n.bd.querySelector(`ins[data-g="${CSS.escape(c.id)}"]`), ln = partOf(c.unit).raw.slice(0, c.s).split('\n').length - 1; el = i || [...n.bd.querySelectorAll('[data-l]')].reverse().find(x => { const [a, b] = x.dataset.l.split(','); return +a <= ln && ln < +b; }) || at; }
      else if (el === n.hd) el = n.hd.querySelector('h1,h2,h3,h4,h5,h6') || el;
      const g = document.createRange(); g.selectNodeContents(el);
      const q = el.tagName === 'TR' || el === tag ? el.getBoundingClientRect() : (g.getClientRects()[0] || el.getBoundingClientRect());
      c.box = { top: q.top - o.top, l: q.left - o.left, x: Math.min(q.right, o.right) - o.left, y: q.bottom - o.top };
    }
  }
  S.hl = S.doc.comments.filter(c => c.mark && c.pos.unit && c.pos.s !== undefined).map(c => { const n = nodes.get(c.pos.unit), raw = partOf(c.pos.unit).raw, m = { id: c.id, unit: c.pos.unit, s: fromCP(raw, c.pos.s), e: fromCP(raw, c.pos.e) }; m.bands = !n || n.el.closest('.off') ? [] : band(ranges(m.unit, m.s, m.e).filter(r => !(r.leaf || r).closest('[hidden],tr.off'))); return m; });
  counts(count);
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
    const y = c.bands.length ? c.box.y : c.box.y - 2, x = on && c.bands.length ? c.box.l : c.box.x;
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

/* ---------------------------------------------------------------- 选中 → 批注 */
function hidePop() { pop.hidden = true; S.sel = null; }
function showPop(sel, q) {
  S.sel = sel;
  const p = partOf(sel.unit);
  pop.replaceChildren(...[S.move && btn('连到这里', () => moveTo(sel), 'main'), btn('批注', () => { S.move = null; compose(sel); }), !S.move && sel.s !== undefined && (marked(sel) ? btn('去掉标记', () => unmark(sel)) : btn('标记', () => mark(sel))), S.edit && !p.locked && !S.move && btn('编辑', () => edit(sel.unit, sel.s))].filter(Boolean));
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
  const s = getSelection(), o = docEl.getBoundingClientRect(), x = Math.max(o.left + 34, Math.min(e.clientX, o.right - 36));
  if (!S.doc || s.isCollapsed || !docEl.contains(s.anchorNode) || (e.clientX >= o.left && e.clientX <= o.right) || !document.caretRangeFromPoint) return;
  const r = document.caretRangeFromPoint(x, e.clientY);
  if (r && docEl.contains(r.startContainer)) s.extend(r.startContainer, r.startOffset);
}
function probe() {
  const s = getSelection();
  if (!S.doc || !s.rangeCount || s.isCollapsed) return hidePop();
  const r = s.getRangeAt(0);
  if (!docEl.contains(r.commonAncestorContainer) || (document.activeElement && document.activeElement.tagName === 'TEXTAREA')) return hidePop();
  const sel = source(r);
  if (!sel) return hidePop();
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
document.addEventListener('mousedown', e => {
  S.down = true;
  if (menuEl && !menuEl.contains(e.target) && !(e.target.closest && e.target.closest('#bar input'))) closeMenu();
  if (slim.matches && !toc.hidden && !toc.contains(e.target) && !(e.target.closest && e.target.closest('.tocb'))) showToc(false, true);      /* 盖在正文上的目录：点别处就收起 */
  if (pop.contains(e.target)) { e.preventDefault(); return; }
  hidePop();
  /* 点别处：写了字的批注自动保存，空的收走 */
  const a = document.activeElement;
  if (a && a.tagName === 'TEXTAREA' && a.dataset.d && !a.closest('.card')?.contains(e.target) && a.closest('.card')) { const k = a.dataset.d; document.addEventListener('mouseup', () => setTimeout(() => leave(k), S.ime ? 60 : 0), { once: true }); }      /* 松开鼠标再收，不然下面的按钮会从鼠标底下跑掉 */
}, true);
function leave(k) {
  const x = S.drafts[k];
  if (!x) return;
  if (S.ime) return void setTimeout(() => leave(k), 60);
  if (k.startsWith('new:')) saveNew(k); else if (k.startsWith('r:')) saveReply(k.slice(2));
}
document.addEventListener('mouseup', e => { S.down = false; tidy(e); if (!pop.contains(e.target) && !(getSelection().isCollapsed && e.target.closest && e.target.closest('#doc') && e.target.closest(ATOM))) setTimeout(probe, 0); });
document.addEventListener('keyup', e => { if (e.shiftKey || e.key === 'Shift') probe(); });
document.addEventListener('compositionstart', () => { S.ime = true; });
document.addEventListener('compositionend', () => { S.ime = false; if (S.wait) { const d = S.wait, n = drawn; S.wait = null; setTimeout(() => { if (n === drawn) take(d); }, 0); } });
docEl.addEventListener('scroll', later, true);              /* 宽公式左右滚动时，底色和线跟着走 */
docEl.addEventListener('mousemove', e => { if (!e.buttons) S.down = false; if (!S.down && S.doc) { const c = under(e); hot(c ? c.id : null); } });
docEl.addEventListener('mouseleave', () => hot(null));
side.addEventListener('mouseover', e => { const el = e.target.closest('.card'), c = el && [...cards.values()].find(c => c.el === el); hot(c ? c.id : null); });
side.addEventListener('mouseleave', () => hot(null));
side.addEventListener('mousemove', () => { S.over = Date.now(); }); side.addEventListener('mouseleave', () => { S.over = 0; });      /* 鼠标正在批注上动：先不刷新，卡片不会从鼠标底下跑掉 */
docEl.addEventListener('click', e => {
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
  if (at && pt) return showPop({ unit: pt.dataset.k, s: +at.dataset.s, e: +at.dataset.e, view: '图' }, at.getBoundingClientRect());
  if (S.active) pick(null);
  const hd = pt && pt.classList.contains('fo') && e.target.closest('.hd');      /* 题目、解答：点标题那一行就能展开 */
  if (hd && hd.parentElement === pt) setFold(pt.dataset.k, !nodes.get(pt.dataset.k).inn.hidden);
});
side.addEventListener('click', e => { const a = e.target.closest('a[data-href]'); if (a && getSelection().isCollapsed) link(a); });
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches && e.target.matches('a[data-href]')) link(e.target); });
function link(a) {
  const u = a.dataset.href || '';
  if (/^(https?|mailto):/i.test(u)) return void window.open(u, '_blank', 'noopener,noreferrer');
  let t = u; try { t = decodeURIComponent(u); } catch (x) { /* 原样 */ }
  if (t.startsWith('#')) { const p = R.target(S.doc.parts, t.slice(1)); if (!p) return toast('找不到这个标题'); history.replaceState({ y: scrollY, at: here() }, ''); history.pushState({ k: p.key }, ''); return jump(p.key); }      /* 浏览器的后退能回到点链接的地方 */
  t = t.replace(/^file:\/\//, '').replace(/#.*$/, '');
  if (/\.(md|markdown)$/i.test(t)) return call('/api/open', { path: t.startsWith('/') ? t : S.doc.dir + '/' + t }).then(j => open(j.id), x => toast(x.msg));
  toast('这是本机文件：' + t);
}

/* ---------------------------------------------------------------- 编辑、加条目 */
/* 编辑开关：关着只能批注、标记、改标签；开着才能改正文 */
/* 没写完的字，对应的那一段已经不在了（改名、删掉）：不丢，放到最上面的提醒里 */
const homeOf = k => k.startsWith('p:') ? k.slice(2) : k.split(':').slice(2).join(':');
const orphan = k => /^(p|add):/.test(k) && !partOf(homeOf(k));
/* 找回来：那个框可能又打开了，要重新画；框里新写的也留一条路 */
function restore(k, old) {
  const now = S.drafts[k];
  document.querySelector(`[data-form="${CSS.escape(k)}"]`)?.remove(); nodes.forEach(n => { if (k === 'p:' + n.el.dataset.k) n.sig = null; }); cards.forEach(c => { c.drawn = null; });
  draft(k, old); draw();
  if (now && [now.title, now.text].some((x, i) => (x || '').trim() && x !== [old.title, old.text][i] && x !== now.raw)) toast('换成了刚才放弃的那份', '换回来', () => restore(k, now));
}
function copy(t) { navigator.clipboard.writeText(t).then(() => toast('已复制'), () => toast('没能复制，请再点一次')); }
function setEdit(on, quiet) {
  if (!on && !quiet) {
    const left = S.doc.parts.find(p => { const x = S.drafts['p:' + p.key]; return x && x.text !== p.raw.trimEnd() && x.text !== x.raw; }), form = Object.keys(S.drafts).find(k => k.startsWith('add:') && !orphan(k) && (S.drafts[k].title || S.drafts[k].text || '').trim());
    if (left || form) { const k = left ? left.key : homeOf(form); S.folds[k] = false; folds(); reveal(k); return toast('这里还有没保存的字。先保存或取消，再关掉编辑'); }
    for (const k of Object.keys(S.drafts)) if (/^(p|add):/.test(k) && !orphan(k)) draft(k, null);
    document.querySelectorAll('[data-form]').forEach(f => f.remove());
  }
  S.edit = on; document.body.classList.toggle('editing', on); hidePop();
  if (!quiet && S.doc) { if (document.activeElement) document.activeElement.blur(); draw(); }
}
docEl.addEventListener('dblclick', e => {                   /* 编辑开着：双击哪里就改哪里 */
  if (!S.edit || !S.doc || e.target.closest('button,.ed,a,textarea,input')) return;
  const s = getSelection(), sel = s.rangeCount && !s.isCollapsed ? source(s.getRangeAt(0)) : null;
  if (sel) edit(sel.unit, sel.s);
});
function edit(k, at) {
  const p = partOf(k);
  if (p.locked) return toast('这一段在工具外被改过，先决定那处改动');
  getSelection().removeAllRanges(); hidePop();
  if (!S.drafts['p:' + k]) draft('p:' + k, { text: p.raw.trimEnd(), raw: p.raw.trimEnd(), base: p.hash });
  S.folds[k] = false;                                      /* 收着的题目、解答：先展开，不然看不到编辑框 */
  draw();
  const t = nodes.get(k).bd.querySelector('textarea');
  t.focus({ preventScroll: true });
  if (at === undefined) return;
  t.setSelectionRange(at, at);
  setTimeout(() => { const n = t.value.split('\n').length, y = t.getBoundingClientRect().top + t.offsetHeight * t.value.slice(0, at).split('\n').length / n; if (y < 90 || y > innerHeight - 60) scrollBy(0, y - innerHeight * .4); }, 30);
}
function editor(p, x) {
  const k = 'p:' + p.key, id = S.id, msg = h('span.msg'), pv = h('div.pv');
  let tm = 0;
  const show = () => { const r = R.part(t.value, { f: S.id, level: p.level, label: isItem(p) ? (LABELS.find(l => new RegExp('^标签[：:][ \\t]*' + l + '[ \\t]*$', 'm').test(t.value.split('\n').slice(1, 4).join('\n'))) || '待定') : '', refs: S.refs }); pv.innerHTML = r.body; pv.querySelectorAll('[data-s]').forEach(e => { delete e.dataset.s; }); draws(pv); };
  const end = () => { draft(k, null); draw(); };
  const save = () => once(k, async () => {
    if (S.id !== id) return; const n = drawn;
    try { const j = await call('/api/save', { f: id, unit: p.key, base: S.drafts[k].base, text: t.value }); sent(id, k); await use(id, n, j.doc); } catch (e) {
      if (e.code !== 'conflict') { msg.textContent = e.msg; return; }
      msg.textContent = '这一段刚刚被别处改过。上面是你写的，下面是文件里现在的：';
      row.after(h('pre.cur', {}, e.current), h('div.row', {}, btn('用我写的', async () => { await refresh(); if (S.id !== id) return; draft(k, { base: partOf(p.key).hash }); save(); }), btn('放弃我写的', () => { const old = S.drafts[k]; end(); toast('已放弃修改', '找回来', () => restore(k, old)); })));
    }
    layout();
  });
  const t = h('textarea', { 'data-d': k, value: x.text, spellcheck: 'false', 'aria-label': '编辑 ' + (p.title || '开头'),
    oninput: () => { draft(k, { text: t.value }); grow(t); layout(); clearTimeout(tm); tm = setTimeout(() => { show(); layout(); }, 260); },
    onkeydown: e => { if (composing(e)) return; if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); save(); } if (e.key === 'Escape') { e.preventDefault(); if (t.value === p.raw.trimEnd()) end(); else msg.textContent = '还没保存。要放弃请点「取消」'; } } });
  const row = h('div.row', {}, btn('保存', save, 'main'), btn('取消', () => { const old = S.drafts[k]; end(); if (old.text !== p.raw.trimEnd()) toast('已放弃修改', '找回来', () => restore(k, old)); }), h('kbd', {}, '⌘↩ 保存'), msg);
  setTimeout(() => { grow(t); show(); layout(); }, 0);
  return h('div.ed', {}, t, row, pv);
}
function addForm(kind, unit) {
  const k = `add:${kind}:${unit}`;
  if (!S.drafts[k]) draft(k, { title: '', text: '' });
  if (kind === 'example') S.folds['ex:' + unit] = false;      /* 旧格式：条目下面的例题 */
  S.folds[unit] = false;
  draw();
  document.querySelector(`[data-d="${CSS.escape(k + ':t')}"]`).focus();
}
function placeForm(k) {
  const [, what, ...u] = k.split(':'), [kind, to] = what.split('@'), unit = u.join(':'), n = nodes.get(unit), x = S.drafts[k], type = partOf(unit) && !isKind(partOf(unit)) && S.doc.parts.some(isKind);
  if (!n || document.querySelector(`[data-form="${CSS.escape(k)}"]`)) return;
  const msg = h('span.msg'), ex = kind === 'example', gone = () => { draft(k, null); f.remove(); layout(); };
  const save = () => once(k, async () => { const id = S.id, n = drawn; try { const j = await call('/api/add', { f: id, kind, unit, to, title: ti.value, text: tx.value }); sent(id, k); f.remove(); const m = j.doc.merged.at(-1), u = j.doc.undo_id; if (!await use(id, n, j.doc)) return; if (m && m.by === 'user') { done(`放进去了，编号 ${m.unit}`, u); if (type) reveal(m.unit); } } catch (e) { msg.textContent = e.msg; } });
  const ti = h('input', { 'data-d': k + ':t', placeholder: ex ? '例题的名字' : '条目的名字', value: x.title, oninput: () => draft(k, { title: ti.value }) });
  const tx = h('textarea', { 'data-d': k, spellcheck: 'false', placeholder: ex ? '题目。写一行 --- 解答 ---，下面写解答' : '内容（Markdown，公式写 $…$）', value: x.text, oninput: () => { draft(k, { text: tx.value }); grow(tx); layout(); }, onkeydown: e => { if (!composing(e) && e.key === 'Enter' && e.metaKey) { e.preventDefault(); save(); } } });
  const f = h('div.ed.no', { 'data-form': k }, h('b', {}, ex ? '加例题' : '加' + (to || '条目')), ti, tx, h('div.row', {}, btn('加进去', save, 'main'), btn('取消', () => { const x = S.drafts[k]; gone(); if ((x.title || '').trim() || (x.text || '').trim()) toast('已放弃', '找回来', () => restore(k, x)); }), msg));
  if (type) n.kids.prepend(f); else (ex ? n.inn : n.kids).append(f);
}

/* ---------------------------------------------------------------- 图片 */
async function upload(file) { return (await call('/api/image?f=' + S.id, file, true)).path; }
const picks = dt => [...(dt && dt.files || [])].filter(f => /^image\//.test(f.type) || /\.(heic|heif|png|jpe?g|gif|webp)$/i.test(f.name));
async function images(files, target, sel) {
  const t = target && target.closest && target.closest('textarea[data-d]'), id = S.id;
  for (const f of files) {
    let p;
    try { p = await upload(f); } catch (e) { toast(e.msg); return; }
    if (S.id !== id) return void toast('换了文件，刚才那张图片没有放进去');
    const md = `![](${p})`;
    if (t && t.isConnected) { const a = t.selectionStart, v = t.value, pre = v.slice(0, a), gap = pre && !pre.endsWith('\n') ? '\n' : ''; t.value = pre + gap + md + '\n' + v.slice(t.selectionEnd); const c = a + gap.length + md.length + 1; t.setSelectionRange(c, c); t.dispatchEvent(new Event('input', { bubbles: true })); } else if (sel) { const k = compose(sel, md + '\n'); const x = cards.get(k).el.querySelector('textarea'); x.setSelectionRange(x.value.length, x.value.length); sel = null; } else {
      const l = !inField(target) && !S.active && S.last && S.last.isConnected && !S.last.closest('[hidden],.off') ? S.last.getBoundingClientRect() : null;
      if (!S.edit) lock(p); else if (l && l.bottom > 50 && l.top < innerHeight) await put(p, S.last); else hold(p);
    }
  }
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
  const k = blk.closest('.pt').dataset.k, p = partOf(k), md = `![](${path})`, ex = S.doc.sheet && /e\d+(\/|$)/.test(k) && k.split('/')[0];
  let j;
  try {
    if (ex) { j = await act('/api/attempt', { unit: ex, md }); reveal(S.doc.parts.some(q => q.key === ex + '/我的做法') ? ex + '/我的做法' : ex); } else j = await act('/api/place', { unit: k, base: p.hash, line: lineOf(blk), md });
    done(ex ? `图片放进了 ${ex} 的「我的做法」` : '图片放好了', j.undo_id);
  } catch (e) { sayErr(e); if (!e.away) hold(path); }
}
const inField = t => t && t.closest && t.closest('textarea,input');
document.addEventListener('beforepaste', e => { if (S.doc && !inField(e.target)) e.preventDefault(); });      /* Safari：没点输入框时也允许粘贴 */
document.addEventListener('paste', e => {
  const f = picks(e.clipboardData);
  if (!S.doc || !f.length) return;
  e.preventDefault();
  const c = !S.sel && !inField(e.target) && S.active && /^(com|new)$/.test(S.active.kind) && S.active.el.querySelector('textarea');      /* 选中了一条批注：图片进它的输入框 */
  images(f, c || e.target, S.sel);
});
document.addEventListener('dragover', e => { if (S.doc && [...e.dataTransfer.types].includes('Files')) e.preventDefault(); });
document.addEventListener('drop', e => { if (!S.doc || !e.dataTransfer.files.length) return; e.preventDefault(); const f = picks(e.dataTransfer); if (!f.length) return toast('这里只能放图片'); const b = e.target.closest('.bd > *, .hd'); if (b && !inField(e.target)) S.last = b; images(f, e.target, null); });

/* ---------------------------------------------------------------- 键盘和启动 */
document.addEventListener('keydown', e => {
  if (composing(e)) return;
  if (e.metaKey && e.altKey && e.code === 'KeyM') { e.preventDefault(); probe(); if (S.sel) compose(S.sel); }
  else if (e.key === 'Escape') { closeMenu(); if (slim.matches) showToc(false, true); hidePop(); if (S.tray) drop(); S.move = null; if (S.active && !inField(e.target)) pick(null); }
  else if (e.metaKey && !e.shiftKey && !e.altKey && e.key === 'z' && S.doc && !inField(e.target) && lastLook()) { e.preventDefault(); lastLook().back(); }
  else if (e.metaKey && !e.shiftKey && !e.altKey && e.key === 'z' && S.doc && S.doc.undo && !inField(e.target)) { e.preventDefault(); undo(S.doc.undo_id, `撤销了「${S.doc.undo}」`); }
  else if (e.metaKey && e.key === 'k' && S.doc) { e.preventDefault(); $('#bar input').focus(); }
});
addEventListener('resize', later);
slim.addEventListener('change', () => { showToc(!slim.matches && localStorage.toc !== '0', true); });
addEventListener('scroll', () => { if (!spotRaf) spotRaf = requestAnimationFrame(() => { spotRaf = 0; spot(); }); }, { passive: true });
addEventListener('popstate', e => {
  const x = e.state;
  if (x && S.doc && new URLSearchParams(location.search).get('f') === S.id) { if (x.at) back(x.at); else if (x.y !== undefined) scrollTo(0, x.y); else if (x.k) jump(x.k); } else start();
});
new ResizeObserver(() => { stay(); later(); }).observe(docEl);
if (document.fonts) document.fonts.ready.then(() => { if (S.doc) { measure(); layout(); } });
document.fonts && document.fonts.addEventListener && document.fonts.addEventListener('loadingdone', () => { measure(); later(); });
async function start() {
  let f = new URLSearchParams(location.search).get('f');
  const m = /^#f=(\w+)$/.exec(location.hash);                /* 工作台的链接 */
  if (m) { f = m[1]; history.replaceState(null, '', '?f=' + f); }
  if (location.hash === '#last') {                         /* Dock 图标：直接回到上次的文件 */
    const j = await call('/api/files').catch(() => ({ files: [] })), x = j.files.find(x => x.state === 'ok');
    f = x && x.id; history.replaceState(null, '', f ? '?f=' + f : '/');
  }
  if (f) open(f, true).then(() => { measure(); layout(); }); else home();
}
window.__mdnote = { S, cards, nodes, source, ranges, band, layout, compose, open, refresh, images, reveal, search, draw };       /* 测试用 */
start();
})();
