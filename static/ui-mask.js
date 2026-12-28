/* 遮挡只防提前看见解答。原始资料始终归用户所有。只投影能切出题干的题目。 */
import { S, R, h, btn, $, toc, bar, notice, docEl, stage, side, pop, tray, bands, wires,
         clearToasts, newId, slim } from './ui-base.js';
import { call, draft, flush, refresh } from './ui-session.js';
import { clearSearch } from './ui-review.js';
import { closeMenu } from './ui-bar.js';
import { nodes, draw, draws, here, back, jump, showToc } from './ui-reader.js';
import { cards } from './ui-cards.js';
import { renderDirectory } from './ui-practice.js';
import { restoreImage, compose, copy } from './ui-editor.js';
import { disarm } from './ui-approval.js';

// 不把普通的英文问句、题图或代码块当成答案。混排标记、裸链接和原始 HTML 仍保守遮住。
function ambiguous(body) {
  const plain = body.replace(/!\[[^\]\n]*\]\(images\/[^)\s]+\)/g,'');
  return /(?:答案|解法|解答|提示|思路|解析|我的做法|\b(?:lösung|solution|answer|hint))[\s*_]*(?:[:：]|是|如下|is\b|ist\b)/i.test(body) ||
    /(?:^|\n)[\s>*_-]*(?:答案|解法|解答|提示|思路|解析|我的做法|lösung|solution|answer|hint)[ \t]*[.。]/i.test(body) ||
    /(?:^|\n)[\s>*_-]*(?:答案|解法|解答|提示|思路|解析|我的做法|lösung|solution|answer|hint)(?:[\s*_]*$|[\s*_]*\n)/i.test(body) ||
    /!\[|\]\(|<[/!]?[a-z][^>\n]*>/i.test(plain);
}
function prompts(full = false) {
  const {parts,practice} = S.doc;
  const scope = !full && S.study.page;
  const keys = scope && new Set(practice?.topics.find(x=>x.key===scope)?.keys || []);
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

export function maskedPage() {
  const all = prompts(), t = S.study;
  const q = t.empty ? null : all.find(x => x.key === t.question) || (!t.question && all[0]);
  const prev = $('#answer');
  const count = S.doc.suggestions.length + S.doc.proposals.length + S.doc.pending.length + S.doc.external.length;
  const summary = count ? count+' 项待核对' : '';
  const shape = JSON.stringify([t.page,all]);
  // 后台只更新状态时，原地保留答题和搜索输入框，连同输入法、光标与选区。
  if (q && prev && prev.writeKey === inputKey(q) && shape === t.shape) {
    renderDirectory();
    $('#mask-count').textContent = summary;
    return;
  }
  if (prev && (S.ime || (document.hasFocus() && prev === document.activeElement))) {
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
  document.title = '闭卷练习';
  bar.hidden = false;
  if (q) t.question = q.key;
  remember();
  const find = h('input',{type:'search',placeholder:'仅查题干','aria-label':'仅查题干',autocomplete:'off',
    value:t.safeQuery || '',
    oninput:e => { t.safeQuery = e.target.value; updateMatches(e.target,all,q); },
    onkeydown:e => { if (e.key==='Enter') e.preventDefault(); }});
  bar.replaceChildren(btn('目录',()=> showToc(toc.hidden),'tocb'), h('b',{},'闭卷练习'), find,
    btn('揭开并核对',mask,'main'), btn('有更新',refresh,'sync',{id:'sync-state',hidden:!S.held}));
  if (S.doc.practice) renderDirectory();
  const box = h('div.blind-page',{},
    h('div.blind-meta',{}, h('span',{},'只显示题干 · 不改变作答条件'), h('span',{id:'mask-count'},summary)),
    h('nav',{id:'safe-hits','aria-label':'可见题干'}),
    h('h2',{}, q ? '第 '+q.n+' 题' : '当前范围没有可识别的题目'),
    h('p',{id:'mask-status',role:'status'}));
  docEl.append(box);
  if (!q) {
    if (t.page && prompts(true).length) box.append(btn('查看全文题目', () => {
      t.page = ''; choose(prompts()[0]);
    }));
    updateMatches(find,all,q);
    return;
  }
  updateMatches(find,all,q);
  const body = q.body ? h('div.stem',{html:R.one(q.body,S.id)}) :
    h('p.stem',{},'题干与解法的分界不够明确，已整题遮住。');
  const k = inputKey(q);
  const field = h('textarea',{id:'answer',value:S.drafts[k]?.text || '',rows:7,placeholder:'写下这一次的思路…',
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
  box.append(body,field,nav);
  if (previous.length) {
    const list = h('details.previous-answers',{},h('summary',{},'本题还有 '+previous.length+' 份作答草稿'));
    for (const [i,id] of previous.entries()) {
      list.append(btn('找回第 '+(i+1)+' 份草稿',()=>changeAttempt(id.slice(root.length+1,-7)),'bare'));
    }
    box.append(list);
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
  node.inn.insertBefore(panel,node.bd);
}
