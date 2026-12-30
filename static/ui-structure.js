/* 只读引用。沿用文内链接和批注选区的现有入口，不另建题目或段落。 */
import { h, btn, R, S } from './ui-base.js';

export const wholeLabel = unit => S.readRoles.get(unit)?.card ? '批注整卡' : '批注整段';

export function shortIssues(ids) {
  if (!ids?.length) return '';
  return '问题 '+ids.slice(0,3).join('、')+(ids.length>3 ? ' 等' : '');
}

export function warning(doc, issues, copy, expanded) {
  const {snapshot} = doc.structure;
  const lines = issues.map(x => [
    '问题 '+x.issue_id, x.code, x.affected_ids.join('、') || '整份文稿',
    '第 '+x.line+' 行', '['+x.range.join(',')+')', x.message
  ].join(' · '));
  const version = '文稿快照 '+snapshot+' · 位置按字符计，从 0 开始，不含结束位置';
  const list = [doc.path,version,...lines].join('\n');
  return h('div.read-warning',{},
    h('strong',{},'有 '+issues.length+' 处结构问题待 AI 核对'),
    h('span',{},shortIssues(issues.map(x=>x.issue_id))),
    h('details',{open:expanded,'data-snapshot':snapshot},
      h('summary',{},'查看排查详情'), h('small',{},version),
      h('div.issue-lines',{},lines.map(line=>h('div',{},line))),
      btn('复制排查清单',()=>copy(list),'',{title:'含本机文件路径，仅复制到剪贴板'})));
}

export function references(view, obj) {
  if (!obj?.valid) return [];
  const links = [];
  const add = (name, id) => {
    if (id) links.push([name,id,view.by_id[id] ? id : null]);
  };
  if (obj.kind === 'point' || obj.kind === 'method') {
    for (const edge of view.ref_by[obj.id] || []) {
      const label = {primary:'综合题 · 主知识点', related:'综合题 · 关联', method:'用于'}[edge.kind];
      if (label) add(label,edge.from_id);
    }
  }
  const q = obj.kind === 'answer' ? view.by_key[view.by_id[obj.parent_id]] : obj;
  if (obj.meta_range && q?.valid && (obj.kind === 'answer' || !q.answer_key)) {
    if (q.kind === 'synthesis') {
      add('主知识点',q.primary_point);
      for (const id of q.related_points) add('关联',id);
    }
    for (const id of q.method_refs || []) add('方法',id);
    // 题源是代号，不是路径。只在本稿内回到记录它的原题。
    if (q.source_meta) links.push(['题源',q.source_meta.id+'@'+q.source_meta.version,q.id,'回到此题题干']);
  }
  return links;
}

export function linkRow(links) {
  return h('div.read-links.no',{}, links.map(([name,id,target,title]) =>
    h(target ? 'a' : 'span',target ? {'data-href':'#'+target,'data-ref':target,role:'link',tabIndex:0,title} : {},
      h('small',{},name),h('b',{},id))));
}

export function referenceInfo(view,id) {
  const refs=view.ref_by[id] || [];
  return {label:'被 '+refs.length+' 处引用', sources:refs.map(e=>e.from_id)};
}

// 只在原文标题的提示及现有删除建议的核对区补说明，不另开删除入口。
export function referenceHints(nodes) {
  const view=S.doc.structure;
  if (view?.schema!=='v2') return;
  for (const [k,n] of nodes) {
    const obj=view.by_key[k];
    if (!obj?.valid || !['entry','method'].includes(obj.kind)) continue;
    const info=referenceInfo(view,obj.id);
    n.hd.querySelector('h3,h5').title=[info.label,...info.sources].join('\n');
  }
}

function deletionHints(cards) {
  const view=S.doc.structure;
  for (const c of cards.values()) {
    if (c.kind!=='sug' || c.data.kind!=='delete') continue;
    const obj=view.by_key[c.unit], box=c.el.querySelector('details.compare');
    if (!box) continue;
    const tip=box.querySelector('.ref-count') || h('div.ref-count');
    if (!obj?.valid) { tip.remove(); continue; }
    const info=referenceInfo(view,obj.id);
    if (tip.textContent===info.label && tip.title===info.sources.join('\n')) continue;
    tip.textContent=info.label;
    tip.title=info.sources.join('\n');
    box.querySelector('summary').after(tip);
  }
}

// 共享方法保留独立折叠状态。收起所属点时把原节点留在卡片底部，
// 展开时按占位放回原位置，包括两道题之间的方法。不会复制正文或锚点。
export function pinMethods(n, closed) {
  if (!closed) {
    for (const [el,slot] of n.pinned || []) slot.replaceWith(el);
    n.pinned = null;
  } else if (!n.pinned) {
    n.pinned = [];
    for (const el of n.kids.querySelectorAll(':scope > [data-kind="method"]')) {
      const slot = document.createComment('method');
      n.pinned.push([el,slot]);
      el.replaceWith(slot);
      n.el.append(el);
    }
  }
}

// 一段原文，一个段键。题内只渲染正文，审批、建议和编辑始终留在原位。
function embed(question, part, obj, original, {layout, compose, cardTitle, media}) {
  const title = part.title.slice(obj.id.length).trim();
  const raw = R.part(part.raw,{level:part.level, f:S.id, refs:S.refs, object:obj});
  const name = h('span.method-name',{html:raw.head});
  cardTitle(name,part,{card:'method',kind:'method',id:obj.id});
  name.querySelector('.unit-id')?.remove();
  const pair = JSON.stringify([question,part.key]);
  const closed = S.study.closedMethods ??= new Set();
  const bd = h('div.bd',{html:raw.body});
  const front = obj.method_refs.map(id=>['前置解法',id,S.doc.structure.by_id[id] ? id : null]);
  const inn = h('div.method-text',{hidden:closed.has(pair)},bd,front.length ? linkRow(front) : null);
  const cnt = h('span.no.method-count');
  const toggle = btn('',()=>{
    inn.hidden = !inn.hidden;
    if (inn.hidden) closed.add(pair); else closed.delete(pair);
    toggle.setAttribute('aria-expanded',String(!inn.hidden));
    layout();
  },'fold method-toggle no',{'aria-label':'通用解法 · '+title,'aria-expanded':String(!inn.hidden)});
  const hd = h('div.method-head',{},toggle,h('strong',{},h('span.no',{},'通用解法 · '),name),cnt,
    h('a.no',{'data-href':'#'+obj.id,'data-original':true,role:'link',tabIndex:0},'跳原方法'),
    btn(wholeLabel(part.key),()=>compose({unit:part.key}),'bare no'));
  const activate = () => {
    if (original.focusedHost !== el) {
      original.focusedHost = el;
      layout();
    }
  };
  const el = h('section.method-embed',{'data-embed-unit':part.key,'data-embed-for':question,
    onpointerdown:activate,onfocusin:activate},hd,inn);
  media(bd);
  return {el,hd,bd,inn,cnt};
}

export function methods(nodes, actions) {
  const {structure:view,parts,suggestions,pending} = S.doc;
  const byKey = new Map(parts.map(p=>[p.key,p]));
  const review = new Set(pending.map(p=>p.key));
  for (const s of suggestions) if (s.state === 'open') review.add(s.pos?.unit ?? s.unit);
  for (const n of nodes.values()) n.hosts = [];
  for (const {key,locked} of parts) {
    const node = nodes.get(key), obj = view?.by_key[key];
    const refs = !locked && obj?.valid && ['single','synthesis'].includes(obj.kind) && view.by_id[obj.id]===key
      ? obj.method_refs.map(id=>view.by_id[id]).filter(k=>k && view.by_key[k]?.kind==='method' &&
          view.by_key[k].valid && !byKey.get(k)?.locked && nodes.has(k)) : [];
    if (!refs.length && !node.embeds?.length) continue;
    // 仅批注、统计等变化时保留同一个选区和折叠按钮。
    const sig = JSON.stringify([view?.snapshot,refs,refs.map(k=>view.by_key[k].method_refs.map(id=>view.by_id[id]))]);
    if (node.embedSig !== sig) {
      for (const slot of node.embeds || []) slot.el.remove();
      node.embeds = refs.map(k=>embed(key,byKey.get(k),view.by_key[k],nodes.get(k),actions));
      node.kids.before(...node.embeds.map(x=>x.el));
      node.embedSig = sig;
    }
    node.embeds.forEach((host,i)=>nodes.get(refs[i]).hosts.push(host));
  }
  for (const [k,n] of nodes) {
    const shared = n.hosts.length>0;
    if (!shared && !n.stored && n.el.dataset.kind!=='method') continue;
    if (!n.hosts.some(x=>x.el===n.focusedHost)) n.focusedHost = null;
    if (shared !== !!n.stored) delete S.folds[k];
    n.el.classList.toggle('method-store',shared);
    n.stored = shared;
    const badge = n.hd.querySelector('.unit-type');
    if (badge && n.el.dataset.kind==='method') badge.textContent = shared ? '共享方法原文' : '方法';
    if (review.has(k) || !view?.by_key[k]?.valid) {
      S.folds[k] = false;
      for (let a=n.el.parentElement?.closest('.pt'); a; a=a.parentElement?.closest('.pt')) S.folds[a.dataset.k]=false;
    }
  }
}

export const hostFor = el => el.closest('[data-embed-unit],.pt');
export const unitFor = host => host.dataset.embedUnit ?? host.dataset.k;

export function visibleHosts(n) {
  if (!n.hosts?.length) return [n];
  const visible = [n,...n.hosts].filter(x=>!x.inn.closest('[hidden],.off,.topic-out'));
  const i = visible.findIndex(x=>x.el===n.focusedHost);
  if (i>0) visible.unshift(...visible.splice(i,1));
  return visible;
}

export function hostCounts(nodes, cards) {
  deletionHints(cards);
  const counts = new Map();
  for (const c of cards.values()) {
    if (['com','new'].includes(c.kind) && c.data.status!=='resolved' && nodes.get(c.unit)?.hosts?.length)
      counts.set(c.unit,(counts.get(c.unit)||0)+1);
  }
  for (const [k,n] of nodes) {
    if (!n.hosts?.length) continue;
    const label = counts.has(k) ? '批注 '+counts.get(k) : '';
    for (const host of n.hosts) host.cnt.textContent = host.inn.hidden ? label : '';
    if (n.inn.hidden && label && !n.cnt.textContent) n.cnt.textContent = label;
  }
}
