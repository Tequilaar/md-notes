import { initLive } from './ui-live.js';
import { initInline } from './ui-inline.js';
import { initSession, finishComposition } from './ui-session.js';
import { initCollect } from './ui-collect.js';
import { initReader } from './ui-reader.js';
import { initReview } from './ui-review.js';
import { initMaintain } from './ui-maintain.js';
import { initEditor } from './ui-editor.js';
import { initSplit } from './ui-split.js';
import { initPeek, dismissReading } from './ui-peek.js';
import { initApproval, recentRemoval, disarm } from './ui-approval.js';
import { $, docEl, S, slim, composing } from './ui-base.js';
import { undo, call, open, refresh, home, act, done, drawn, use } from './ui-session.js';
import { closeMenu, menu, item, modifier, shortcut } from './ui-bar.js';
import { nodes, draw, back, stay, reveal, showToc, spot, jump, media, setFold } from './ui-reader.js';
import { search } from './ui-review.js';
import { source, ranges, measure, band, lastLook, cards, later, layout, pick } from './ui-cards.js';
import { hidePop, probe, compose, images, drop, inField } from './ui-editor.js';

const cleanups = [];
const clean = fn => cleanups.push(fn);
function on(target, type, fn, options) {
  // 导览内的选字、按键和粘贴只交给示例，不能触发背后文档的批注或收录。
  const listener = target===document || target===window || target===docEl ? e => {
    if (e.target?.closest?.('[data-guide]')) return;
    // 弹窗里切换步骤后，焦点可能暂时落到 body。
    if ((e.target===document.body || e.target===document) && document.getElementById('guide-window')?.open) return;
    fn(e);
  } : fn;
  target.addEventListener(type, listener, options);
  clean(() => target.removeEventListener(type, listener, options));
}
function resize(node, fn) {
  const observer = new ResizeObserver(fn);
  observer.observe(node);
  clean(() => observer.disconnect());
}
const bindings = {on, resize, clean};
initLive(bindings,{shortcut,finishComposition,later});
initInline(bindings,{nodes,setFold,later,disarm,hidePop,finishComposition,refresh,done,call,use,drawn:()=>drawn});
initCollect(bindings);
initSession(bindings);
initReader(bindings);
initReview(bindings);
initApproval(bindings);
initSplit(bindings);
initPeek(bindings);
initEditor(bindings);
initMaintain(bindings, {modifier, shortcut, act, done, media, jump, item, menu, disarm, hidePop, finishComposition});
on(window, 'pagehide', e => {
  if (!e.persisted) for (const fn of cleanups.splice(0).reverse()) fn();
});

/* ---------------------------------------------------------------- 键盘和启动 */
on(document, 'keydown', e => {
  if (S.masked || e.target.closest?.('.live-editor') || composing(e) || dismissReading(e)) return;
  if (modifier(e) && e.altKey && e.code === 'KeyM') { e.preventDefault(); probe(); if (S.sel) compose(S.sel); }
  else if (e.key === 'Escape') { closeMenu(); if (slim.matches) showToc(false, true); hidePop(); if (S.tray) drop(); S.move = null; if (S.active && !inField(e.target)) pick(null); }
  else if (modifier(e) && !e.shiftKey && !e.altKey && e.key === 'z' && S.doc && !inField(e.target)) {
    const recent = recentRemoval() || lastLook();
    if (recent || S.doc.undo || S.removing === S.id) e.preventDefault();
    if (e.repeat || S.removing === S.id) return;
    if (recent) recent.back();
    else if (S.doc.undo) undo(S.doc.undo_id, `撤销了「${S.doc.undo}」`);
  }
  else if (modifier(e) && e.key === 'k' && S.doc) { e.preventDefault(); $('#bar input').focus(); }
});
on(window, 'resize', later);
on(slim, 'change', () => { if (!S.split) showToc(!slim.matches && localStorage.toc !== '0', true); });
on(window, 'scroll', () => { if (!S.spotRaf) S.spotRaf = requestAnimationFrame(() => { S.spotRaf = 0; spot(); }); }, { passive: true });
on(window, 'popstate', e => {
  if (S.live && !S.live.leave()) { history.pushState(null,'','?f='+S.id);return; }
  const x = e.state;
  if (x && S.doc && new URLSearchParams(location.search).get('f') === S.id) { if (x.at) back(x.at); else if (x.y !== undefined) scrollTo(0, x.y); else if (x.k) jump(x.k); } else start();
});
resize(docEl, () => { stay(); later(); });
if (document.fonts) document.fonts.ready.then(() => { if (S.doc) { measure(); layout(); } });
document.fonts && document.fonts.addEventListener && on(document.fonts, 'loadingdone', () => { measure(); later(); });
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
