/* 差异的原文和确认凭据都来自同一张快照，按钮闭包不重新取最新版。 */
import { S, btn, h, toast, composing } from './ui-base.js';
import { run } from './ui-session.js';

export function proof(s) {
  const {seen_base, seen_diff_hash} = s?.preview || {};
  return {seen_base, seen_diff_hash};
}

export function preview(s, open = false) {
  const p = s.preview;
  if (!p || p.blocked) return h('div.err', {}, p?.blocked || '请重新打开文件');
  const box = h('details.compare', {open}, h('summary', {}, '核对完整差异'),
    h('div', {}, p.where),
    p.before && h('pre.before', {}, p.before),
    p.after && h('pre.after', {}, p.after));
  box.addEventListener('toggle', () => { if (!box.open) disarm(); });
  return box;
}

export function decisions(d, out) {
  for (const a of d.proposals || []) {
    const disabled = !!a.preview.blocked;
    const decide = ok => {
      if (S.masked || S.doc !== d || !box.open || (ok && !box.querySelector('details.compare[open]'))) return;
      disarm();
      run('/api/proposal', {to:a.id, ok, ...proof(a)}, () => toast(ok ? '已批准新增' : a.preview.finish ? '已结束，正文未改动' : '已拒绝新增'));
    };
    const box = h('details.proposal', {'data-proposal':a.id},
      h('summary', {}, (a.by === 'user' ? '上次新增未完成' : '待批准新增') + ' · ' + a.title),
      preview(a, true),
      disabled && h('pre',{},a.text),
      a.preview.finish && h('p',{},'请核对正文。结束只关闭请求，已在文件里的字会保留。'),
      h('div.act', {}, btn('批准新增', () => decide(true), 'approve', {disabled}),
        a.preview.seen_diff_hash && btn(a.preview.finish ? '已核对，结束这条' : '拒绝', () => decide(false), 'refuse')));
    const compare = box.querySelector('.compare');
    compare?.addEventListener('toggle', () => { box.querySelector('.approve').disabled = !compare.open; });
    box.addEventListener('click', e => {
      if (e.target.closest('.compare[open]') && !e.target.closest('button, a, input, summary') &&
          getSelection().isCollapsed && !disabled) {
        arm(box, 'Enter', () => decide(true));
      }
    });
    box.addEventListener('toggle', () => { if (!box.open) disarm(); });
    out.push(h('div.proposal-wrap', {}, box));
  }
  if (d.whole) {
    const p = d.whole;
    const label = d.danger ? '就用现在的' : '认可这份文件的全部改动';
    const box = h('details.proposal.whole',{},
      h('summary',{},p.where+'，核对整份文件'),
      h('p',{},'这一步会同时认可本次外部新增、修改、删除和顺序。待批准的建议仍需单独处理。'),
      h('div.compare',{}, h('strong',{},'上次认可的内容'),h('pre.before',{},p.before || '（空文件）'),
        h('strong',{},'现在磁盘里的内容'),h('pre.after',{},p.after || '（空文件）')),
      h('div.act',{},btn(label,()=> {
        if (S.doc===d && box.open) run('/api/accept-current',{...proof({preview:p})},()=>toast('已认可当前文件，磁盘原文未改动'));
      },'approve'),d.danger && btn('恢复整个文件',()=> {
        if (S.doc===d && box.open) run('/api/restore',{stamp:d.stamp});
      },'refuse')));
    out.push(h('div.proposal-wrap',{},box));
  }
  if (!d.external?.length) return;
  const keys = d.external.map(x => x.unit);
  const agree = keys => run('/api/recognize', {stamp:d.stamp, keys});
  out.push(h('div.proposal-wrap', {}, h('details.proposal.external', {},
    h('summary', {}, `文件外新增了 ${keys.length} 段，查看后认可`),
    h('p', {}, '文字已在磁盘上。这里只确认看过的段落，其他改动保持待核对。'),
    ...d.external.map(x => h('section', {}, h('pre.after', {}, x.raw),
      btn('认可这一段', () => agree([x.unit]), 'approve'))),
    keys.length > 1 && btn('认可本批全部新增', () => agree(keys), 'approve'))));
}

let until = 0;
export function disarm() {
  if (S.armed) {
    S.armed.el.classList.remove('armed');
    delete S.armed.el.dataset.shortcut;
  }
  S.armed = null;
}
function arm(el, key, action) {
  disarm();
  if (S.ime || S.masked || Date.now() < until || S.rv.on) return;
  S.armed = {el, key, action, doc:S.doc};
  el.dataset.shortcut = key === 'Enter' ? '回车批准' : '退格删除原批注';
  el.classList.add('armed');
}
export function armCard(c, accept) {
  if (c.kind === 'sug' && c.data.state === 'open' && !c.data.preview?.blocked && !c.el.querySelector('.approve:disabled') && !S.back) {
    const box = c.el.querySelector('.compare');
    if (!box || !c.el.isConnected) return;
    box.open = true;
    arm(c.el, 'Enter', () => accept(c));
  }
  if (c.kind === 'com' && c.data.by === 'user' && !c.data.deleted_root && !S.drafts['e:'+c.id] &&
      !S.drafts['r:'+c.id]?.text && !c.data.replies.some(r => S.drafts['e:'+r.id])) {
    arm(c.el, 'Backspace', () => removeComment(c.id));
  }
}
export function removeComment(id) {
  const doc = S.id;
  S.removing = doc;
  return run('/api/remove',{to:id}, j => {
    const restore = () => {
      if (doc !== S.id) return;
      if (S.lastRemoval?.id === id) S.lastRemoval = null;
      S.removing = doc;
      run('/api/unremove',{to:id}).finally(() => { if (doc===S.id) S.removing=null; });
    };
    const t = toast('批注删掉了','找回来',restore);
    t.dataset.removed = id;
    // 提示会自己消失。最近一次删除的撤销目标保留到正文改变、已找回或离开这份文件。
    S.lastRemoval = {doc, id, at:j.undo_id, back:() => { t.drop(); restore(); }};
  }).finally(() => { if (doc===S.id) S.removing=null; });
}

export function recentRemoval() {
  const t = [...document.querySelectorAll('#toast [data-removed],#toast [data-lk]')].at(-1);
  const last = S.lastRemoval;
  if (!last || last.doc !== S.id || last.at !== S.doc.undo_id || t?.dataset.lk) return null;
  return last;
}

function visible(a) {
  if (!a?.el.isConnected || a.doc !== S.doc || S.masked || document.hidden) return false;
  const r = a.el.getBoundingClientRect();
  return r.width > 0 && r.height > 0 && r.bottom > (document.querySelector('#bar')?.offsetHeight || 0) &&
    r.top < innerHeight && r.right > 0 && r.left < innerWidth;
}

export function initApproval({on}) {
  for (const name of ['pointerdown','focusin','compositionstart','visibilitychange','beforeinput','popstate','blur']) {
    on(window, name, disarm, true);
  }
  on(document, 'compositionend', () => { until = Date.now()+300; disarm(); }, true);
  on(window, 'scroll', () => { if (S.armed && !visible(S.armed)) disarm(); }, true);
  on(document, 'keydown', e => {
    if (['Enter',' ','Spacebar'].includes(e.key) && (e.target.closest?.('button.refuse') ||
        (e.repeat && e.target.closest?.('button.approve')))) {
      e.preventDefault();
      disarm();
      return;
    }
    const a = S.armed;
    if (!a) return;
    disarm();
    if (a.key !== e.key || !visible(a) || e.defaultPrevented || e.repeat || e.metaKey || e.ctrlKey ||
        e.altKey || e.shiftKey || S.ime || S.rv.on || composing(e) || Date.now() < until ||
        !getSelection().isCollapsed || e.target.closest?.('button,a,input,textarea,select,[contenteditable],summary,.menu')) return;
    if (a.key === 'Enter' && !a.el.querySelector('details.compare[open]')) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    a.action();
  }, true);
}
