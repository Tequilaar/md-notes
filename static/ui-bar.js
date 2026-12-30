import { blockMenu } from './ui-blocks.js';
import { warning } from './ui-structure.js';
import { practiceMenu } from './ui-practice.js';
import { decisions } from './ui-approval.js';
import { showGuide } from './ui-guide.js';
import { esc, LABELS, $, VERSION, GUIDE, bar, notice, toc, WHO, S, h, btn, toast } from './ui-base.js';
import { undo, call, run, draft, flush, OLD, open, refresh, off, stale, home, pickFile } from './ui-session.js';
import { draw, foldAll, goto, showToc, filter, countOn } from './ui-reader.js';
import { rvFit, rvSync, review, search, searchKey } from './ui-review.js';
import { row } from './ui-cards.js';
import { homeOf, orphan, restore, copy, setEdit } from './ui-editor.js';

const mac = /^Mac/i.test(navigator.userAgentData?.platform || navigator.platform);
export const modifier = e => mac ? e.metaKey : e.ctrlKey;
export const shortcut = mac ? '⌘' : 'Ctrl+';
const short = path => path.replace(/^(?:[a-z]:)?[\\/](?:Users|home)[\\/][^\\/]+/i, '~');

/* ---------------------------------------------------------------- 顶栏 */
function waiting() {
  const d = S.doc;
  // 新到的提议排在原有内容后，避免点击时把原本要跳转的建议挤走。
  return [...d.pending.map(p => ({card:'p:'+p.key})), ...d.suggestions.map(s => ({card:s.id})),
    ...d.comments.filter(c => c.status === 'answered').map(c => ({card:c.id})),
    ...d.proposals.map(p => ({proposal:p.id})), ...d.external.map(p => ({external:p.unit})), ...(d.whole ? [{whole:true}] : [])];
}
let toolbarKey;
function head() {
  if (S.masked) return;
  const d = S.doc;
  if (!d) { toolbarKey = null; bar.hidden = true; rvSync(); return; }      /* 回到首页：下面那条「过标签」也收掉 */
  bar.hidden = false;
  // 同稿刷新时保留鼠标按住的入口。换稿、切换编辑或退出闭卷仍须重建。
  const key = JSON.stringify([S.id,d.name,d.dir,S.edit]);
  if (d.collect && key === toolbarKey && bar.querySelector('#collect-toggle')) return updateHead();
  if (bar.contains(document.activeElement) && document.activeElement.tagName === 'INPUT') return updateHead();
  toolbarKey = key;
  const find = h('input', { type: 'search', placeholder: '查找或跳转', 'aria-label': '查找或跳转', autocomplete: 'off', oninput: e => search(e.target), onfocus: e => search(e.target), onkeydown: searchKey, onblur: () => { if (menuEl && menuEl.dataset.find) closeMenu(); } });
  bar.replaceChildren(
    btn('目录', () => showToc(toc.hidden), 'tocb', { title: '显示或收起左边的目录', 'aria-expanded': String(!toc.hidden), 'aria-controls': 'toc' }),
    btn('', e => fileMenu(e.currentTarget), 'name', { html: `<b>${esc(d.name)}</b><small><bdi>${esc(short(d.dir))}</bdi></small>`, title: d.dir }),
    h('span', { id: 'live' }), btn('有新内容', refresh, 'sync', {id:'sync-state', hidden:!S.held, 'aria-live':'polite'}), find, btn(S.edit ? '编辑中' : '编辑', () => setEdit(!S.edit), 'edb' + (S.edit ? ' on' : ''), { title: S.edit ? '点一下关掉，之后只能批注和标记' : '打开后才能改正文', 'aria-pressed': String(S.edit) }), btn('更多', e => moreMenu(e.currentTarget), '', { 'aria-haspopup': 'menu' }));
  updateHead();
}
function updateHead() {
  if (S.masked) return;
  const d = S.doc, live = $('#live'), n = waiting().length;
  if (!live) return;
  if (!S.held && $('#sync-state')?.textContent === '有新内容') $('#sync-state').hidden = true;
  rvFit();                                                 /* 先看「过标签」还该不该开着，「过标签」那个按钮才画得对 */
  live.replaceChildren(...[

    d.undo && btn(`撤销「${d.undo}」`, () => undo(d.undo_id), 'bare', { title: `只撤销这一次改动（${shortcut}Z）` }),
    n > 0 && btn(`待我看 ${n}`, next, 'todo'),
    d.sheet && h('span.seg', { role: 'group', 'aria-label': '按标签显示' },
      S.study?.page && h('span.label-scope', {title:'标签数量按全文计算，过标签会跨块'}, '全文'),
      ['', ...LABELS].map(l => btn(l || '全部', () => filter(l), S.filter === l ? 'on' : '', { 'aria-pressed': String(S.filter === l), ...countOn(l) }))),
    d.sheet && d.counts && btn('过标签', () => review(!S.rv.on), 'rvb' + (S.rv.on ? ' on' : ''), { title: '按全文逐条查看待定条目，会跨块。每条由你定：必抄、可删，或者先留着', 'aria-pressed': String(S.rv.on), 'aria-controls': 'rv' }),
  ].filter(Boolean));
  rvSync();                                                /* 页面每画一次都经过这里：下面那条「过标签」跟着现在的内容走 */
}
let lastWaiting;
function next() {
  const w = waiting();
  if (!w.length) return;
  const key = item => JSON.stringify([S.id,item]);
  const index = w.findIndex(item => key(item) === lastWaiting);
  const item = w[(index+1) % w.length];
  lastWaiting = key(item);
  if (item.card) return goto(item.card);
  const el = item.proposal ? notice.querySelector(`[data-proposal="${CSS.escape(item.proposal)}"]`) :
    notice.querySelector(item.whole ? 'details.whole' : 'details.external');
  if (!el) return;
  el.open = true;
  const position = S.doc.external.findIndex(p => p.unit === item.external);
  const target = item.proposal || item.whole ? el : el.querySelectorAll('section')[position];
  target?.scrollIntoView({block:'start'});
}
let menuEl = null, trigger = null;
export const onMenuButton = target => trigger?.contains(target);
function closeMenu() {
  trigger?.setAttribute('aria-expanded','false');
  trigger = null;
  menuEl?.remove();
  menuEl = null;
}
function menu(at, items) {
  closeMenu();
  if (at.matches('#bar button')) {
    trigger = at;
    at.setAttribute('aria-expanded','true');
  }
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
  if (trigger === at) return closeMenu();
  const m = menu(at, [item('打开别的 MD 文件…', pickFile), item('回到首页', () => { history.pushState(null, '', '/'); home(); }), item('在 Finder 里显示', () => call('/api/reveal', { f: S.id })), item('去工作台', () => { location.href = 'http://127.0.0.1:8790/'; }), h('hr')]);
  const { files } = await call('/api/files').catch(() => ({ files: [] }));
  if (m !== menuEl || !m.isConnected) return;
  m.append(...files.filter(f => f.id !== S.id && f.state === 'ok').slice(0, 8).map(f => item(f.name, () => open(f.id), f.dir)));
}
function moreMenu(at) {
  if (trigger === at) return closeMenu();
  const d = S.doc, solved = d.comments.filter(c => c.status === 'resolved').length;
  menu(at, [
    practiceMenu(d,item), blockMenu(d,item),
    item('复制给 AI', copyForAI, '把一句话贴给 Claude 或 Codex，它就知道去哪里看'),
    item(S.done ? '不显示已解决的批注' : `显示已解决的批注（${solved}）`, () => { S.done = !S.done; draw(); }),
    h('hr'),
    item('全部收起', () => foldAll(true)), item('全部展开', () => foldAll(false)),
    h('hr'),
    item('导出…', () => exportForm(at), '做成一个自己就能看的 .html，能发给别人、在手机上看、打印'),
    item((d.strict ? '✓ ' : '') + '先同意再改', () => run('/api/mode', { strict: !d.strict }, () => toast(d.strict ? '已关掉：别的程序改了文件，这里会直接显示新内容' : '已打开：别的程序改了文件，会先问你')), d.strict ? 'AI 直接改了文件时，这里仍显示你认可的版本并问你' : '现在：文件被别的程序改了，会直接显示新内容'),
    h('hr'), item('新手导览', () => showGuide(at)),
    VERSION && h('div.none.ver', {}, 'MD 批注 ' + VERSION),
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
  if (S.masked) { notice.textContent = off ? '正在重新连接' : ''; return; }
  const d = S.doc, out = [];
  const issues = d?.structure?.diagnostics.filter(x => x.severity === 'error');
  if (issues?.length) {
    const expanded = notice.querySelector('.read-warning details[open]')?.dataset.snapshot === d.structure.snapshot;
    out.push(warning(d,issues,copy,expanded));
  }
  if (off) out.push(h('div.err', {}, h('span', {}, '本机的服务停了。你写的字还在这一页；从 Dock 重新打开「MD 批注」后会自动接上。')));
  if (stale) out.push(h('div', {}, h('span', {}, '工具换过版本了，这一页还是原来的。刷新以后才用上现在的版本；没保存的字会留着。'), btn('刷新', () => location.reload(), 'main')));
  if (d) {
    decisions(d, out);
    for (const n of d.notes) if (n.kind === 'moved') {      /* 文件搬过家或改过名：本机以前的记录还在旧路径名下，先问，不悄悄从头开始 */
      const unsure = n.from.length > 0 && n.from.every(x => x.unsure), one = n.from.length === 1 && !unsure && n.from[0], names = n.from.map(x => short(x.path)).join('、');
      const say = one ? `它看起来是从「${short(one.path)}」搬过来或改了名的。`
        : unsure ? `以前用过一个同名的文件「${names}」，现在那里找不到了；可是内容差得多，工具拿不准是不是同一份。是同一份的话，让 AI 运行 mdnote moved --changed 旧路径 新路径 接上。`      /* 拿不准的只提醒，不给按钮 */
        : '如果它是搬过来或改过名的，让 AI 运行 mdnote moved 旧路径 新路径 接上' + (n.from.length ? '；旧路径可能是：' + names : '') + '。';
      out.push(h('div', {}, h('span', {}, '本机没有这份文件以前的记录（认可的版本、旧版本、草稿）。' + say + '决定之前可以看和批注，先不能改正文。'),
        one && btn('接上原来的记录', async () => { await flush(); if (S.id === d.id) run('/api/moved', { from: one.id }, () => toast('接上了，以前的记录都在')); }, 'main'), btn('就从现在这一版开始', () => run('/api/fresh', {}))));
    }
    if (d.danger) out.push(h('div.err', {}, h('span', {}, '这个文件突然少了很多内容。请先展开「核对整份文件」比较两份原文，再决定保留哪一份。')));
    else if (d.pending.length) out.push(h('div', {}, h('span', {}, `有 ${d.pending.length} 处在工具外被直接改过，页面显示的还是你认可的版本。`), btn('逐个看', next), d.pending.some(p => p.kind === 'changed') && btn('改动全部保留', () => run('/api/pending', { keep: true, seen: Object.fromEntries(d.pending.map(p => [p.key, p.v])) }))));
    for (const n of d.notes) if (n.kind === 'lost') out.push(h('div', {}, h('span', {}, `批注文件里少了 ${n.n} 条以前的批注，本机还有一份。`), btn('补回来', () => run('/api/restore-log', {}))));
    for (const k of Object.keys(S.drafts).filter(k => orphan(k) || k.startsWith(OLD))) {
      const x = S.drafts[k], t = [x.title, x.text].filter(s => (s || '').trim()).join('\n\n');
      if (/^(r|e|b):/.test(k)) {
        if (t.trim()) out.push(h('div',{}, h('details.proposal.orphan-reply',{},
          h('summary',{},'原卡片已变动，找回未发出的'+(k.startsWith('r:')?'回复':'草稿')),
          h('pre',{},t), btn('复制',()=>copy(t)),btn('丢掉',()=>{
            if (S.drafts[k]!==x) return;
            draft(k,null); notices(); toast('已丢掉','找回来',()=>restore(k,x));
          },'bare'))));
        continue;
      }
      if (!t.trim() || x.text === x.raw) { draft(k, null); continue; }      /* 一个字都没改过 */
      out.push(h('div', {}, h('span', {}, k.startsWith(OLD) ? '搬家以前，你在这份文件里有一处字没保存；接上记录以前，你在同一个地方又写了别的。后写的还在原处，先写的是这一份：' : `你在「${homeOf(k).split('/').at(-1) || '开头'}」里写的字还没保存，现在找不到那一段了（可能删了，也可能改了名）：`, h('small', {}, t.replace(/\s+/g, ' ').slice(0, 90))), btn('复制', () => copy(t)), btn('丢掉', () => { const old = S.drafts[k]; draft(k, null); notices(); toast('已丢掉', '找回来', () => restore(k, old)); }, 'bare')));
    }
    if (d.refused.length && !sessionStorage['rf' + d.refused.at(-1).id]) out.push(h('div', {}, h('span', {}, d.refused.slice(-3).map(r => `${WHO[r.by] || r.by} 想加的「${r.title}」没能放进来：${r.why}`).join('；')), btn('复制内容', () => copy(d.refused.slice(-3).map(r => [r.title, r.text].filter(Boolean).join('\n\n')).join('\n\n'))), btn('知道了', () => { sessionStorage['rf' + d.refused.at(-1).id] = 1; notices(); }, 'bare')));
    if (d.problems.length) out.push(h('div', {}, h('span', {}, d.problems.slice(0, 3).join('；') + (d.problems.length > 3 ? `；还有 ${d.problems.length - 3} 条` : ''))));
  }
  notice.replaceChildren(...out);
}

export { head, updateHead, next, menuEl, closeMenu, menu, item, notices };
