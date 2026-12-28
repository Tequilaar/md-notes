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
  if (S.masked) return { drop() {}, dataset: {} };
  const e = h('div', {}, msg, act ? btn(act, () => { e.drop(); fn(); }) : null), kind = msg.replace(/\d+/g, '');
  if (!act) for (const o of [...$('#toast').children]) if (o.dataset.kind === kind) o.drop();      /* 同一种提醒只留最新的 */
  const tm = setTimeout(() => { e.remove(); if (end) end(); }, ms || (act ? 9000 : 4200));
  e.drop = () => { clearTimeout(tm); e.remove(); }; if (!act) e.dataset.kind = kind;
  $('#toast').append(e);
  return e;
}
const clearToasts = () => [...$('#toast').children].forEach(e => e.drop());      /* 换了文件：旧文件的「撤销」不能再点 */

export { R, esc, LABELS, $, TOKEN, VERSION, RELEASE, GUIDE, bar, notice, stage, docEl, side, wires, bands, pop, tray, toc, WHO, S, narrow, slim, h, btn, toCP, fromCP, partOf, composing, when, newId, moving, toast, clearToasts };
