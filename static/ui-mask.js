/* 遮挡只防提前看见解答。原始资料始终归用户所有。只投影能切出题干的题目。 */
import { S, R, h, btn, $, toc, bar, notice, docEl, stage, side, pop, tray, bands, wires,
         clearToasts, newId, slim } from './ui-base.js';
import { call, draft, flush, refresh } from './ui-session.js';
import { clearSearch } from './ui-review.js';
import { closeMenu } from './ui-bar.js';
import { nodes, draw, draws, here, back, jump, showToc } from './ui-reader.js';
import { closeReading } from './ui-split.js';
import { cards } from './ui-cards.js';
import { renderDirectory } from './ui-practice.js';
import { restoreImage, compose, copy } from './ui-editor.js';
import { disarm } from './ui-approval.js';
import { shortIssues } from './ui-structure.js';

// 只在检查尖括号时跳过公式和代码。用正文的解析器处理转义、等长反引号和成对的美元符。
function hasTag(plain) {
  const tag = /<!--|<[/!]?[a-z][^>]*>/i;
  if (!tag.test(plain)) return false;
  const lines = plain.split('\n');
  return R.md.parse(plain,{}).some(t => {
    if (t.type === 'math_block') return false;
    if (t.type === 'fence') {
      // Markdown 允许围栏一直延伸到文末，遮挡检查只豁免显式闭合的围栏。
      const last = lines[t.map[1]-1].trim();
      const closed = t.map[1] > t.map[0]+1 && last.startsWith(t.markup) &&
        [...last].every(c => c===t.markup[0]);
      return tag.test(t.info) || (!closed && tag.test(t.content));
    }
    const literal = c => c.type==='math' || c.type==='code_inline';
    if (t.type !== 'inline' || !t.children.some(literal)) return tag.test(t.content);
    return tag.test(t.children.map(c => literal(c) ? ' ' : c.content).join(''));
  });
}

// 关键词和链接始终检查未经公式、代码清洗的内容。
function ambiguous(body) {
  const plain = body.replace(/!\[[^\]\n]*\]\(images\/[^)\s]+\)/g,'');
  return /(?:答案|解法|解答|提示|思路|解析|我的做法|\b(?:lösung|solution|answer|hint))[\s*_]*(?:[:：]|是|如下|is\b|ist\b)/i.test(body) ||
    /(?:^|\n)[\s>*_-]*(?:答案|解法|解答|提示|思路|解析|我的做法|lösung|solution|answer|hint)[ \t]*[.。]/i.test(body) ||
    /(?:^|\n)[\s>*_-]*(?:答案|解法|解答|提示|思路|解析|我的做法|lösung|solution|answer|hint)(?:[\s*_]*$|[\s*_]*\n)/i.test(body) ||
    body.includes('我的做法') || /!\[|\]\(/.test(plain) || hasTag(plain);
}
function mentionsRelation(text, q) {
  const ids = [q.primary_point, ...q.related_points, ...q.method_refs];
  if (q.source_meta) ids.push(q.source_meta.id+'@'+q.source_meta.version);
  return /主知识点|(?:关联|方法|题源)[\s*_]*[:：]/.test(text) || ids.some(id => id && text.includes(id));
}
function projected(parts, view, scope) {
  if (view.schema !== 'v2') return [];
  const source = new Map(parts.map(p => [p.key,p]));
  const list = [];
  const usable = (key,kind,q) => {
    if (key === null) return true;
    const child = view.by_key[key];
    return source.has(key) && !source.get(key).locked && child?.valid &&
      child.kind === kind && child.parent_id === q.id;
  };
  for (const p of parts) {
    const q = view.by_key[p.key];
    if (!q || !['single','synthesis'].includes(q.kind) || (scope && !scope.has(p.key))) continue;
    const range = R.readSpan(p.raw,q,q.prompt_range);
    const ok = range && q.mask_candidate === true && q.valid && !p.locked && view.by_id[q.id] === p.key &&
      usable(q.answer_key,'answer',q) && usable(q.attempt_key,'attempt',q) &&
      p.raw.includes('\n') && range[0] > p.raw.indexOf('\n') &&
      (!q.meta_range || q.prompt_range[1] <= q.meta_range[0]);
    const stem = ok && p.raw.slice(...range).trim();
    const body = stem && !ambiguous(stem) && !mentionsRelation(stem,q) ? stem : '';
    list.push({key:p.key,n:list.length+1,body,answer:body ? q.answer_key : null, issues:q.issue_ids});
  }
  return list;
}
function prompts(full = false) {
  const {parts,practice} = S.doc;
  const scope = !full && S.study.page;
  const view = S.doc.structure;
  const group = scope && (practice?.topics.find(x=>x.key===scope) ||
    R.regions(view).find(x => x.key === scope));
  const keys = scope && new Set(group?.keys || []);
  if (view) return projected(parts,view,keys);
  const list = [];
  for (const [i,p] of parts.entries()) {
    if (!R.isEx(p) || (keys && !keys.has(p.key))) continue;
    const body = p.raw.includes('\n') ? p.raw.slice(p.raw.indexOf('\n')+1).trim() : '';
    let answer;
    for (let j=i+1; j<parts.length && parts[j].level>p.level; j++) {
      if (R.isEx(parts[j])) break;
      if (R.hidesAnswer(parts[j])) { answer = parts[j].key; break; }
    }
    const safe = !p.locked && answer && !ambiguous(body);
    list.push({key:p.key, answer, n:list.length+1, body:safe ? body : ''});
  }
  return list;
}
function remember() {
  try {
    const k = 'blind:'+S.id;
    if (S.masked) sessionStorage[k] = JSON.stringify({key:S.study.question, round:S.doc.practice?.round_id, page:S.study.page});
    else sessionStorage.removeItem(k);
  } catch { /* 当前窗口仍保持遮挡 */ }
}
function clearPage() {
  S.study?.note?.close();
  closeMenu();
  clearSearch();
  clearToasts();
  disarm();
  getSelection().removeAllRanges();
  S.active = S.sel = S.tray = S.move = S.hold = S.stay = S.go = S.back = null;
  S.hl = [];
  S.shape = S.tocSig = '';
  S.rv.on = false;
  S.rv.sig = '';
  document.documentElement.classList.remove('rv');
  for (const el of [pop,tray,$('#rv')]) { el.hidden = true; el.replaceChildren(); }
  for (const el of [bar,notice,docEl,side,wires,bands,toc]) el.replaceChildren();
  cards.clear();
  nodes.clear();
  stage.style.minHeight = '';
}
function writeKey(q) {
  const round = S.doc.practice?.round_id || 'archived';
  return 'study:'+round+':'+encodeURIComponent(q.key);
}
function inputKey(q) {
  const root = writeKey(q);
  return root+':'+(S.drafts[root]?.attempt || 'first')+':answer';
}
async function leave(fn) {
  const d = S.id, generation = S.study, origin = S.study.question;
  const current = () => d === S.id && S.masked && generation === S.study && origin === S.study.question;
  if (S.ime) {
    document.addEventListener('compositionend', () => setTimeout(() => { if (current()) leave(fn); }, 40), {once:true});
    return;
  }
  generation.note?.close();
  const msg = $('#mask-status'), field = $('#answer');
  if (field && field.dataset.local === 'no') {
    const k = field.writeKey, revision = S.drafts[k];
    try {
      await call('/api/drafts', {f:d, set:{[k]:{t:S.tick,v:revision}}});
      if (!current() || revision !== S.drafts[k]) return;
    } catch {
      msg.textContent = '草稿没有存好，请先留在这里。';
      field.focus();
      return;
    }
  } else flush();
  if (current()) await fn();
}
export function mask() {
  if (S.masked) return leave(async () => {
    const id = S.id, start = S.study, asked = S.study.question, attempt = $('#answer')?.writeKey;
    const fresh = await refresh();
    if (!fresh) { if ($('#mask-status')) $('#mask-status').textContent = '暂时无法刷新，请重试。'; return; }
    if (id !== S.id || !S.masked || start !== S.study || asked !== S.study.question ||
        attempt !== $('#answer')?.writeKey || S.ime || document.activeElement?.id === 'answer') return;
    const {question,position} = S.study;
    const entry = prompts().find(q => q.key === question);
    S.study.review = entry && {question, answer:entry.answer, attempt};
    S.masked = false;
    remember();
    clearPage();
    document.body.classList.remove('blind');
    document.title = S.doc.name;
    draw();
    if (entry && nodes.has(question)) jump(entry.answer || question);
    else back(position);
    restoreImage(S.study.pendingImage);
    delete S.study.pendingImage;
  });
  if (S.ime || !S.doc?.practice) return;
  closeReading();
  S.study.position = here();
  S.masked = true;
  const all = prompts();
  const match = all.find(x => x.key === S.study.question) || all[0];
  S.study.safeQuery = '';
  S.study.question = match?.key || '';
  S.study.empty = !match && !!S.study.page;
  maskedPage();
  scrollTo(0,0);
}

function choose(q) {
  return leave(() => {
    S.study.question = q.key;
    S.study.empty = false;
    maskedPage();
    scrollTo(0,0);
  });
}

function updateMatches(field, all, current) {
  const q = field.value.trim().toLowerCase();
  const matches = all.filter(x => x.body && (!q || x.body.toLowerCase().includes(q)));
  const box = $('#safe-hits');
  box.replaceChildren(...matches.map(x => btn('第 '+x.n+' 题', () => choose(x), x === current ? 'current' : '')));
  if (!matches.length) box.textContent = '没有匹配的题干';
}

// 每次打开独立留图面板。文件先在本页预览，点保存才上传。关闭后即使回到原题也不复用。
function notePanel(q, box, picture) {
  const state = S.study, f = S.id, key = q.key, version = S.doc.structure.snapshot;
  const status = $('#mask-status');
  if (state.note) return state.note.focus();
  const current = () => S.id===f && S.masked && S.study===state && state.question===key &&
    state.note===token && panel.isConnected && S.doc?.structure?.snapshot===version;
  let file, path, busy=false, request;
  const preview = h('div.note-preview');
  const caption = h('p',{},picture ? '在这里粘贴或拖入作答图，也可以选图。' : '只记到这道题的批注里。');
  const text = h('textarea',{rows:2,placeholder:picture ? '补一句自己的想法（可选）' : '写下想法，也可以贴图',
    'aria-label':'本题批注',onkeydown:e=>{
      if (e.isComposing || S.ime || e.keyCode===229) return;
      if (e.key==='Escape' && !cancel.disabled) close();
      if (e.key==='Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); save(); }
    }});
  const input = h('input',{hidden:true,type:'file',accept:'image/*',onchange:()=>select(input.files)});
  const pick = btn('选图',()=>input.click());
  const submit = btn('保存批注',save,'main');
  const cancel = btn('取消',close,'bare');
  function close() {
    if (state.note!==token) return;
    state.note=null;
    panel.remove();
    status.textContent='';
  }
  function select(files) {
    if (!current() || busy || request || !files.length) return;
    const item = files[0];
    if (files.length!==1 || !(/^image\//.test(item.type) || /\.(png|jpe?g|gif|webp|heic|heif)$/i.test(item.name))) {
      caption.textContent='一次请选择一张图片。';
      return;
    }
    file=item;
    path=null;
    input.value='';
    preview.replaceChildren();
    const reader=new FileReader();
    reader.onload=()=>{
      if (!current() || file!==item) return;
      preview.replaceChildren(h('img',{src:reader.result,alt:'本次作答图'}));
    };
    reader.readAsDataURL(item);
    caption.textContent='图片和说明会一起保存到这道题的批注里。';
    pick.textContent='换图';
  }
  async function save() {
    if (!current() || busy || S.ime) return;
    if (!file && !text.value.trim()) { caption.textContent='请贴图或写下批注。'; return; }
    busy=pick.disabled=text.disabled=submit.disabled=true;
    try {
      if (file && !path) {
        caption.textContent='正在保存图片…';
        const upload=await call('/api/image?f='+encodeURIComponent(f),file,true);
        if (!current()) return;
        path=upload.path;
      }
      // 请求发出后只允许用同一编号、同一内容重试。切题不会重定向已经发出的请求。
      request ??= {f,unit:key,id:newId(),ask:false,
        text:[text.value.trim(),path && '![]('+path+')'].filter(Boolean).join('\n\n')};
      cancel.disabled=true;
      caption.textContent='正在保存批注…';
      await call('/api/comment',request);
      if (!current()) return;
      close();
      status.textContent=path ? '已保存作答图，可回到正文查看。' : '已保存批注，可回到正文查看。';
    } catch {
      if (!current()) return;
      busy=submit.disabled=cancel.disabled=false;
      pick.disabled=text.disabled=!!request;
      caption.textContent=request ? '还不能确认已保存，可重试同一条批注。' : '图片未存好，请重试或换图。';
    }
  }
  const panel=h('section.blind-note',{
    onpaste:e=>{
      if (!e.clipboardData?.files.length) return;
      e.preventDefault(); e.stopPropagation(); select(e.clipboardData.files);
    },
    ondrop:e=>{
      if (!e.dataTransfer?.files.length) return;
      e.preventDefault(); e.stopPropagation(); select(e.dataTransfer.files);
    }
  },caption,input,preview,text,h('div.note-actions',{},pick,cancel,submit));
  const token=state.note={close,focus:()=>text.focus()};
  status.textContent='';
  box.after(panel);
  token.focus();
}

export function maskedPage() {
  const all = prompts(), t = S.study;
  const q = t.empty ? null : all.find(x => x.key === t.question) || (!t.question && all[0]);
  const prev = $('#answer');
  const count = S.doc.suggestions.length + S.doc.proposals.length + S.doc.pending.length + S.doc.external.length;
  const summary = count ? count+' 项待核对' : '';
  const shape = JSON.stringify([t.page,all,S.doc.structure?.snapshot]);
  // 后台只更新状态时，原地保留答题和搜索输入框，连同输入法、光标与选区。
  if (q && prev && prev.writeKey === inputKey(q) && shape === t.shape) {
    renderDirectory();
    $('#mask-count').textContent = summary;
    return;
  }
  if (prev && (S.ime || (document.hasFocus() && prev === document.activeElement))) {
    // 正在输入时只保留原输入框。题面若已失效，立即收回旧题面和搜索入口。
    if (S.doc.structure && shape !== t.shape) {
      $('.stem').textContent = '题目有变化，请刷新后核对。';
      $('#safe-hits').replaceChildren();
      bar.querySelector('input').disabled = true;
      bar.querySelector('.main').textContent = '退出闭卷';
      t.shape = '';
    }
    S.held = true;
    $('#mask-status').textContent = '有更新';
    return;
  }
  const findBox = bar.querySelector('input');
  const same = q && prev && prev.writeKey === inputKey(q);
  const active = same && [prev,findBox].includes(document.activeElement) && document.activeElement;
  const selection = active && [active.selectionStart,active.selectionEnd];
  const y = scrollY;
  clearPage();
  t.shape = shape;
  document.body.classList.add('blind');
  docEl.classList.toggle('reader-v2', !!S.doc.structure);
  document.title = '闭卷练习';
  bar.hidden = false;
  if (q) t.question = q.key;
  remember();
  const find = h('input',{type:'search',placeholder:'仅查题干','aria-label':'仅查题干',autocomplete:'off',
    value:t.safeQuery || '',
    oninput:e => { t.safeQuery = e.target.value; updateMatches(e.target,all,q); },
    onkeydown:e => { if (e.key==='Enter') e.preventDefault(); }});
  const exit = S.doc.structure && !q?.answer ? '退出闭卷' : '揭开并核对';
  bar.replaceChildren(btn('目录',()=> showToc(toc.hidden),'tocb'), h('b',{},'闭卷练习'), find,
    btn(exit,mask,'main'), btn('有更新',refresh,'sync',{id:'sync-state',hidden:!S.held}));
  if (S.doc.practice) renderDirectory();
  const box = h('div.blind-page',{},
    h('div.blind-meta',{}, h('span',{},'只显示题干 · 不改变作答条件'), h('span',{id:'mask-count'},summary)),
    h('nav',{id:'safe-hits','aria-label':'可见题干'}),
    h('h2',{}, q ? '第 '+q.n+' 题' : '当前范围没有可识别的题目'),
    h('p',{id:'mask-status',role:'status'}));
  docEl.append(box);
  if (!q) {
    if (S.doc.structure && !S.doc.structure.valid) box.append(h('p.stem',{},'题目结构需要核对，暂不显示题干。'));
    if (t.page && prompts(true).length) box.append(btn('查看全文题目', () => {
      t.page = ''; choose(prompts()[0]);
    }));
    updateMatches(find,all,q);
    return;
  }
  updateMatches(find,all,q);
  const reason = shortIssues(q.issues);
  const body = q.body ? h('div.stem',{html:R.one(q.body,S.id)}) :
    h('p.stem',{},S.doc.structure ? '本题已遮住，待核对'+(reason ? ' · '+reason : '') :
      '题干与解法的分界不够明确，已整题遮住。');
  const k = inputKey(q);
  const compact = !!S.doc.structure;
  const field = h('textarea',{id:'answer',value:compact ? '' : S.drafts[k]?.text || '',rows:7,placeholder:'写下这一次的思路…',
    'aria-label':'本次作答草稿', oninput:() => {
      const ok = draft(k,{text:field.value});
      field.dataset.local = ok ? 'yes' : 'no';
      $('#mask-status').textContent = ok ? '草稿已保留在本机' : '本机存储不可用，正在尝试交给服务保存';
    }});
  field.writeKey = k;
  const root = writeKey(q);
  const changeAttempt = attempt => leave(() => {
    if (field.writeKey !== inputKey(q)) return;
    draft(root,{attempt});
    if (compact) t.resumeDraft = inputKey(q);
    maskedPage();
  });
  const again = btn('重新作答',() => {
    if (!field.value.trim()) return;
    again.hidden = true;
    ask.hidden = false;
  }, 'bare');
  const ask = h('span.ask-again',{hidden:true},'保留当前草稿，另写一份？',
    btn('开始新作答',()=>changeAttempt(newId()),'main'),
    btn('取消',()=>{ ask.hidden=true; again.hidden=false; }));
  const previous = Object.keys(S.drafts).filter(id =>
    id!==k && id.startsWith(root+':') && id.endsWith(':answer') && S.drafts[id]?.text?.trim());
  const nav = h('div.blind-nav',{},
    btn('上一题',()=>choose(all[q.n-2]),'',{disabled:q.n<=1}),
    again,ask,
    btn('下一题',()=>choose(all[q.n]),'',{disabled:q.n===all.length}));
  if (t.page) nav.append(btn('查看全文题目', () => leave(() => { t.page = ''; maskedPage(); }), 'bare'));
  const drafts = h('div.answer-drafts',{},field);
  box.append(body);
  if (compact) {
    const tools = h('div.blind-tools');
    const toggle = btn('',()=>showDraft(drafts.hidden,true),'bare');
    function showDraft(open,focus) {
      drafts.hidden = !open;
      const count = previous.length + (S.drafts[k]?.text?.trim() ? 1 : 0);
      toggle.textContent=open ? '收起草稿' : count ? '找回文字草稿（'+count+' 份）' : '文字草稿';
      toggle.setAttribute('aria-expanded',String(open));
      field.value=open ? S.drafts[k]?.text || '' : '';
      if (open && focus) field.focus();
    }
    if (q.body) tools.append(btn('贴作答图',()=>notePanel(q,tools,true)),btn('加批注',()=>notePanel(q,tools,false)));
    tools.append(toggle);
    box.append(tools);
    drafts.append(again,ask);
    showDraft(t.resumeDraft===k || (same && !prev.closest('[hidden]')),false);
    t.resumeDraft=null;
    box.append(drafts,nav);
  } else box.append(field,nav);
  if (previous.length) {
    const list = h('details.previous-answers',{},h('summary',{},'本题还有 '+previous.length+' 份作答草稿'));
    for (const [i,id] of previous.entries()) {
      list.append(btn('找回第 '+(i+1)+' 份草稿',()=>changeAttempt(id.slice(root.length+1,-7)),'bare'));
    }
    (compact ? drafts : box).append(list);
  }
  if (q.body) draws(body);
  if (same) scrollTo(0,y);
  if (active) {
    const target = active === prev ? field : find;
    target.focus({preventScroll:true});
    target.setSelectionRange(...selection);
  }
}

// 对照只显示刚揭开的这一题、这一次作答。放在解答旁边，不进入原文、批注或导出。
export function compareAnswer() {
  const review = S.study?.review;
  if (!review || S.masked) return;
  const {question,answer,attempt} = review;
  const node = nodes.get(answer || question);
  const text = S.drafts[attempt]?.text;
  if (!node || !text?.trim() || !nodes.has(question) || (answer && !nodes.get(question).el.contains(node.el))) return;
  let panel = node.inn.querySelector(':scope > .my-attempt');
  if (panel) return;
  panel = h('details.my-attempt.no', {open:true}, h('summary',{},'本次作答草稿'),
    h('div.attempt-text',{},text), h('div.act',{},
      btn('复制', () => copy(text), 'bare'),
      btn('转为批注草稿', () => compose({unit:question},text), 'bare')));
  if (S.doc.structure && !answer) (node.links || node.bd).after(panel);
  else node.inn.insertBefore(panel,node.bd);
}
