/* 导出用（mdnote export，页面「更多 › 导出…」）：把一份文件的各段排成一整篇 HTML。
   不在浏览器里跑：有 node 就用 node，没有就用 macOS 自带的 jsc。只算不写：读一个 JSON，往标准输出写一个 JSON。
     node export.js <static 文件夹> <任务.json>
     jsc  export.js -- <static 文件夹> <任务.json>
   排版用的就是页面那一份 render.js；哪一段是条目、例题、解答，按标签看时留下什么，目录列什么，链接指到哪一段，
   也都是 render.js 里和页面共用的那几条规则，这里不另写一份。
   这里出来的 HTML 还不能直接用：mdnote_export.py 会逐个标签过一遍（只留清单上的），再把图片、图、字体、样式放进去。 */
var ARGV = typeof process !== 'undefined' && process.versions && process.versions.node ? process.argv.slice(2) : arguments;      /* jsc：-- 后面的参数 */
(function (root) {
'use strict';
const NODE = typeof process !== 'undefined' && !!(process.versions && process.versions.node);
const dir = ARGV[0], file = ARGV[1];
let read, write, mdit, ktx, Render;
if (NODE) {
  const fs = require('fs'), at = require('path').resolve(dir);
  read = f => fs.readFileSync(f, 'utf8'); write = s => process.stdout.write(s);
  mdit = require(at + '/markdown-it/markdown-it.umd.min.js'); ktx = require(at + '/katex/katex.min.js'); Render = require(at + '/render.js');
} else {
  read = f => root.readFile(f); write = s => root.print(s);
  root.load(dir + '/katex/katex.min.js'); root.load(dir + '/markdown-it/markdown-it.umd.min.js'); root.load(dir + '/render.js');
  mdit = root.markdownit; ktx = root.katex; Render = root.MdRender;
}

/* ---- 分栏打印：一条公式里折不开的最宽的一截有多宽 ----
   照 KaTeX 排出来的结构，把每个字的宽度加起来，单位是公式字号的 em。公式太长时浏览器会在等号、加号后面折行，所以只看折不开的一截。
   写的时候拿二十来条公式在浏览器里量过，算出来的和真的差不到一成；tests/e2e.mjs 第 13 组查的是结果：分栏以后没有一块伸出自己那一栏。 */
const SIZES = [0.5, 0.6, 0.7, 0.8, 0.9, 1, 1.2, 1.44, 1.728, 2.074, 2.488];      /* KaTeX 的十一档字号 */
const NOW = /^(?:katex-)?(?:strut|pstrut|frac-line|overline-line|underline-line|hline|hdashline|stretchy|hide-tail|llap|rlap|clap|thinbox|fix|accent-body|vlist-s)$/;      /* 自己不占宽度的 */
const em = v => { const m = /^(-?[\d.]+)em$/.exec(v || ''); return m ? +m[1] : 0; };
const run = s => [...s].reduce((a, c) => a + (c.codePointAt(0) >= 0x2e80 ? 1 : /\s/.test(c) ? 0.3 : 0.56), 0);      /* 一串字：汉字一个算 1em，别的平均 0.56em */
function span(n, k) {
  const cl = n.classes || [], st = n.style || {};
  if (cl.some(c => /^reset-size\d+$/.test(c))) { const m = cl.map(c => /^size(\d+)$/.exec(c)).find(Boolean); if (m) k = SIZES[m[1] - 1] || k; }      /* 上下标、\large 之类：换了字号 */
  const side = (em(st.marginLeft) + em(st.marginRight) + em(st.paddingLeft) + em(st.paddingRight) + em(st.borderLeftWidth) + em(st.borderRightWidth)) * k;
  if (typeof n.text === 'string') { const t = [...n.text]; return side + (t.length !== 1 || t[0].codePointAt(0) >= 0x2e80 ? run(n.text) : (n.width || 0) + (n.italic || 0)) * k; }
  if (cl.some(c => NOW.test(c))) return Math.max(0, side + em(st.minWidth) * k);
  if (st.width) return Math.max(0, side + em(st.width) * k);
  const kids = (n.children || []).map(c => span(c, k));
  const w = cl.some(c => /^(?:vlist|vlist-t|(?:katex-)?vbox)$/.test(c)) ? Math.max(0, ...kids) : kids.reduce((a, b) => a + b, 0);      /* 上下叠着的取最宽的一层，左右排着的加起来 */
  return Math.max(0, side + w + (cl.includes('nulldelimiter') ? 0.12 : cl.includes('boxpad') ? 0.6 : 0) * k);
}
const spans = new Map();
function widths(ktx, src, display) {                         /* {max: 折不开的最宽的一截, all: 不折行时整条多宽}。画不出来的公式都是 0（那里显示的是一行报错的字，会自己换行） */
  const key = (display ? 'D' : 'I') + src;
  if (!spans.has(key)) {
    let w = [];
    try {
      const bases = [];
      (function find(n) { if ((n.classes || []).some(c => c === 'katex-base' || c === 'base')) bases.push(n); else (n.children || []).forEach(find); })(
        ktx.__renderToDomTree(src, { displayMode: !!display, output: 'html', throwOnError: true, strict: 'ignore', trust: false, maxSize: 40, maxExpand: 500 }));
      w = bases.map(b => span(b, 1));
    } catch (e) { /* 0 */ }
    spans.set(key, { max: Math.max(0, ...w), all: w.reduce((a, b) => a + b, 0) });
  }
  return spans.get(key);
}

/* job：{parts: [{key, id, level, title, raw, label}], sheet, name, only, solutions: fold|show|hide, examples, marks: [{unit, s, e}], fit: 分栏打印时一栏多宽（px，不分栏是 0）} */
function build(job) {
  const R = Render.make(mdit, ktx), esc = R.esc, parts = job.parts, sheet = !!job.sheet, only = job.only || '';
  const un = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&');
  /* 正文来的每一截（一个标题、一段的内容）前后各放一个记号。MD 里可以写 HTML，结束标签可能多写、可能没写；
     mdnote_export.py 按记号一截一截地配对，一截里多出来的 </div> 关不掉这里搭的架子。和页面一样：页面上每一截是各自放进自己的格子里的 */
  const piece = h => '\u0001' + String(h).replace(/[\u0001\u0002]/g, '') + '\u0002';
  const idx = new Map(parts.map((p, i) => [p.key, i])), refs = R.refsOf(parts);

  /* 每一段照页面的办法排一遍 */
  const out = parts.map(p => {
    try { return R.part(p.raw, { level: p.level, label: R.isItem(p) ? R.own(p) : '', refs }); }
    catch (e) { return { head: esc(p.title), body: `<p class="def">这一段排版出错，下面是原文：</p><pre>${esc(p.raw)}</pre>` }; }
  });

  /* 哪些段不要 */
  const rowsOf = p => [...out[idx.get(p.key)].body.matchAll(/<tr[^>]* data-lab="([^"]*)"/g)].map(m => un(m[1]));      /* 这个条目里各行算哪个标签 */
  const k = only ? R.keep(parts, only, rowsOf) : null, at = R.nest(parts, sheet), kids = parts.map(() => []), top = [];
  at.forEach((a, i) => (a.up < 0 ? top : kids[a.up]).push(i));
  const gone = parts.map(() => false);
  parts.forEach((p, i) => {
    gone[i] = (at[i].up >= 0 && gone[at[i].up]) || p.key === 'front' || (!p.level && !out[i].body.trim()) || (!!k && k.off.has(p.key))      /* front：文件开头的信息，页面上也是收着的 */
      || (!job.examples && R.isEx(p)) || (sheet && job.solutions === 'hide' && R.hidesAnswer(p));
  });
  for (let i = parts.length - 1; i >= 0; i--) {              /* 只有标题的一段（例如「题目」），下面的都不要了，它也不留 */
    const p = parts[i];
    if (!gone[i] && p.level > 1 && kids[i].length && kids[i].every(j => gone[j]) && !p.raw.split('\n').slice(1).join('').trim()) gone[i] = true;
  }

  /* 分栏打印（job.fit 是一栏的宽度）：一栏里放不下的表格和单独成行的公式标上 wide，export.css 让它横跨所有的栏。
     正文 15px、公式是它的 1.1 倍（app.css）；分栏时表格里的字 13px、格子左右各空 6px（export.css）。例题在缩进的框里，少 38px */
  if (job.fit > 0) {
    const TEXT = 15, MATH = 1.1, CELL = 13, inset = parts.map(() => 0);
    at.forEach((a, i) => { inset[i] = (a.up < 0 ? 0 : inset[a.up]) + (a.ex ? 38 : 0); });
    const table = rows => {                                  /* 这张表至少要多宽才不挤：每一列取各行里最宽的那一格 */
      const need = [];
      for (const tr of rows.split(/<tr\b/).slice(1)) {
        let c = 0;
        for (const m of tr.matchAll(/<t[dh]\b([^>]*)>([\s\S]*?)<\/t[dh]>/g)) {
          let w = /class="(?:lc|over)"/.test(m[1]) || m[2].includes('class="chip') ? 48 : 0;                                     /* 标签那一小块 */
          for (const f of m[2].matchAll(/ data-t="([^"]*)">/g)) { const x = widths(ktx, un(f[1]), false); w = Math.max(w, x.max * CELL * MATH, Math.min(x.all, 6) * CELL * MATH); }      /* 公式：折不开的最宽的一截；短公式整条不折 */
          const words = [...m[2].matchAll(/<span data-s="\d+" data-e="\d+">([^<]*)<\/span>/g)].map(x => un(x[1])).join('');
          need[c] = Math.max(need[c] || 0, w, Math.min(run(words), 4) * CELL);                                                     /* 字：能换行，但一行至少留四个字的地方 */
          c++;
        }
      }
      return need.reduce((a, b) => a + b + 13, 1);
    };
    /* 在列表、引用里面的：每进一层，能用的地方又少一点（app.css：列表缩进 25px，引用 17px） */
    const dent = (s, i) => { const h = s.slice(0, i), n = q => (h.match(q) || []).length; return Math.max(0, 25 * (n(/<[uo]l\b/g) - n(/<\/[uo]l>/g)) + 17 * (n(/<blockquote\b/g) - n(/<\/blockquote>/g))); };
    out.forEach((r, i) => {
      const room = job.fit - inset[i];
      r.body = r.body.replace(/<div((?: data-[\w-]+="[^"]*")*) class="mb">(<div class="tex disp" data-s="\d+" data-e="\d+" data-c="\d*" data-t="([^"]*)">)/g,
        (m, a, rest, t, at, all) => widths(ktx, un(t), true).max * TEXT * MATH > (room - dent(all, at)) * 0.94 ? `<div${a} class="mb wide">${rest}` : m)
        .replace(/<div class="tw"((?: data-[\w-]+="[^"]*")*)><table>([\s\S]*?)<\/table><\/div>/g,
          (m, a, rows, at, all) => table(rows) > (room - dent(all, at)) * 0.97 ? `<div class="tw wide"${a}><table>${rows}</table></div>` : m);
    });
  }

  /* 链接：网址照旧；[字](#名字) 指到文件里的那一段；别的（本机文件）只留下字 */
  const href = u => {
    if (/^(https?|mailto):/i.test(u)) return u;
    let t = u; try { t = decodeURIComponent(u); } catch (x) { /* 原样 */ }
    if (!t.startsWith('#')) return '';
    const p = R.target(parts, t.slice(1)), i = p ? idx.get(p.key) : -1;
    return i >= 0 && !gone[i] ? '#sec-' + i : '';
  };
  const link = h => h.replace(/<a data-href="([^"]*)" title="[^"]*" role="link" tabindex="0">/g, (m, u) => { const v = href(un(u)); return v ? `<a href="${esc(v)}">` : '<a>'; });

  function sec(i) {
    if (gone[i]) return '';
    const p = parts[i], r = out[i], lv = p.level, exs = kids[i].filter(j => at[j].ex && !gone[j]);
    let inner = '', put = false;
    for (const j of kids[i]) {
      if (!at[j].ex) inner += sec(j);
      else if (!put) { put = true; if (exs.length) inner += `<div class="exs"><p class="exh">例题 ${exs.length} 道</p><div class="exb">${exs.map(sec).join('')}</div></div>`; }
    }
    const fold = lv && sheet && job.solutions === 'fold' && R.hidesAnswer(p), lab = R.isItem(p) ? R.own(p) : '';
    const hd = lv ? `<h${lv}>${piece(link(r.head))}</h${lv}>` + (lab ? `<span class="chip l-${R.LABELS.indexOf(lab)}">${esc(lab)}</span>` : '') : '';
    const inn = `<div class="in"><div class="bd">${piece(link(r.body))}</div><div class="kids">${inner}</div></div>`, a = `class="pt lv${lv}${fold ? ' fo' : ''}" id="sec-${i}" data-k="${i}"`;      /* data-k 写第几段，不写段名：段名是标题里来的字，里面可能有上面那两个记号 */
    return fold ? `<details ${a}><summary class="hd">${hd}</summary>${inn}</details>` : `<section ${a}>${lv ? `<div class="hd">${hd}</div>` : ''}${inn}</section>`;
  }
  const body = `<div${R.deep(parts, sheet) ? ' class="deep"' : ''}>${top.map(sec).join('')}</div>`;

  /* 目录：页面上一直列着的那两层 */
  const all = R.toc(parts, sheet), name = all.find(r => r.name), rows = all.filter(r => !r.name && r.d < 2 && !gone[idx.get(r.p.key)]);
  const toc = rows.length < 2 ? '' : rows.map(r => {
    const n = R.tocName(r.p);
    return `<a class="t${r.d}" href="#sec-${idx.get(r.p.key)}">${n.code ? `<b>${esc(n.code)}</b>` : ''}<span>${piece(R.line(n.text).replace(/<a data-href="[^"]*"[^>]*>|<\/a>/g, ''))}</span></a>`;
  }).join('');

  /* 标记（按第几段放，和 sec() 里的 data-k 对上）：换成浏览器的数法；压在公式上的，把公式里每个符号的位置一起给出去 */
  const marks = {}, syms = {};
  for (const m of job.marks || []) {
    const i = idx.get(m.unit);
    if (i === undefined || gone[i]) continue;
    (marks[i] = marks[i] || []).push([R.fromCP(parts[i].raw, m.s), R.fromCP(parts[i].raw, m.e)]);
  }
  for (const key of Object.keys(marks)) {
    const r = out[key], t = syms[key] = {};
    for (const m of (r.head + r.body).matchAll(/<(?:span|div) class="tex( disp)?" data-s="(\d+)" data-e="(\d+)" data-c="(\d+)" data-t="([^"]*)">/g)) {
      if (!marks[key].some(x => +m[3] > x[0] && +m[2] < x[1])) continue;
      const list = R.symbols(un(m[5]), !!m[1]);
      if (list) t[m[2]] = { c: +m[4], list: list.map(x => [x.s, x.e, x.g.length]) };
    }
  }
  const items = parts.filter(R.isItem);
  return {
    engine: NODE ? 'node' : 'jsc', title: name ? name.p.title : job.name || '', toc, body, marks, syms, pre: R.tikzPre(parts),
    rows: k ? R.LABELS.filter(k.row) : null,                 /* 按标签看时，带标签的表格里留下哪些行 */
    items: [items.filter(p => !gone[idx.get(p.key)]).length, items.length],
  };
}

let res;
try { res = build(JSON.parse(read(file))); } catch (e) { res = { error: String(e && e.stack || e).slice(0, 2000) }; }
write(JSON.stringify(res).replace(/[\u007f-\uffff]/g, c => '\\u' + ('0000' + c.charCodeAt(0).toString(16)).slice(-4)) + '\n');
})(typeof globalThis !== 'undefined' ? globalThis : this);
