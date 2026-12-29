/* v2 整段编辑。只持有打开时的正文切片和版本。选区编辑与结构维护仍交给原弹窗。 */
import { S, h, btn, toCP, toast, newId } from './ui-base.js';
import { mount } from './ui-live.js';

let ui;
export function inline({x,stamp},a,z,body,at) {
  if (S.live) return;
  const f=S.id, {raw,hash}=x.p, unit=x.key, text=raw.slice(a,z);
  const node=ui.nodes.get(unit), bd=body||node?.bd;
  if (!bd?.isConnected) return;
  if (bd===node?.bd && node.inn.hidden) ui.setFold(unit,false);
  if (bd.closest('[hidden]')) return;
  const original={action:'range_edit',f,stamp,base:hash,unit,
    start:toCP(raw,a),end:toCP(raw,z),expected:text};
  let busy=false, last, op, uncertain=false, outdated=false;
  ui.disarm();ui.hidePop();getSelection().removeAllRanges();
  const ed=mount({text,label:'编辑 '+x.p.title,save,cancel:leave});
  const {root,confirm,msg}=ed;
  const dirty=()=>busy||uncertain||ed.uploading||ed.value!==text;
  const current=S.live={root,dirty,leave,pending:false};
  bd.classList.add('live-original');
  bd.after(root);
  ed.focus(at==null?0:Math.min(text.length,Math.max(0,at-a)));
  ui.later();

  function close(saved=false) {
    if (current!==S.live) return;
    if (S.ime) ui.finishComposition();
    S.live=null;
    ed.destroy(); root.remove(); bd.classList.remove('live-original');
    ui.later();
    if (!saved && (outdated||current.pending||S.held||uncertain)) ui.refresh();
  }
  function leave() {
    if (busy) return false;
    if (!dirty()) {close();return true;}
    confirm.hidden=false;
    confirm.replaceChildren(h('span',{},uncertain?'上次保存结果未知，建议先重试。':'修改还没保存。'),
      btn('继续编辑',()=>{confirm.hidden=true;ed.focus();},'bare'),
      btn('放弃修改',()=>{ if (!busy) close(); },'live-discard bare'));
    confirm.scrollIntoView({block:'nearest'});
    return false;
  }
  async function save() {
    if (busy||current!==S.live||S.id!==f||S.masked||!S.edit) return;
    const value=ed.value;
    if (value===text&&!uncertain) return close();
    if (value!==last) {last=value;op=newId();uncertain=false;}
    const n=ui.drawn();
    busy=true;ed.freeze(true);confirm.hidden=true;msg.replaceChildren();
    try {
      const j=await ui.call('/api/v2/maintain',{...original,replacement:value,operation_id:op});
      if (current!==S.live||S.id!==f) return;
      close(true);
      const doc=await ui.use(f,n,j.doc);
      if (!doc) return;
      if (uncertain) toast('上次操作已处理，请核对最新改动');
      else if (j.doc.undo_id && doc.undo_id===j.doc.undo_id) ui.done('已保存 '+j.id,doc.undo_id);
      else toast('已保存');
    } catch (e) {
      if (current!==S.live) return;
      busy=false;ed.freeze(false);
      if (e.off) uncertain=true;
      msg.textContent=e.off?'没收到保存结果，文字已保留。点保存可重试同一次操作。':e.msg||'暂时无法保存';
      if (e.status===409) {
        outdated=true;
        const details=h('details',{},h('summary',{},'核对现在的原文'),h('pre.cur',{},e.current||'请重新打开文稿核对'));
        msg.append(' 你的输入已保留，请核对后再编辑。',details);
      }
      msg.scrollIntoView({block:'nearest'});
    }
  }
}

export function initInline({on,clean},actions) {
  ui=actions;
  function guard(e) {
    const active=S.live;
    if (!active||active.root.contains(e.target)) return;
    // 仅拦会切换文档、卡片、视图或引起重绘的控件。正文其余位置仍可滚动、阅读。
    if (!e.target.closest?.('button,a,input,textarea,select,summary,.hd,.cnt,[role=button],#toc,.card,[data-go],.menu')
        && e.type!=='dblclick') return;
    if (!active.leave()) {e.preventDefault();e.stopImmediatePropagation();}
  }
  on(document,'click',guard,true);
  on(document,'dblclick',guard,true);
  on(document,'keydown',e=>{
    if (!S.live||S.live.root.contains(e.target)||e.isComposing||e.keyCode===229) return;
    if (e.key==='Escape'||e.key==='Enter'||((e.metaKey||e.ctrlKey)&&['k','z','m'].includes((e.key||'').toLowerCase()))) {
      if (!S.live.leave()) {e.preventDefault();e.stopImmediatePropagation();}
    }
  },true);
  on(window,'beforeunload',e=>{
    if (S.live?.dirty()) {e.preventDefault();e.returnValue='';}
  });
  clean(()=>{S.live=null;});
}
