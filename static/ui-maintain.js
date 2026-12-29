/* 只维护已核对的 v2。表单始终持有打开时的段、偏移和版本，提交交给统一服务。 */
import { S, R, h, btn, toCP, fromCP, composing, newId, toast } from './ui-base.js';

let ui, active;
const questions = ['single','synthesis'];
const editable = [...questions,'method','entry','point','answer','attempt'];
const labels = {single:'例题', synthesis:'综合题', method:'通用方法', entry:'附录', point:'知识点',
  answer:'本题解答', attempt:'我的做法'};
const input = (name,value='',placeholder='') => h('input',{name,value,placeholder});
const area = (name,value='',placeholder='') => h('textarea',{name,value,placeholder,spellcheck:'false'});
const field = (name,node) => h('label.m-field',{},h('span',{},name),node);
const check = (name,text,checked=false,value='yes',type='checkbox') =>
  h('label.m-check',{},h('input',{type,name,value,checked}),h('span',{},text));
const list = (name,items,value) => h('select',{name},items.map(([id,text])=>h('option',{value:id,selected:id===value},text)));
const tip = s => h('p.m-tip',{},s);

function snapshot(key) {
  const {structure:v, parts, comments, stamp} = S.doc;
  if (!S.edit || S.masked || active || v?.schema!=='v2') return;
  const objects = new Map(), keys = new Map();
  for (const p of parts) {
    const obj = v.by_key[p.key];
    if (!obj) continue;
    const x = {...obj,p,key:p.key};
    objects.set(obj.id,x);
    keys.set(p.key,x);
  }
  const x = keys.get(key);
  if (!v.valid || !x?.valid || x.p.locked || parts.some(p=>p.locked)) {
    toast('请先核对文稿中的问题或外部变化');
    return;
  }
  const all = [...objects.values()];
  const group = kind => all.filter(o=>o.kind===kind && o.valid && v.by_id[o.id]===o.key);
  return {x, v, stamp, comments, all, get:id=>objects.get(id), byKey:k=>keys.get(k), group};
}

// 关系尾行由结构操作管理，整段编辑也不重写标题、首尾换行或关系行。
function bounds(x) {
  const {raw} = x.p;
  let end = raw.length;
  const at = x.meta_range?.[0];
  if (at>=x.range[0] && at<x.range[1]) end = fromCP(raw,at-x.range[0]);
  const start = raw.indexOf('\n')+1;
  return [start+(raw.slice(start,end).match(/^\n*/)[0].length),raw.slice(0,end).replace(/\n+$/,'').length];
}
function content(x) {
  return x ? x.p.raw.slice(...bounds(x)) : '';
}
function preview(parent,source) {
  const bd = h('div.m-preview.bd');
  const paint = () => {
    try {
      bd.innerHTML = R.part(source(),{f:S.id,refs:S.refs}).body;
      bd.querySelectorAll('[data-s],[data-e]').forEach(n=>{delete n.dataset.s;delete n.dataset.e;});
      ui.media(bd);
    } catch { bd.textContent = '暂时无法预览，请核对格式'; }
  };
  parent.append(h('section.m-result',{},h('b',{},'实时预览'),bd));
  paint();
  return paint;
}

function dialog(ctx,title,action,submit,destructive=false) {
  const {x,stamp} = ctx, f = S.id;
  const pane = h('div.m-body'), error = h('div.m-error',{role:'alert',hidden:true});
  const save = btn(submit,send,destructive?'main m-save m-danger':'main m-save');
  const back = btn('取消',cancel,'m-cancel');
  const form = h('fieldset',{},pane);
  const el = h('dialog.no',{id:'maintain','aria-labelledby':'m-title'},
    h('header',{},h('h2',{id:'m-title'},title),h('span',{},x.p.title)),form,error,
    h('footer',{},destructive?tip('确认后可撤销'):h('kbd',{},`${ui.shortcut} ↩ 保存`),back,save));
  let dirty = false, busy = false, read, last, op, uncertain = false;
  const forget = () => {
    el.close(); el.remove(); active=null;
    ui.finishComposition();
  };
  const show = () => {
    if (f!==S.id || !S.edit || S.masked || active) return toast('请在原文打开编辑后找回');
    ui.disarm();ui.hidePop();getSelection().removeAllRanges();
    active={el,f,forget}; document.body.append(el);el.showModal();
    const target=el.querySelector('input:not([type]),textarea');
    (destructive?back:target||back).focus({preventScroll:true});
  };
  function cancel() {
    if (busy) return;
    forget();
    if (dirty) toast('已取消修改','找回来',show);
  }
  async function send() {
    if (busy || save.disabled || f!==S.id || S.masked || !S.edit || active?.el!==el || S.ime) return;
    const body = {action,stamp,base:x.p.hash,...read()};
    const now = JSON.stringify(body);
    if (last!==now) { last=now;op=newId();uncertain=false; }
    busy=true;form.disabled=back.disabled=save.disabled=true;error.hidden=true;
    save.textContent='正在保存…';
    try {
      const j = await ui.act('/api/v2/maintain',{...body,operation_id:op});
      if (active?.el!==el || f!==S.id) return;
      forget();
      const msg = ({extract_method:'已提炼 ',delete_object:'已删除 ',merge_questions:'已合并到 ',
        replace_question:'已替换为 ',reuse_methods:'已更新方法 · '})[action]||'已保存 ';
      // 丢回包之后重试，服务可能只回放凭据。不能把随后其他窗口的改动当作本次撤销。
      if (uncertain) toast('上次操作已处理 · '+j.id+'。请在顶栏核对最新改动');
      else if (j.undo_id && j.undo_id===j.doc.undo_id) ui.done(msg+j.id,j.undo_id);
      else toast(msg+j.id);
    } catch(e) {
      if (active?.el!==el) return;
      if (e.off) uncertain=true;
      busy=false;form.disabled=back.disabled=save.disabled=false;save.textContent=submit;
      error.hidden=false;
      error.replaceChildren(h('strong',{},e.off?'没收到保存结果。可以重试同一次操作。':e.msg||'请重新核对文稿'));
      if (e.status===409) {
        error.append(tip('你的输入已保留。请核对后重新打开编辑。'));
        if (e.current) error.append(h('pre',{},e.current));
        if (e.refs) error.append(tip('引用位置 · '+e.refs.map(r=>r.id).join('、')));
      }
    }
  }
  el.oninput=()=>{dirty=true;};
  el.oncancel=e=>{e.preventDefault();if(!S.ime)cancel();};
  el.onkeydown=e=>{
    e.stopPropagation();
    if (composing(e) || S.ime || e.repeat) {
      if (e.key==='Enter' && (ui.modifier(e) || e.target.tagName==='BUTTON')) e.preventDefault();
      return;
    }
    if (ui.modifier(e) && e.key==='Enter') {e.preventDefault();if(!destructive)send();}
  };
  return {pane,save,cancel,open(fn){read=fn;show();}};
}

export function compare(key,sel) {
  if (!editable.includes(S.doc.structure?.by_key?.[key]?.kind)) return;
  const c=snapshot(key);
  if (!c) return;
  const {x}=c, {raw}=x.p;
  const [a,z]=bounds(x), start=sel?.s??a, end=sel?.e??z;
  if (sel?.more || start<a || end>z || start>=end) return toast('请选中同一段正文里的字，保留标题和编号');
  const expected=raw.slice(start,end), tx=area('replacement',expected);
  const d=dialog(c,sel?'局部编辑':'整段编辑','range_edit','保存');
  const grid=h('div.m-grid'), draft=h('section.m-draft',{},field(sel?'替换为':'修改正文',tx));
  let orig;
  if (sel) {
    orig=h('pre',{},raw.slice(a,start),h('mark',{},expected),raw.slice(end,z));
    grid.append(h('section.m-source',{},h('b',{},'原文'),orig));
  } else grid.classList.add('m-whole');
  grid.append(draft);
  d.pane.append(grid);
  tx.oninput=preview(sel?draft:grid,()=>raw.slice(a,start)+tx.value+raw.slice(end,z));
  d.open(()=>({unit:key,start:toCP(raw,start),end:toCP(raw,end),expected,replacement:tx.value}));
  if (sel) {
    const mark=orig.querySelector('mark');
    orig.scrollTop=mark.offsetTop-orig.offsetTop-orig.clientHeight/3;
  }
}

function extract(key,sel) {
  const c=snapshot(key);
  if (!c) return;
  const {x}=c,answer=c.byKey(x.answer_key);
  const title=input('title','','给方法起个简短的名字');
  const body=area('body',sel ? answer.p.raw.slice(sel.s,sel.e) : content(answer),'写下能用在同类题中的做法');
  const point=list('point',c.group('point').map(o=>[o.id,o.p.title]),x.primary_point);
  const d=dialog(c,'提炼通用方法','extract_method','提炼并引用');
  const left=h('section',{},field('方法名称',title),field('放在哪个知识点下',point),field('通用解法',body));
  const right=h('section');
  d.pane.append(h('div.m-grid',{},left,right));
  body.oninput=preview(right,()=>body.value);
  const short=area('new_answer',content(answer));
  if (answer) {
    const option=check('simplify','同时精简本题解答');
    const edit=field('精简后的解答',short);
    edit.hidden=true;
    option.onchange=e=>{edit.hidden=!e.target.checked;};
    right.append(option,edit);
  } else right.append(tip('这道题还没有解答。方法将直接关联到题目。'));
  d.open(()=>({question:key,title:title.value,body:body.value,point:point.value,point_base:c.get(point.value).p.hash,
    ...(answer && !short.parentElement.hidden ? {simplify_answer:true,answer_base:answer.p.hash,new_answer:short.value}:{})}));
}

function choices(c,parent,kind,selected,skip) {
  const box=h('div.m-options'),groups=new Map();
  for (const o of c.group(kind)) {
    if (o.id===skip) continue;
    const block=o.block_id||c.get(o.parent_id)?.block_id;
    if (!groups.has(block)) {
      const row=h('div',{},h('b',{},c.get(block)?.p.title || '其他'));
      groups.set(block,row);box.append(row);
    }
    groups.get(block).append(check(kind,o.p.title,selected.includes(o.id),o.id));
  }
  parent.append(groups.size?box:tip('暂无可选项'));
  return ()=>{
    const ids=[...box.querySelectorAll('input:checked')].map(e=>e.value);
    return [...selected.filter(id=>ids.includes(id)),...ids.filter(id=>!selected.includes(id))];
  };
}
function reuse(c) {
  const d=dialog(c,'复用已有方法','reuse_methods','保存引用');
  d.pane.append(tip('勾选的方法会显示在题目下方。取消勾选只移除本题的引用，方法原文会保留。'));
  const selected=choices(c,d.pane,'method',c.x.method_refs);
  d.open(()=>({question:c.x.key,method_ids:selected()}));
}

// 同一来源可以有多条边。与服务一致，成组删除时只统计子树外的引用。
function impact(c,old,d,remove) {
  const [a,z]=old.subtree_range, inside=o=>o.range[0]>=a && o.range[0]<z;
  const members=c.all.filter(inside), keys=new Set(members.map(o=>o.key));
  const refs=[];
  for (const o of members) {
    for (const edge of c.v.ref_by[o.id]||[]) {
      const from=c.get(edge.from_id);
      if (from && !inside(from)) refs.push({from,kind:edge.kind});
    }
  }
  const notes=c.comments.filter(n=>!n.deleted_root && !n.mark && keys.has(n.pos?.unit??n.unit));
  const imageCount=raw=>{
    if (!raw?.includes('![')) return 0;
    const template=h('template',{html:R.part(raw,{f:S.id,refs:S.refs}).body});
    return template.content.querySelectorAll('img').length;
  };
  const images=members.reduce((n,o)=>n+imageCount(o.p.raw),0);
  const attached=notes.reduce((n,o)=>n+imageCount(o.text)+o.replies.reduce((m,r)=>m+imageCount(r.text),0),0);
  const warning=h('section.m-impact',{},h('b',{},old.p.title+' · '+notes.length+' 条批注 · 正文含 '+images+' 张图'),
    tip(remove?'将删除这一项及其下属内容，原批注留在记录中。':
      (old===c.x?'旧题批注不会自动移到新题。':'并入题的批注不会自动移到保留题。')+'旧题的做法会随题移除，操作后可撤销。'));
  d.save.disabled=!!refs.length;
  if (attached) warning.append(tip('批注和回复另含 '+attached+' 张图。'));
  if (!refs.length) {
    warning.append(tip('其他位置没有引用这里。'));
    return {warning,read:()=>({ref_mode:'block'})};
  }
  const refList=h('div.m-refs',{},h('b',{},'有 '+refs.length+' 处引用，点击可前往处理'),
    refs.map(({from,kind})=>{
      const o=['answer','attempt'].includes(from.kind)?c.get(from.parent_id):from;
      return btn(o.p.title,()=>{d.cancel();ui.jump(from.key);},'bare',{title:kind==='link'?'正文链接':'关联引用'});
    }));
  warning.append(refList);
  if (!remove) {
    const box=check('redirect',old===c.x?'把以上引用改指新题号':'把以上引用改指保留题 '+c.x.id);
    box.onchange=e=>{d.save.disabled=!e.target.checked;};
    warning.append(box);
    return {warning,read:()=>({ref_mode:box.firstChild.checked?'retarget':'block'})};
  }
  const alternatives=c.group('method').filter(o=>o.id!==old.id);
  const other=list('other',[['','选择另一种方法'],...alternatives.map(o=>[o.id,o.p.title])],'');
  const mode=()=>warning.querySelector('[name=mode]:checked')?.value||'block';
  other.disabled=true;
  if (old.kind==='method') {
    if (alternatives.length) warning.append(h('div.m-row',{},
      check('mode','改引其他方法',false,'retarget','radio'),other));
    if (refs.every(r=>r.kind==='method')) warning.append(check('mode','移除方法引用并删除',false,'unlink','radio'));
    warning.onchange=()=>{
      other.disabled=mode()!=='retarget';
      d.save.disabled=mode()!=='unlink' && (other.disabled||!other.value);
    };
  }
  if (!warning.querySelector('[name=mode]')) warning.append(tip('请先处理以上引用，再来删除。'));
  return {warning,read:()=>({ref_mode:mode(),retarget_id:other.value})};
}
function remove(c) {
  const d=dialog(c,'删除'+labels[c.x.kind],'delete_object','确认删除',true);
  const info=impact(c,c.x,d,true);
  d.pane.append(info.warning);
  d.open(()=>({unit:c.x.key,...info.read()}));
}

function replace(c,siblings) {
  const {x}=c,merge=!!siblings, d=dialog(c,merge?'合并代表题':'替换代表题',
    merge?'merge_questions':'replace_question',merge?'确认合并':'确认替换',true);
  const drop=merge && list('drop',siblings.map(o=>[o.key,o.p.title]),siblings[0].key);
  const name=input('title',x.p.title.slice(x.id.length).trim()), stem=area('stem',content(x));
  const answer=area('answer',content(c.byKey(x.answer_key)),'可以暂时留空');
  const source=input('source',merge && x.source_meta ? x.source_meta.id+'@'+x.source_meta.version : '','可选，如 demo-7@1');
  const left=h('section',{},field('题名',name),field('题干',stem),field('本题解答',answer));
  const right=h('section'), audit=h('div');
  const links=h('details',{},h('summary',{},'方法、题源与归属'),field('题源',source),h('b',{},'引用的通用方法'));
  const methods=choices(c,links,'method',x.method_refs);
  let related;
  if (x.kind==='synthesis') {
    links.append(h('b',{},'主知识点 '+x.primary_point+' · 关联知识点'));
    related=choices(c,links,'point',x.related_points,x.primary_point);
  }
  let info;
  function warn() {
    const old=merge ? c.byKey(drop.value) : x;
    info=impact(c,old,d,false);
    audit.replaceChildren(info.warning);
    if (merge) audit.append(h('details',{},h('summary',{},'查看要并入的题干和解答'),
      h('pre',{},[content(old),content(c.byKey(old.answer_key))].join('\n\n'))));
  }
  if (merge) {
    d.pane.append(field('保留 '+x.id+'，将下面的题并入。请在左侧整理合并后的内容',drop));
    drop.onchange=warn;
  }
  warn();
  right.append(audit,links);
  d.pane.append(h('div.m-grid',{},left,right));
  d.open(()=>({
    ...(merge?{keep:x.key,drop:drop.value,drop_base:c.byKey(drop.value).p.hash}:{unit:x.key}),
    title:name.value,stem:stem.value,answer:answer.value,source:source.value,
    method_ids:methods(),...(related?{related_points:related()}:{}),...info.read()
  }));
}

function more(button,key) {
  const c=snapshot(key);
  if (!c) return;
  const {x}=c,{item}=ui;
  const siblings=c.group(x.kind).filter(o=>o.parent_id===x.parent_id && o!==x);
  const opts=questions.includes(x.kind)?[
    item('提炼通用方法',()=>extract(key)),
    item('复用已有方法',()=>reuse(c)),
    item('替换代表题',()=>replace(c)),
    siblings.length && item('合并代表题',()=>replace(c,siblings))
  ]:[item('编辑',()=>compare(key))];
  opts.push(item(questions.includes(x.kind)?'删除这一题':'删除'+labels[x.kind],()=>remove(c)));
  ui.menu(button,opts);
}

export function toolsFor(key,o) {
  if (!o?.valid || !editable.includes(o.kind)) return [];
  return [btn('编辑',()=>compare(key),'bare e m-edit'),
    !['answer','attempt'].includes(o.kind) && btn('⋯',e=>more(e.currentTarget,key),'bare e m-more',
      {'aria-label':'维护'+labels[o.kind],'aria-haspopup':'menu'})].filter(Boolean);
}
export function localActions(sel) {
  const v=S.doc.structure,o=v.by_key[sel.unit];
  if (!v.valid || !o?.valid || !editable.includes(o.kind) || sel.more || sel.s===undefined) return [];
  const raw=S.doc.parts.find(p=>p.key===sel.unit).raw;
  const [a,z]=bounds({p:{raw},...o});
  if (sel.s<a || sel.e>z) return [];
  const stamp=S.doc.stamp;
  const fresh=fn=>()=>stamp===S.doc?.stamp ? fn() : toast('原文已经更新，请重新选择');
  return [btn('局部编辑',fresh(()=>compare(sel.unit,sel))),o.kind==='answer' &&
    btn('提炼方法',fresh(()=>extract(v.by_id[o.parent_id],sel)))].filter(Boolean);
}

export function initMaintain({on,clean},actions) {
  ui=actions;
  on(window,'popstate',()=>active?.forget());
  clean(()=>active?.forget());
}
