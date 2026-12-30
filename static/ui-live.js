/* 一个正文输入面。先可用纯文本，再原样交给本机 CodeMirror。 */
import { S, h, btn, composing } from './ui-base.js';
import { livePreview } from './ui-decor.js';

const mounted=new Set();
let actions;

export function initLive({on,clean},ui) {
  actions=ui;
  // 旧稿刷新、换文档、收回草稿都可能移走整个编辑节点。
  const observer=new MutationObserver(()=>{
    for (const root of mounted) if (!root.isConnected) root.editor.destroy();
  });
  observer.observe(document.getElementById('doc'),{childList:true,subtree:true});
  clean(()=>{
    observer.disconnect();
    for (const root of mounted) root.editor.destroy();
  });
  on(document,'keydown',e=>{
    const ed=e.target.closest?.('.live-editor')?.editor;
    if (!ed) return;
    const save=e.key==='Enter'&&(e.metaKey||e.ctrlKey);
    if (!save&&e.key!=='Escape') return;
    if (S.ime||composing(e)) {
      // 交由输入法处理选字与取消，不把回车交给编辑器的换行命令。
      e.stopPropagation();
      if (save && !e.isComposing) e.preventDefault();
      return;
    }
    e.preventDefault(); e.stopPropagation();
    if (!e.repeat) (save?ed.save:ed.escape)();
  },true);
}

export function mount({text,label,key,change,save,cancel,escape=cancel,example=false}) {
  const id=S.id, ctx=example?{f:null,refs:{}}:{f:id,refs:S.refs};
  let view, dead=false, source=false, loading=0, frozen=false;
  const area=h('div.live-area'), msg=h('div.live-error.msg',{role:'status'});
  const confirm=h('div.live-confirm',{hidden:true});
  const plain=h('textarea',{value:text,spellcheck:'false','aria-label':label});
  const mode=btn('纯源码',()=>{
    if (!view||S.ime||frozen) return;
    source=!source;
    mode.setAttribute('aria-pressed',String(source));
    view.dispatch({effects:preview.toggle.of(source)});
    mode.textContent=source?'实时渲染':'纯源码';
    root.classList.toggle('as-source',source);
    view.focus();
  },'live-mode bare',{hidden:true,'aria-pressed':'false'});
  const ok=btn('保存',()=>ed.save(),'main live-save',{title:'保存（'+actions.shortcut+'↩）'});
  const back=btn('取消',()=>ed.cancel(),'live-cancel',{title:'取消（Esc）'});
  const row=h('div.row.live-footer',{},ok,back,h('kbd',{},actions.shortcut+'↩ 保存'),mode);
  const root=h('div.ed.live-editor',{},area,confirm,row,msg);
  area.append(plain);
  mounted.add(root);
  let preview, cm, lock, frame, waiting, composingHere=false;
  function fit() {
    cancelAnimationFrame(frame);
    frame=requestAnimationFrame(()=>{
      if (dead) return;
      if (!view) { plain.style.height='auto'; plain.style.height=(plain.scrollHeight+3)+'px'; }
      actions.later();
    });
  }
  const changed=()=>{
    confirm.hidden=true;
    change?.(ed.value); fit();
  };
  if (key) plain.dataset.d=key;
  function selection() {
    if (view) return view.state.selection.main;
    return {from:plain.selectionStart,to:plain.selectionEnd};
  }
  const ed=root.editor={
    root,row,msg,confirm,
    get view() { return view; },
    get value() { return view?view.state.doc.toString():plain.value; },
    get uploading() { return loading>0; },
    selection,
    focus(from,to=from) {
      if (dead) return;
      if (view) {
        if (from!=null) view.dispatch({selection:{anchor:from,head:to},scrollIntoView:true});
        view.focus();
      } else {
        plain.focus({preventScroll:true});
        if (from!=null) plain.setSelectionRange(from,to);
      }
    },
    save() {
      if (loading) { msg.textContent='图片还在上传，请稍后保存'; return; }
      if (!dead&&!frozen&&!S.ime) save();
    },
    escape() { if (!dead&&!frozen) escape(); },
    cancel() { if (!dead&&!frozen) cancel(); },
    freeze(on) {
      frozen=ok.disabled=back.disabled=mode.disabled=plain.readOnly=on;
      ok.textContent=on?'正在保存…':'保存';
      if (view) view.dispatch({effects:lock.reconfigure([
        cm.EditorState.readOnly.of(on),cm.EditorView.editable.of(!on)])});
    },
    async paste(files,upload) {
      if (loading||frozen||dead) return;
      loading++;
      const paths=[];
      waiting={...selection()};
      try {
        for (const file of files) {
          const path=await upload(file);
          if (dead||S.id!==id||!root.isConnected) return;
          paths.push('![]('+path+')');
        }
        const {from,to}=waiting;
        const gap=from && ed.value[from-1]!=='\n'?'\n':'';
        const insert=gap+paths.join('\n')+'\n',anchor=from+insert.length;
        if (view) view.dispatch({changes:{from,to,insert},selection:{anchor},scrollIntoView:true,userEvent:'input.paste'});
        else { plain.setRangeText(insert,from,to,'end');changed(); }
        msg.textContent='';
      } catch(e) { if (!dead) msg.textContent=e.msg||'图片没能插入，请重试'; }
      finally { loading--;waiting=null; }
    },
    destroy() {
      if (dead) return;
      dead=true; mounted.delete(root);
      cancelAnimationFrame(frame); view?.destroy();
      if (S.ime && composingHere) actions.finishComposition();
    }
  };
  root.oncompositionstart=()=>{composingHere=true;};
  root.oncompositionend=()=>{composingHere=false;};
  plain.oninput=()=>{
    if (waiting) waiting={from:plain.selectionEnd,to:plain.selectionEnd};
    changed();
  };
  fit();
  async function load() {
    try {
      cm=await import('./codemirror/cm.min.js');
      if (dead||view||frozen||!root.isConnected) return;
      if (S.ime && plain===document.activeElement) {
        // 首次加载恰逢选字。等浏览器交回完整输入再接管，不拆正在组字的节点。
        plain.oncompositionend=plain.onblur=()=>{
          plain.oncompositionend=plain.onblur=null;
          setTimeout(load,0);
        };
        return;
      }
      const focus=plain===document.activeElement;
      const {from:anchor,to:head}=selection();
      const {EditorView,EditorState,Compartment}=cm;
      preview=livePreview(cm,ctx);
      lock=new Compartment();
      const state=EditorState.create({
        doc:plain.value,selection:{anchor,head},
        extensions:[
          lock.of([]),cm.markdownLanguage,cm.history(),
          cm.keymap.of([...cm.historyKeymap,...cm.defaultKeymap]),
          EditorView.lineWrapping,cm.highlightActiveLine(),preview.field,
          EditorView.contentAttributes.of({'aria-label':label,spellcheck:'false',autocorrect:'off',
            ...(key?{'data-d':key}:{})}),
          EditorView.updateListener.of(u=>{
            if (u.docChanged) {
              if (waiting) {
                const touched=u.changes.touchesRange(waiting.from,waiting.to);
                waiting.from=u.changes.mapPos(waiting.from,1);
                waiting.to=touched?waiting.from:Math.max(waiting.from,u.changes.mapPos(waiting.to,-1));
              }
              changed();
            } else if (u.selectionSet) fit();
          })
        ]
      });
      view=new EditorView({state,parent:area});
      plain.remove(); mode.hidden=false;
      if (focus) view.focus();
      fit();
    } catch {
      view?.destroy();view=null;
      if (!area.contains(plain)) area.replaceChildren(plain);
      mode.hidden=true;
      mode.before(h('span.live-fallback',{},'预览暂不可用，正在编辑源码'));
      fit();
    }
  }
  load();
  return ed;
}
