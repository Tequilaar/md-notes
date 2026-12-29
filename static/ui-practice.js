/* 练习用的目录。统计直接用服务的结果，不从过滤后的表格或展开的节点数。 */
import { S, R, h, btn, toc, slim, toast } from './ui-base.js';
import { run } from './ui-session.js';
import { draw, jump, goto, showToc } from './ui-reader.js';
import { mask, maskedPage } from './ui-mask.js';
import { pages, firstPage, setPage, nearest, blockButton, regionButton } from './ui-blocks.js';

const palette = ['#02FF00','#FFFF00','#FFD500','#FFAB00','#FF8001','#FF5600','#FF0000','#AA0100','#550000'];
const label = {closed_book:'闭卷',open_sheet:'查表'};
const symbol = {correct:'✓', wrong:'×', assisted:'◐', pending:'…'};
const outcome = {correct:'独立做对', wrong:'独立出错', assisted:'提示后完成', pending:'待核实'};

export function resetPractice(d) {
  S.study = { mode:'closed_book', stripes:false, overview:false, expanded:new Set(), page:firstPage(d), full:null };
  if (d.structure) S.folds = {};
  S.masked = false;
  try {
    const saved = JSON.parse(sessionStorage['blind:'+d.id] || 'null');
    if (saved && saved.round === d.practice?.round_id) {
      S.masked = true;
      S.study.question = saved.key;
      S.study.page = saved.page || '';
    }
  } catch { /* 没有上次的作答 */ }
  toc.classList.remove('study-toc');
  S.tocSig = '';
  document.body.classList.toggle('practice', !!d.practice);
  document.body.classList.toggle('blind', S.masked);
}

function stats() {
  const d = S.doc.practice;
  return d.topics.find(x => x.key === S.study.page) || d;
}

function setting(fn) {
  const previous = toc.scrollTop;
  fn();
  renderDirectory();
  toc.scrollTop = previous;
}
function toggle(values, current, on, attr) {
  return h('div.study-switch', {role:'group', 'aria-label':attr}, Object.entries(values).map(([v, name]) =>
    btn(name, () => setting(() => on(v)), v === current ? 'selected' : '', {'aria-pressed':String(v === current)})));
}
function header(zone) {
  const t = S.study, d = S.doc.practice, summary = stats(), c = summary.counts[t.mode];
  const scope = zone?.title || (!summary.key ? '全文' : S.masked ? '本题型' : summary.title);
  const panel = h('div.study-controls', {},
    h('div.study-title', {}, h('strong',{}, d.closed ? '二轮已封存' : '二轮练习'),
      btn(S.masked ? (S.doc.structure ? '退出闭卷' : '揭开') : '闭卷遮挡', mask, 'mask-toggle')),
    toggle({practice:'练习',overview:'统计总览'}, t.overview ? 'overview' : 'practice',
      v => { t.stripes = t.overview = v === 'overview'; }, '练习视图'),
    h('div.study-pair', {},
      toggle(label,t.mode, v => { t.mode = v; }, '作答条件'),
      toggle({thin:'细条',stripes:'条纹'}, t.stripes ? 'stripes' : 'thin', v => { t.stripes = v === 'stripes'; },'色条样式')),
    h('div.legend',{},'颜色看全轮错分 · 数字看'+label[t.mode]+'出错率'),
    h('div.scope',{}, h('span',{},scope), !S.masked && d.topics.length > 0 && btn(t.page ? '回全文' : '按题型', () => {
      setPage(t.page ? '' : nearest().key);
    }, 'switch-page')));
  if (t.overview && !zone) {
    panel.append(h('section.study-summary', {},
      h('strong',{}, `错分 ${summary.score} · 关联小问 ${summary.affected}`),
      h('div', {}, `已核对 ${c.checked || 0}/${summary.size} 个知识点`),
      h('div',{}, `独立零错 ${c.clean||0} · 出过错 ${c.errors||0}`),
      h('div',{}, `仅提示 ${c.assisted||0} · 待核 ${c.pending||0} · 未练 ${c.empty||0}`),
      h('small',{},'只计已核对的独立作答。批注不计分。')));
  }
  if (d.issues.length) panel.append(h('p.err',{}, S.masked ? '有记录待核对' : d.issues.join('。')));
  return panel;
}
function causeLine(c, index) {
  const part = c.parts.length ? ' · '+c.parts.join('、') : '';
  const row = h('div', {}, (c.reason || '独立错误 '+(index+1))+part);
  if (!c.comment_id) return row;
  const note = S.doc.comments.find(x => x.id === c.comment_id);
  if (!note || note.deleted_root) row.append(h('small',{},'关联批注已删除或未找到'));
  else {
    const text = note.text.replace(/!\[[^\]]*\]\([^)]+\)/g, '［图片］').trim();
    row.append(btn('批注 · '+([...text].slice(0,30).join('') || '查看原批注'), () => {
      if (S.masked) return;
      if (note.status === 'resolved' && !S.done) { S.done = true; draw(); }
      goto(note.id);
      if (slim.matches) showToc(false,true);
    }, 'note-link'));
  }
  return row;
}

function detail(u, id, muted) {
  const b = u[S.study.mode];
  const other = S.study.mode === 'closed_book' ? 'open_sheet' : 'closed_book';
  const alt = u[other];
  const info = h('section.score-detail',{id, role:'region','aria-label':'作答详情'},
    !muted && h('strong',{},u.title),
    h('div',{},`${label[S.study.mode]}核对 ${b.total} 次 · 出错 ${b.wrong} 次`),
    h('div',{},`提示 ${b.assisted} 次 · 待核实 ${b.pending} 次`),
    h('div.trail',{}, '近五次（最右最新）',
      h('span',{}, b.recent.map(x => h('b',{title:outcome[x]}, symbol[x])), !b.recent.length && '暂无')),
    h('div',{},`全轮 ${u.score} 分 · 闭卷 ${u.closed_book.points} · 查表 ${u.open_sheet.points}`),
    h('div',{}, label[other]+'出错率 '+(alt.total ? `${alt.percent}%（${alt.wrong}/${alt.total}）` : '—')),
    h('small',{},'提示与待核实不计入分母'));
  if (!muted && u.records.length) {
    const records = h('details',{}, h('summary',{}, '查看全部 '+u.records.length+' 次'));
    records.append(h('small',{},'最新的在上面'));
    const repeat = new Map();
    for (const r of [...u.records].reverse()) {
      records.append(h('div.fact',{},h('b',{},r.source.id+' · '+label[r.mode]),h('div',{},outcome[r.result]+' · '+r.causes.length+' 分'),
        h('small',{},new Date(r.at).toLocaleString()),
        ...r.causes.map(causeLine)));
      for (const c of r.causes) if (c.reason) repeat.set(c.reason,(repeat.get(c.reason)||0)+1);
    }
    for (const [name,n] of repeat) if (n>1) info.append(h('div',{},name+' × '+n));
    info.append(records);
  }
  return info;
}

function scoreButton(key, u, index, info) {
  const b = u[S.study.mode], text = b.percent === null ? '—' : b.percent+'%';
  const state = b.total ? text : b.assisted ? '仅提示' : b.pending ? '待核实' : '无独立作答';
  const neutral = !b.total && u.score === 0;
  const color = neutral ? '#96999f' : palette[Math.min(u.score,palette.length-1)];
  const name = S.masked ? '知识点 '+index : u.title;
  const meaning = `${name}，${label[S.study.mode]}出错率 ${state}，全轮 ${u.score} 分`;
  const expanded = S.study.expanded;
  const button = btn('', () => {
    info.hidden = !info.hidden;
    if (info.hidden) expanded.delete(key); else expanded.add(key);
    update();
  }, 'score' + (neutral ? ' neutral' : '') + (neutral && b.assisted ? ' guided' : ''),
  {'aria-controls':info.id, title:meaning});
  function update() {
    button.setAttribute('aria-expanded', String(!info.hidden));
    button.setAttribute('aria-label',(info.hidden ? '展开' : '收起')+meaning);
  }
  info.hidden = !expanded.has(key);
  update();
  button.style.setProperty('--tone', color);
  button.append(h('i.tone', {'aria-hidden':'true'}), h('span.ratio',{},text));
  return button;
}

export function renderDirectory() {
  const {parts, practice:d, sheet, structure} = S.doc, t = S.study;
  if (!d && !t.page && !structure) return;
  const first = !toc.classList.contains('study-toc');
  const top = toc.scrollTop;
  const was = document.activeElement;
  const identify = el => el.studyKey || (el.closest('.study-controls') ?
    [el.closest('[role=group]')?.getAttribute('aria-label'), el.textContent].join('/') : null);
  const focus = toc.contains(was) ? identify(was) : null;
  toc.classList.add('study-toc');
  toc.classList.toggle('stripes',t.stripes);
  const list = pages(S.doc);
  const zones = R.regions(structure);
  const scope = !S.split && [...list,...zones].find(x => x.key === t.page) || {};
  const items = d ? [header(zones.find(x=>x.key===t.page))] : [h('div.block-caption',{},t.page ? '按题型阅读' : '全文目录',
    t.page && btn('回全文',()=>setPage(''),'switch-page'))];
  const included = new Set(scope.keys || []);
  const blocks = new Map(list.map(x=>[x.key,x]));
  const archived = new Set(d?.archived || []);
  const groups = new Map((S.doc.counts?.groups || []).map(x => [x.key, x.items['待定']]));
  const headings = new Set(R.toc(parts,sheet,structure).map(x => x.p.key));
  const special = new Set(zones.flatMap(r => r.keys));
  const extras = [];
  let n = 0;
  for (const [i,p] of parts.entries()) {
    if ((structure || scope.key) && !S.masked && blocks.has(p.key)) {
      items.push(blockButton(blocks.get(p.key)));
      if (!d || !Object.hasOwn(d.units,p.key)) continue;
    }
    if (S.split && structure?.by_key[p.key]?.kind!=='point') continue;
    if (scope.key && !included.has(p.key)) continue;
    const u = d && !archived.has(p.key) && Object.hasOwn(d.units,p.key) && d.units[p.key];
    const role = S.readRoles?.get(p.key);
    const question = !S.masked && (scope.key || structure) && role?.card === 'question';
    if (!question && (R.isEx(p) || (!u && (S.masked || !headings.has(p.key) || (R.isKind(p) && (scope.key || p.title === '题目')))))) continue;
    const title = S.masked ? '知识点 '+(++n) : R.readingName(p,S.readRoles);
    const nm = R.tocName(p);
    const line = h('div.study-line',{style:'--indent:'+([8,14,18,22][Math.min(3,Math.max(0,p.level-2))])+'px'});
    const go = btn('', () => {
      if (S.masked) return;
      jump(p.key);
      if (slim.matches) showToc(false,true);
    },'study-go',{'data-go': S.masked ? null : p.key, title, 'aria-label':S.masked ? title : '跳转到'+title, disabled:S.masked});
    if (S.masked) go.textContent = title;
    else {
      const code = role?.kind === 'point' ? role.id : role?.badge || p.id || nm.code;
      if (code) go.append(h('b',{},code));
      if (!role?.badge || p.id !== p.title) go.append(h('span',{html:R.line(nm.text,S.id)}));
    }
    go.studyKey = 'go:'+p.key;
    line.append(go);
    if (u) {
      const display = role?.badge ? {...u,title} : u;
      const info = detail(display,'stats-'+i,S.masked);
      const score = scoreButton(p.key,display,n,info);
      score.studyKey = 'score:'+p.key;
      line.append(score);
      items.push(line,info);
    } else {
      line.classList.add('group');
      if (groups.get(p.key)) go.dataset.n = groups.get(p.key);
      (special.has(p.key) ? extras : items).push(line);
    }
  }
  if (zones.length && !S.masked) {
    items.push(h('div.region-links',{},h('span',{},'专门区域'),zones.map(regionButton)),...extras);
  }
  if (d?.detached.length && !S.masked && scope.key) {
    items.push(btn('全文另有 '+d.detached.length+' 项原知识点已变化，回全文查看', () => {
      setPage('');
      const list = toc.querySelector('.detached');
      if (list) { list.open = true; list.scrollIntoView({block:'nearest'}); }
    },'switch-page detached-link'));
  }
  if (d?.detached.length && !S.masked && !scope.key) {
    const unlinked = h('details.freeze.detached',{}, h('summary',{},'原知识点已变化 · '+d.detached.length+' 项'),
      h('p',{},'仍计入全轮错分。核对原题后可用更正记录关联到现在的知识点。'));
    for (const [i,u] of d.detached.entries()) unlinked.append(detail(u,'old-stats-'+i,false));
    items.push(unlinked);
  }
  if (d?.closed && !t.page && !S.masked) {
    const gone = Object.entries(d.units).filter(([k]) => archived.has(k));
    if (gone.length) {
      const archive = h('details.freeze',{}, h('summary',{},'仅在封存中 · '+gone.length+' 个知识点'),
        h('p',{},'以下条目不在当前正文中，仍计入全轮。'));
      for (const [i,[,u]] of gone.entries()) {
        const sample = u[t.mode];
        const rate = sample.total ? sample.percent+'%' : '—';
        archive.append(h('details',{}, h('summary',{},u.title+' · '+u.score+' 分 · '+rate),
          detail(u,'archive-stats-'+i,false)));
      }
      items.push(archive);
    }
  }
  if (d && !S.masked && t.overview && !d.closed && !t.page) {
    items.push(h('details.freeze',{},h('summary',{},'封存二轮'),
      h('p',{},'确认已核对全文共 '+d.included_ids.length+' 条作答与更正。封存后不能再记分或改判。'),
      btn('确认封存', () => run('/api/practice/close',{included_ids:d.included_ids}), 'bare')));
  }
  toc.replaceChildren(...items);
  toc.dataset.n = Math.max(2,items.length);
  if (first) showToc(!slim.matches && localStorage.toc !== '0',true);
  toc.scrollTop = top;
  if (focus) [...toc.querySelectorAll('button')].find(el => identify(el) === focus)?.focus({preventScroll:true});
}

export function practiceMenu(d, item) {
  if (!d.practice) return item('启用二轮练习', () =>
    run('/api/practice/start',{}, () => { showToc(true,true); toast('二轮已开启，点目录中的百分比查看记录'); }),
    '记录作答，分别看闭卷与查表');
  return item('二轮练习与统计', () => showToc(true), '在目录切换条件与题型');
}
