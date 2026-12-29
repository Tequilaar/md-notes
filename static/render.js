/* MD → HTML。每个能选的字都带着它在原文里的位置（data-s / data-e），批注连线全靠它。
   不碰页面，浏览器和 node 测试都能用。 */
(function (root) {
'use strict';
const LABELS = ['必抄', '待定', '可删'];
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

function make(markdownit, katex) {
  const md = markdownit({ html: true, linkify: false, typographer: false, maxNesting: 60 });

  /* ---- 记下每个 inline token 从哪个字开始 ---- */
  const STOP = /[\n!#$%&*+\-:<=>@[\\\]^_`{}~]/;            /* 这些字由「一次放一个」的兜底写入，那时位置已经往后挪了一格 */
  const P = md.inline.State.prototype, Old = md.inline.State;
  md.inline.State = class extends Old {
    constructor(...x) {
      super(...x);
      let p = this.pending;
      Object.defineProperty(this, 'pending', { configurable: true, get: () => p, set: v => { if (!p && v) this._ps = this.pos - (v.length === 1 && STOP.test(v) ? 1 : 0); p = v; } });
    }
  };
  const pp = P.pushPending, ps = P.push;
  P.pushPending = function () { const s = this._ps, t = pp.call(this); t.meta = { s }; return t; };
  P.push = function (a, b, c) { const t = ps.call(this, a, b, c); t.at = this.pos; if (!t.meta) t.meta = { s: this.pos }; return t; };
  /* 「**注意：**这里」：中文标点旁边的 ** 也算配对（标准规则会把两个星号原样显示出来） */
  const sd = P.scanDelims, CJK = /[\u3001-\u303f\uff01-\uff0f\uff1a-\uff20\uff3b-\uff40\uff5b-\uff65“”‘’…—]/;
  P.scanDelims = function (a, w) {
    const o = this.src;
    if (o[a] !== '*') return sd.call(this, a, w);
    let b = a; while (o[b] === '*') b++;
    const l = a > 0 && CJK.test(o[a - 1]), r = b < o.length && CJK.test(o[b]);
    if (!l && !r) return sd.call(this, a, w);
    this.src = (l ? o.slice(0, a - 1) + '字' : o.slice(0, a)) + o.slice(a, b) + (r ? '字' + o.slice(b + 1) : o.slice(b));
    try { return sd.call(this, a, w); } finally { this.src = o; }
  };
  md.core.ruler.disable('text_join');
  md.inline.ruler2.disable('fragments_join');

  /* ---- 公式：$…$、$$…$$ ---- */
  md.inline.ruler.before('escape', 'math', (st, silent) => {
    const src = st.src, a = st.pos;
    if (src[a] !== '$') return false;
    const two = src[a + 1] === '$', o = two ? 2 : 1, max = st.posMax;
    if (!two && /\s/.test(src[a + 1] || ' ')) return false;
    let i = a + o;
    for (; i < max; i++) {
      if (src[i] === '\\') { i++; continue; }
      if (src[i] !== '$') continue;
      if (two ? src[i + 1] === '$' : !/\s/.test(src[i - 1]) && !/\d/.test(src[i + 1] || '')) break;
      if (!two) return false;
    }
    if (i >= max || i === a + o) return false;
    if (!silent) {
      const t = st.push('math', 'span', 0);
      t.content = src.slice(a + o, i);
      t.meta = { s: a, e: i + o, c: a + o, block: two };
    }
    st.pos = i + o;
    return true;
  });
  md.block.ruler.before('fence', 'math_block', (st, start, end, silent) => {
    const at = l => st.bMarks[l] + st.tShift[l], line = l => st.src.slice(at(l), st.eMarks[l]);
    if (st.sCount[start] - st.blkIndent >= 4 || !line(start).startsWith('$$')) return false;
    const map = [], first = line(start).slice(2);
    let text = '', n = start, tail = '', stop = 0;
    const add = (s, from) => { for (let i = 0; i < s.length; i++) map.push(from + i); text += s; };
    if (first.trimEnd().endsWith('$$') && first.trim().length > 2) {
      const b = first.trimEnd().slice(0, -2);
      if (b.includes('$$')) return false;
      add(b, at(start) + 2);
    } else {
      if (first.includes('$$')) return false;
      add(first, at(start) + 2);
      for (n = start + 1; ; n++) {
        if (n >= end || st.sCount[n] < st.blkIndent) return false;
        const l = line(n), k = l.replace(/\\./g, '  ').indexOf('$$');
        map.push(st.eMarks[n - 1]); text += '\n';
        if (k >= 0) { add(l.slice(0, k), at(n)); stop = at(n) + k + 2; tail = l.slice(k + 2).trim(); break; }      /* 「$$.」收尾：后面的字另起一段 */
        add(l, at(n));
      }
    }
    if (silent) return true;
    const t = st.push('math_block', 'div', 0);
    t.content = text; t.map = [start, n + 1];
    t.meta = { map, s: at(start), e: stop || at(n) + line(n).trimEnd().length };
    if (tail) {
      st.push('paragraph_open', 'p', 1).map = [n, n + 1];
      const x = st.push('inline', '', 0); x.content = tail; x.map = [n, n + 1]; x.children = [];
      st.push('paragraph_close', 'p', -1);
    }
    st.line = n + 1;
    return true;
  }, { alt: ['paragraph', 'blockquote', 'list'] });

  /* ---- [名字]: 地址。标准做法是整行不显示；写了字就不该看不见，所以淡淡地列出来 ---- */
  const ref = md.block.ruler.__rules__.find(r => r.name === 'reference').fn;
  md.block.ruler.at('reference', (st, start, end, silent) => {
    if (!ref(st, start, end, silent)) return false;
    if (!silent) { const t = st.push('refdef', '', 0); t.map = [start, st.line]; }
    return true;
  });

  /* ---- ==高亮==（Typora 也认） ---- */
  md.inline.ruler.before('emphasis', 'mark', (st, silent) => {
    const a = st.pos, src = st.src;
    if (src[a] !== '=' || src[a + 1] !== '=' || /[\s=]/.test(src[a + 2] || ' ')) return false;
    const b = src.indexOf('==', a + 3);
    if (b < 0 || b + 2 > st.posMax || /\s/.test(src[b - 1])) return false;
    if (!silent) {
      const max = st.posMax;
      st.push('mark_open', 'mark', 1); st.pos = a + 2; st.posMax = b;
      st.md.inline.tokenize(st);
      st.push('mark_close', 'mark', -1); st.posMax = max;
    }
    st.pos = b + 2;
    return true;
  });

  /* ---- 公式渲染，和「选中公式里的一个符号」 ---- */
  const cache = new Map(), glyphs = new Map();
  function tex(src, display) {
    const k = (display ? 'D' : 'I') + src;
    let h = cache.get(k);
    if (h === undefined) {
      try {
        h = katex.renderToString(src, { displayMode: !!display, output: 'html', throwOnError: true, strict: 'ignore', trust: false, maxSize: 40, maxExpand: 500 });
      } catch (e) {
        h = null;
        cache.set('E' + src, String(e.message || e).replace(/^KaTeX parse error:\s*/, ''));
      }
      if (cache.size > 6000) cache.clear();
      cache.set(k, h);
    }
    return h;
  }
  const strip = h => h.replace(/<[^>]*>/g, '').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#x27;/g, "'").replace(/&amp;/g, '&').replace(/\u200b/g, '');
  const NONLINEAR = /\\(?:[dtc]?frac|d?binom|begin|over|atop|sqrt|under\w+|over\w+|hat|bar|tilde|vec|dot|wide\w+|left|right|middle|[bB]igg?[lrm]?|x\w+arrow|stackrel|overset|def|newcommand)(?![a-zA-Z])|\^(?:\{[^{}]*\}|\\?.)\s*_/;
  /* 公式拆成一个个符号：[{s, e, g}]，s/e 是在 LaTeX 里的位置，g 是画出来的字。拆不准就返回 null，只能选整条。 */
  const BIG = /^\\(?:sum|prod|coprod|max|min|lim|sup|inf|limsup|liminf|arg(?:max|min)|big(?:cup|cap|vee|wedge|uplus|sqcup)|operatorname\*\s*\{[^{}]*\})$/;
  /* 单独成行时，\sum_{i}^{n} 的下标先画、上标后画：按画出来的顺序重排 */
  function stack(list, src) {
    const out = [], group = i => { if (src[i] !== '{') return i + (/^\\[a-zA-Z]+|^\\?./.exec(src.slice(i)) || [''])[0].length; let d = 0; for (let j = i; j < src.length; j++) { if (src[j] === '\\') j++; else if (src[j] === '{') d++; else if (src[j] === '}' && !--d) return j + 1; } return src.length; };
    for (let i = 0; i < list.length;) {
      const t = list[i++];
      if (!BIG.test(src.slice(t.s, t.e))) { out.push(t); continue; }
      let p = t.e; const at = {};
      for (;;) { const m = /^\s*([_^])\s*/.exec(src.slice(p)); if (!m || at[m[1]]) break; const q = group(p + m[0].length); at[m[1]] = [p, q]; p = q; }
      const take = r => r ? stack(list.filter(x => x.s >= r[0] && x.e <= r[1]), src) : [];
      out.push(...take(at._), t, ...take(at['^']));
      while (i < list.length && list[i].s < p) i++;
    }
    return out;
  }
  function symbols(src, display) {
    const key = (display ? 'D' : 'I') + src;
    if (glyphs.has(key)) return glyphs.get(key);
    let out = null;
    const full = tex(src, display);
    if (full && !NONLINEAR.test(src)) {
      const re = /\\not(?![a-zA-Z])\s*(\\[a-zA-Z]+\s*|.)|\\(text|mathrm|mathbf|mathit|mathcal|mathbb|operatorname\*?)\s*\{([^{}]*)\}|\\[a-zA-Z]+\s*|\\.|[{}^_]|\s+|./gsu;
      out = [];
      for (const m of src.matchAll(re)) {
        if (/^(?:[{}^_]|\s+)$/.test(m[0])) continue;
        const h = tex(m[0], false);
        if (!h) { out = null; break; }
        const g = strip(h), len = m[0].trimEnd().length;
        if (g) out.push({ s: m.index, e: m.index + len, g });
      }
      if (out && display) out = stack(out, src);
      if (out && out.map(t => t.g).join('') !== strip(full)) out = null;
    }
    glyphs.set(key, out);
    return out;
  }

  /* ---- 只放行少数几种 HTML 标签，属性一律去掉（颜色除外） ---- */
  const OK = new Set('br u mark sub sup kbd b i s em strong small del ins center p div hr ul ol li table thead tbody tr td th blockquote code pre h1 h2 h3 h4 h5 h6 details summary'.split(' '));
  /* 没有引号的值、单独的一个词，后面必须是空白或者结尾。少了这一条，同一串字能有很多种切法，一行很短的字就能让页面卡死 */
  const ATTRS = /^(?:[\w:-]+\s*=\s*(?:"[^"]*"\s*|'[^']*'\s*|[^\s"'>]+(?:\s+|$))|(?:open|nowrap|reversed|compact)(?:\s+|$))*$/i;
  function html(src, env, pos) {
    return src.replace(/<!--[\s\S]*?-->/g, '').split(/(<\/?[a-zA-Z][^<>]*>)/).map((x, i) => {
      if (!(i % 2)) return x.replace(/</g, '&lt;').replace(/>/g, '&gt;');
      const m = /^<(\/?)([a-zA-Z][a-zA-Z0-9]*)/.exec(x), t = m[2].toLowerCase();
      if (!ATTRS.test(x.slice(m[0].length).replace(/\/?>$/, '').trim())) return esc(x);      /* 「0<p und q>1」是大小比较，不是标签 */
      if (OK.has(t)) return `<${m[1]}${t}${t === 'details' && !m[1] ? ' open' : ''}>`;
      if (t === 'span' || t === 'font') {
        if (m[1]) return '</span>';
        const c = /(?:^|[\s;"'])(background(?:-color)?|color)\s*[:=]\s*["']?\s*(#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,20}|rgba?\([\d\s.,%]+\))/.exec(x);
        return c ? `<span style="${c[1]}:${c[2]}">` : '<span>';
      }
      if (t === 'img') {
        const s = /\ssrc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))/.exec(x);
        return s ? image(s[1] || s[2] || s[3], '', env, pos) : '';
      }
      return esc(x);
    }).join('');
  }
  function image(src, alt, env, pos) {
    const p = pos ? ` data-s="${pos[0]}" data-e="${pos[1]}" data-a` : '';
    if (/^data:image\/(?:png|jpeg|gif|webp);/.test(src)) return `<img${p} src="${esc(src)}" alt="${esc(alt)}">`;
    if (/^[a-z][a-z0-9+.-]+:/i.test(src) && !/^file:/i.test(src)) return `<span class="ext"${p} title="${esc(src)}" data-alt="${esc(alt)}">网上的图片，没有加载</span>`;      /* data-alt：导出时写清楚是哪一张 */
    let q = src;
    try { q = decodeURIComponent(src); } catch (e) { /* 原样用 */ }
    return `<img${p} loading="lazy" src="/img?f=${env.f || ''}&amp;p=${encodeURIComponent(q)}" alt="${esc(alt)}" data-p="${esc(q)}">`;
  }

  /* ---- 位置换算：inline 内容里的第几个字 → 原文里的第几个字 ---- */
  function lineMap(env, content, l0) {
    const out = new Array(content.length + 1), ls = content.split('\n');
    let k = 0, last = 0;
    for (let i = 0; i < ls.length; i++) {
      const L = env.lines[l0 + i], t = ls[i];
      if (L === undefined) return null;
      const a = L.trimEnd(), b = t.trimEnd();
      let at = a.endsWith(b) ? a.length - b.length : L.indexOf(t);
      if (at < 0) {                                          /* 行首的 Tab 被展开成了空格：只按空格后面的字对 */
        const c = b.trimStart();
        if (!c || !a.endsWith(c)) return null;
        at = a.length - c.length - (b.length - c.length);
      }
      for (let j = 0; j <= t.length; j++) out[k + j] = last = env.starts[l0 + i] + Math.max(0, at + j);
      k += t.length + 1;
    }
    out[content.length] = last;
    return out;
  }
  function cells(L) {
    /* 和 markdown-it 一样按没有转义的 | 切；\| 在格子里算一个 | */
    const a = /^\s*(?:>\s*)*(?:[-*+]\s+|\d+[.)]\s+)?/.exec(L)[0].length, list = [];
    let from = a, to = L.trimEnd().length, cur = [];
    for (let i = from; i < to; i++) {
      if (L[i] === '\\' && L[i + 1] === '|') { cur.push([i + 1, '|']); i++; }
      else if (L[i] === '|') { list.push(cur); cur = []; }
      else cur.push([i, L[i]]);
    }
    list.push(cur);
    if (list.length && !list[0].length) list.shift();
    if (list.length && !list.at(-1).length) list.pop();
    return list.map(c => {
      let s = 0, e = c.length;
      while (s < e && !c[s][1].trim()) s++;
      while (e > s && !c[e - 1][1].trim()) e--;
      return c.slice(s, e);
    });
  }

  /* ---- 输出 ---- */
  function flush(env, upto) {                              /* 「建议改成」的字插在原文后面 */
    let h = '';
    while (env.ins.length && env.ins[0].at <= upto) h += env.ins.shift().html;
    return h;
  }
  function text(env, s, cm, c0, raw) {
    /* s 是要显示的字；cm[c0…] 是每个字在原文里的位置。不连续的地方断开成几个 span */
    if (!s) return '';
    if (!cm) return esc(s);
    let h = '', i = 0;
    while (i < s.length) {
      let j = i + 1;
      const a = cm[c0 + i];
      while (j < s.length && cm[c0 + j] === a + (j - i) && !(env.ins.length && env.ins[0].at === a + (j - i))) j++;
      h += flush(env, a) + `<span data-s="${a}" data-e="${a + (j - i)}">${esc(s.slice(i, j))}</span>`;
      i = j;
    }
    return h;
  }
  function formula(env, src, s, e, c, display, tag = 'span') {
    const h = tex(src, display), d = `data-s="${s}" data-e="${e}"`;
    if (h === null) return `<${tag} class="bad" ${d} data-a title="${esc(cache.get('E' + src) || '')}">${esc(src)}<i class="no">公式写错了：${esc((cache.get('E' + src) || '').slice(0, 160))}</i></${tag}>`;
    return `<${tag} class="tex${display ? ' disp' : ''}" ${d} data-c="${c === null ? '' : c}" data-t="${esc(src)}">${h}</${tag}>`;
  }
  const linear = (cm, a, n) => { for (let i = 1; i < n; i++) if (cm[a + i] !== cm[a] + i) return false; return true; };

  function imgEnd(src, s) {                                 /* ![…](…) 或 ![…][…] 到哪里结束 */
    const close = (i, a, b) => { let d = 0; for (; i < src.length; i++) { if (src[i] === '\\') i++; else if (src[i] === a) d++; else if (src[i] === b && !--d) return i + 1; } return -1; };
    const e = close(s + 1, '[', ']');
    if (e < 0) return -1;
    const f = src[e] === '(' ? close(e, '(', ')') : src[e] === '[' ? close(e, '[', ']') : e;
    return f < 0 ? e : f;
  }
  function inline(tok, env, cm) {
    const src = tok.content, ch = tok.children || [];
    let h = '', ps = -1, pn = 0, first = true;
    const pos = (a, b) => cm ? [cm[a], cm[b - 1] + 1] : null;
    for (const t of ch) {
      let s = t.meta && t.meta.s !== undefined ? t.meta.s : t.at;
      if (t.type === 'text') {
        if (!t.content) continue;
        if (s === ps) s = ps + pn;                          /* 「**」没配对时，两个 * 报的是同一个位置 */
        else { ps = s; pn = 0; }
        pn += t.content.length;
        if (cm && src.substr(s, t.content.length) !== t.content && src.substr(s + 1, t.content.length) === t.content) s++;      /* 落单的 ` 和 <网址> 报的位置差一格 */
        const good = cm && src.substr(s, t.content.length) === t.content;
        let c = t.content;
        if (first && env.li && /^\[[ xX]\]\s/.test(c)) {
          h += `<span class="box"${good ? ` data-s="${cm[s]}" data-e="${cm[s] + 3}" data-a` : ''}>${/x/i.test(c[1]) ? '☑' : '☐'}</span>`;
          c = c.slice(3); s += 3;
        }
        if (first && env.call && src.startsWith('[!')) {
          const m = /^\[!\w+\][+-]?/.exec(src);
          if (m && s < m[0].length) { c = c.slice(Math.max(0, m[0].length - s)); s = Math.max(s, m[0].length); if (!c) continue; }
        }
        first = false;
        h += good ? text(env, c, cm, s) : `<span class="nopos">${esc(c)}</span>`;
        continue;
      }
      first = false;
      switch (t.type) {
        case 'text_special': {
          const p = pos(s, s + (t.markup || t.content).length);
          h += (p ? flush(env, p[0]) : '') + `<span${p ? ` data-s="${p[0]}" data-e="${p[1]}" data-a` : ''}>${esc(t.content)}</span>`; break;
        }
        case 'softbreak': case 'hardbreak': h += '<br>'; break;
        case 'code_inline': {
          const n = t.markup.length, end = src.indexOf(t.markup, s + n), inner = end < 0 ? -1 : src.indexOf(t.content, s + n);
          h += '<code>' + (cm && inner >= 0 && inner + t.content.length <= end ? text(env, t.content, cm, inner) : esc(t.content)) + '</code>'; break;
        }
        case 'math': {
          const p = pos(t.meta.s, t.meta.e), k = cm && linear(cm, t.meta.c, t.content.length) ? cm[t.meta.c] : null;
          if (p) h += flush(env, p[0]) + formula(env, t.content, p[0], p[1], k, t.meta.block);
          else h += tex(t.content, t.meta.block) || esc(t.content);
          break;
        }
        case 'image': {
          const end = imgEnd(src, s);
          h += image(t.attrGet('src') || '', t.content, env, end > 0 ? pos(s, end) : null); break;
        }
        case 'link_open': h += `<a data-href="${esc(t.attrGet('href') || '')}" title="${esc(t.attrGet('href') || '')}" role="link" tabindex="0">`; break;      /* 不写 href：浏览器不让从链接里开始选字 */
        case 'link_close': h += '</a>'; break;
        case 'html_inline': h += html(t.content, env, src.startsWith(t.content, s) ? pos(s, s + t.content.length) : null); break;
        default:
          if (t.nesting) h += t.nesting > 0 ? `<${t.tag}>` : `</${t.tag}>`;
          else h += esc(t.content);
      }
    }
    return h + (cm ? flush(env, cm[src.length]) : '');
  }

  const R = md.renderer.rules, at = t => t.map ? ` data-l="${t.map[0]},${t.map[1]}"` : '';
  R.inline = undefined;
  const chip = (v, env, row, own) => `<button type="button" class="chip no l-${LABELS.indexOf(v)}${own ? '' : ' weak'}"${row === undefined ? '' : ` data-row="${row}"`} aria-label="标签：${esc(v)}，点一下修改">${esc(v)}</button>`;

  function render(tokens, env) {
    let h = '';
    for (let i = 0; i < tokens.length; i++) {
      const t = tokens[i];
      switch (t.type) {
        case 'inline': {
          if (env.cell) {
            const c = env.row && env.row[env.col];
            const cm = c && c.map(x => x[1]).join('') === t.content ? [...c.map(x => env.rowAt + x[0]), env.rowAt + (c.length ? c.at(-1)[0] + 1 : 0)] : null;
            if (env.labCol === env.col && !env.head && (t.content.trim() === '' || LABELS.includes(t.content.trim()))) h += chip(t.content.trim() || env.label, env, env.rowLine, !!t.content.trim());
            else h += inline(t, env, cm);
          } else h += inline(t, env, t.map ? lineMap(env, t.content, t.map[0]) : null);
          env.li = env.call = false;
          break;
        }
        case 'table_open': env.labCol = -1; h += `<div class="tw"${at(t)}><table>`; break;
        case 'table_close': h += '</table></div>'; break;
        case 'thead_open': env.head = true; h += '<thead>'; break;
        case 'tbody_open': env.head = false; h += '<tbody>'; break;
        case 'tr_open': {
          const l = t.map ? t.map[0] : -1;
          env.row = l < 0 ? null : cells(env.lines[l]); env.rowAt = l < 0 ? 0 : env.starts[l]; env.rowLine = l; env.col = -1;
          let j = i, k = -1, rl = env.label;
          if (env.head) for (env.cols = 0; tokens[j].type !== 'tr_close'; j++) if (tokens[j].type === 'inline') env.cols++;
          j = i;
          if (env.head && env.label) for (; tokens[j].type !== 'tr_close'; j++) if (tokens[j].type === 'inline') { k++; if (tokens[j].content.trim() === '标签') env.labCol = k; }
          if (!env.head && env.labCol >= 0) for (j = i, k = -1; tokens[j].type !== 'tr_close'; j++) if (tokens[j].type === 'inline' && ++k === env.labCol && LABELS.includes(tokens[j].content.trim())) rl = tokens[j].content.trim();
          h += `<tr${at(t)}${env.labCol >= 0 && !env.head ? ` data-lab="${esc(rl)}"` : ''}>`; break;
        }
        case 'tr_close': {                                   /* 格子比表头多：多出来的也要看得见 */
          const more = env.row && !env.head && env.row.length > env.cols ? env.row.slice(env.cols).filter(c => c.length) : [];
          if (more.length) {
            const a = more[0][0][0], b = more.at(-1).at(-1)[0] + 1, L = env.lines[env.rowLine];
            h += `<td class="over"><i class="no">这一行多出来的格子：</i>${text(env, L.slice(a, b), [...L.slice(a, b)].length ? Array.from({ length: b - a }, (_, i) => env.rowAt + a + i) : null, 0)}</td>`;
          }
          h += '</tr>'; break;
        }
        case 'th_open': case 'td_open': {
          env.cell = true; env.col++;
          const s = t.attrGet('style');
          h += `<${t.tag}${s && /^text-align:(left|right|center)$/.test(s) ? ` style="${s}"` : ''}${env.labCol === env.col ? ' class="lc"' : ''}>`; break;
        }
        case 'th_close': case 'td_close': env.cell = false; h += `</${t.tag}>`; break;
        case 'fence': case 'code_block': {
          const info = (t.info || '').trim(), l0 = t.map[0] + (t.type === 'fence' ? 1 : 0), L1 = Math.min(t.map[1], env.lines.length) - 1;
          const s = env.starts[t.map[0]], e = env.starts[L1] + env.lines[L1].length;
          if (/^tikz\b/i.test(info)) {
            if (/preamble/i.test(info)) { h += `<details class="pre"${at(t)}><summary>TikZ 前言</summary><pre>${esc(t.content)}</pre></details>`; break; }
            h += `<figure class="tikz"${at(t)} data-s="${s}" data-e="${e}" data-a data-code="${esc(t.content)}"><span class="no wait">正在画图…</span></figure>`; break;
          }
          h += `<pre${at(t)}><code>`;
          const c = t.content.replace(/\n$/, ''), cm = lineMap(env, c, l0);
          c.split('\n').reduce((k, x) => { h += (k ? '\n' : '') + text(env, x, cm, k); return k + x.length + 1; }, 0);
          h += '</code></pre>'; break;
        }
        case 'math_block': {
          const m = t.meta, s = t.content, a = s.length - s.trimStart().length, b = s.trim();
          h += `<div${at(t)} class="mb">` + formula(env, b, m.s, m.e, linear(m.map, a, b.length) ? m.map[a] : null, true, 'div') + flush(env, m.e) + '</div>'; break;
        }
        case 'html_block': {
          const L1 = t.map[1] - 1, s = env.starts[t.map[0]], x = html(t.content, env);
          h += x.trim() ? `<div class="html"${at(t)} data-s="${s}" data-e="${env.starts[L1] + env.lines[L1].length}" data-a>${x}</div>` : ''; break;
        }
        case 'blockquote_open': {
          const n = tokens.slice(i, i + 4).find(x => x.type === 'inline'), m = n && /^\[!(\w+)\][+-]?/.exec(n.content);
          env.call = !!m;
          h += `<blockquote${at(t)}${m ? ` class="call" data-call="${esc(m[1].toLowerCase())}"` : ''}>` + (m ? `<b class="no ct">${esc(m[1])}</b>` : ''); break;
        }
        case 'refdef': {
          const c = env.lines.slice(t.map[0], t.map[1]).join('\n').trimEnd(), cm = lineMap(env, c, t.map[0]);
          h += `<p class="def"${at(t)}>${text(env, c, cm, 0)}</p>`; break;
        }
        case 'list_item_open': env.li = true; h += `<li${at(t)}>`; break;
        case 'paragraph_open': h += t.hidden ? '' : `<p${at(t)}>`; break;
        case 'paragraph_close': h += t.hidden ? (tokens[i + 1] && tokens[i + 1].type !== 'list_item_close' ? '\n' : '') : '</p>'; break;
        case 'hr': h += `<hr${at(t)}>`; break;
        case 'ordered_list_open': h += `<ol${at(t)}${/^\d{1,9}$/.test(t.attrGet('start') || '') ? ` start="${t.attrGet('start')}"` : ''}>`; break;
        default:
          if (t.nesting > 0) h += `<${t.tag}${at(t)}>`;
          else if (t.nesting < 0) h += `</${t.tag}>`;
          else h += esc(t.content);
      }
    }
    return h;
  }

  // 服务按整稿的 Unicode 码点计数。必须先转为段内位置，再按 JS 字符串下标切。
  function readSpan(raw, obj, span) {
    const r = obj?.range;
    if (![r, span].every(a => Array.isArray(a) && a.length === 2 && a.every(Number.isSafeInteger))) return null;
    if (r[0] < 0 || span[0] < r[0] || span[0] >= span[1] || span[1] > r[1] ||
        r[1] - r[0] !== (astral(raw) ? [...raw].length : raw.length)) return null;
    return span.map(i => fromCP(raw, i-r[0]));
  }
  function readingRaw(raw, obj) {
    const span = obj?.valid && readSpan(raw, obj, obj.meta_range);
    if (!span) return raw;
    const [a,b] = span;
    if (raw[a-1] !== '\n' || raw.slice(b).trim()) return raw;
    return raw.slice(0,a) + raw.slice(a,b).replace(/[^\n]/g,' ') + raw.slice(b);
  }

  /* 一段 → {head, body}。o: {f, level, label, ins:[{at,html}], refs, object} */
  function part(raw, o = {}) {
    raw = raw.replace(/\r/g, ' ');
    let src = readingRaw(raw, o.object);
    if (o.level && o.label) {                              /* 「标签：待定」那一行画成标题旁的按钮；用等长空格顶替，后面的位置不变 */
      const m = /^[^\n]*\n(?:[ \t]*\n)*([ \t]*标签[：:][ \t]*\S*[ \t]*)(?=\n|$)/.exec(raw);
      if (m) src = raw.slice(0, m[0].length - m[1].length) + ' '.repeat(m[1].length) + raw.slice(m[0].length);
    }
    const lines = src.split('\n'), starts = [];
    lines.reduce((p, l) => (starts.push(p), p + l.length + 1), 0);
    const env = { f: o.f, lines, starts, label: o.label || '', ins: (o.ins || []).slice().sort((a, b) => a.at - b.at), references: o.refs || {} };
    const tk = md.parse(src, env), hd = o.level && tk[0] && tk[0].type === 'heading_open' ? 3 : 0;
    return { head: hd ? render(tk.slice(1, 2), env) : '', body: render(tk.slice(hd), env), left: env.ins.length };
  }
  const one = (s, f) => part(String(s), { f }).body;        /* 批注正文 */
  const line = (s, f) => one(s, f).replace(/^<p[^>]*>|<\/p>\s*$/g, '').replace(/ data-[sel]="\d+(?:,\d+)?"/g, '');      /* 一行字（目录、建议里的一小截）：不带位置 */
  const refs = t => { const env = {}; md.block.parse(t, md, env, []); return env.references || {}; };
  const refsOf = parts => refs(parts.map(p => /^ {0,3}\[[^\]]+\]:/m.test(p.raw) ? p.raw : '').join('\n'));      /* 全文里的 [名字]: 地址 */
  const tikzPre = parts => parts.map(p => [...p.raw.matchAll(/^[ \t]*(`{3,}|~{3,})tikz[ \t]+preamble[^\n]*\n([\s\S]*?)\n[ \t]*\1/gmi)].map(m => m[2]).join('\n')).join('\n');      /* 所有「tikz preamble」代码块，画每张图时都带上 */
  const astral = s => /[\ud800-\udfff]/.test(s);
  const toCP = (raw, i) => astral(raw) ? [...raw.slice(0, i)].length : i;                /* 服务器按字数，浏览器按 UTF-16 */
  const fromCP = (raw, i) => astral(raw) ? [...raw].slice(0, i).join('').length : i;

  /* ---- 哪一段是什么。页面和导出（static/export.js）都从这里拿，不各写一份 ---- */
  const isEx = p => /e\d+$/.test(p.id || ''), lone = p => /-e\d+$/.test(p.id || ''), isItem = p => !!p.id && !isEx(p);      /* lone：题型下面「题目」里的一道，各自收起 */
  const hidesAnswer = p => /^(解答(?!方法)|答案|Lösung|Solution)/i.test(p.title);
  const own = p => LABELS.includes(p.label) ? p.label : '待定';      /* 条目自己的标签；没写、写错了都算待定 */
  const KINDS = ['知识点', '解答方法', '题目', '易错'], isKind = p => p.level > 2 && KINDS.includes(p.title);      /* 题型下面的分类 */
  const CODE = /^([A-Z]{1,3}\d{0,2})\s*[·:：]\s*(.+)$/;                                                       /* 「D5 · 写成 FOL」 */
  const deep = (parts, sheet) => !!sheet && parts.some(isKind);      /* 模块 → 题型 → 知识点 / 题目 → 条目 */

  /* 每一段放在谁下面。up：上一级是第几段（没有就是 -1）；ex：放进上一级那个「例题 N 道」的板块里 */
  function nest(parts, sheet) {
    const stack = [{ lv: 0, i: -1 }];
    return parts.map((p, i) => {
      if (p.level) while (stack.at(-1).lv >= p.level) stack.pop();
      const up = stack.at(-1).i;
      if (p.level) stack.push({ lv: p.level, i });
      return { up, ex: !!sheet && isEx(p) && !lone(p) && up >= 0 };
    });
  }
  /* 旧小抄中知识点、方法和易错共用编号。只读直接上级，不按相邻顺序猜归属。
     保留 Markdown 原有父子关系和定位键。分类是分隔线，条目里的小标题仍单独折叠。 */
  const cards = {point:'知识点', single:'例题', synthesis:'综合题', method:'方法', entry:'附录'};
  // 两个专门区域只供阅读。它们没有块号，不参与练习统计。
  function regions(structure) {
    if (!structure) return [];
    const list = [];
    for (const [kind,title] of [['combined','综合题'],['appendix','附录']]) {
      const key = structure[kind+'_key'], section = key && structure.by_key[key];
      if (!section) continue;
      const [a,b] = section.subtree_range;
      const keys = Object.keys(structure.by_key).filter(k => {
        const [start,end] = structure.by_key[k].range;
        return start >= a && end <= b;
      });
      list.push({kind,key,title,keys});
    }
    return list;
  }
  function cardRoles(parts, sheet, tree, structure) {
    const roles = new Map();
    if (structure) {
      for (const p of parts) {
        const x = structure.by_key[p.key];
        if (!x) continue;
        const kind = x.kind, badge = cards[kind];
        const card = badge && (kind === 'single' || kind === 'synthesis' ? 'question' : kind);
        roles.set(p.key, {kind, card, badge, id:x.id, local:kind === 'answer' || kind === 'attempt'});
      }
      return roles;
    }
    if (!sheet) return roles;
    parts.forEach((p, i) => {
      const parent = parts[tree[i].up];
      const category = roles.get(parent?.key)?.group;
      if (isKind(p) && parent?.id) {
        roles.set(p.key, {local:true});
      } else if (isKind(p) && !category && p.level < 6) {
        roles.set(p.key, {group:p.title, divider:parts[i+1]?.level > p.level});
      } else if (lone(p)) {
        roles.set(p.key, {card:'question', badge:'题 '+p.id.split('-e')[1]});
      } else if (isItem(p) || (p.level && category && !isEx(p))) {
        const method = category === '解答方法' || category === '易错';
        roles.set(p.key, {card:method ? 'method' : 'point', badge:method ? category : ''});
      }
    });
    return roles;
  }
  function readingName(p, roles) {
    const role = roles?.get(p.key), badge = role?.badge;
    if (!badge) return p.title;
    if (role.kind) return badge+' · '+p.title;
    const text = p.id === p.title ? '' : tocName(p).text;
    return text ? badge+' · '+text : badge;
  }
  /* 目录里列哪些标题。d：第几层（0 起）；name：全文的名字。页面上第三层只列现在这一节的，导出只列前两层 */
  function toc(parts, sheet, structure) {
    if (structure?.schema === 'v2' && Object.keys(structure.by_key).length) {
      return parts.filter(p => {
        const kind = structure.by_key[p.key]?.kind;
        return cards[kind] || kind === 'module' || kind === 'block';
      }).map(p => ({p,d:Math.max(0,p.level-2),name:false}));
    }
    const dp = deep(parts, sheet);
    const ps = parts.filter(p => p.level && !(sheet && (dp ? p.level > 5 : isEx(p) || p.level > 3)));
    const one = ps.length > 1 && ps[0].level === Math.min(...ps.map(p => p.level)) && ps.filter(p => p.level === ps[0].level).length === 1;      /* 只有一个最大的标题，就是全文的名字 */
    const base = ps.length ? Math.min(...ps.slice(one ? 1 : 0).map(p => p.level)) : 1;
    return ps.map((p, i) => ({ p, d: one && !i ? 0 : p.level - base, name: one && !i })).filter(r => r.d < (dp ? 4 : 3));
  }
  /* 目录里这一行写什么：{code: 前面的代号（没有就是空）, text: 后面的字} */
  function tocName(p) {
    const m = CODE.exec(p.title), id = p.id && p.title.startsWith(p.id) ? p.title.slice(p.id.length).replace(/^[\s·:：]+/, '') : '';
    return { code: m && !id ? m[1] : '', text: id || (m ? m[2] : p.title) };
  }
  /* 文内链接 [字](#名字) 指的是哪一段：编号相同，或者标题相同（不分大小写、空格和连字符），再不然看标题的第一个词。t 是 # 后面那一截，已经解过 % 编码 */
  function target(parts, t, structure) {
    if (structure) {
      if (!Object.hasOwn(structure.by_id,t) || structure.duplicates.includes(t)) return null;
      return parts.find(p => p.key === structure.by_id[t] && !p.locked) || null;
    }
    const lo = t.toLowerCase(), k = lo.replace(/[\s-]+/g, '');
    return parts.find(p => (p.id || '').toLowerCase() === lo || p.title.toLowerCase().replace(/[\s-]+/g, '') === k) || parts.find(p => p.title.split(/[\s·:：]/)[0].toLowerCase() === lo) || null;
  }

  /* ---- 按标签看：留下什么。这条规则只写在这里，页面的筛选和导出（mdnote export --only）共用 ----
     parts：各段 {key, id, level, title, label}，按文件里的顺序；l：标签。
     rows(p)：条目 p 里能单独带标签的那些行，各算哪个标签（没写的跟着条目，画出来就是 tr 上的 data-lab）；没有这样的行就是 []。
     items：已经定下来要显示的条目。页面在点筛选的那一刻定一次，之后改了标签的先变灰、不马上消失；不给就按现在的标签算。
     返回 {items: 要显示的条目, off: 不显示的段（它下面的小标题跟着不显示）, row: 这一行留不留} */
  function keep(parts, l, rows, items) {
    if (!items) {
      items = new Set();
      for (const p of parts) if (isItem(p)) { const rs = rows(p); if (rs.length ? rs.includes(l) : own(p) === l) items.add(p.key); }      /* 有带标签的行：有一行对得上就显示；没有：看条目自己的标签 */
    }
    const off = new Set(), inside = p => p.key.split('/').some(k => /^[A-Z]{1,3}\d{0,2}-/.test(k));      /* inside：在某个条目或题目下面 */
    parts.forEach((p, i) => {
      let no;
      if (isItem(p)) no = !items.has(p.key);
      else if (!p.level) no = true;                          /* 第一个标题前面的话、文件信息 */
      else if (!isEx(p) && !inside(p)) {                     /* 模块、题型、分类：里面一个要显示的条目都没有，就不显示。最大的标题（全文的名字）一直在 */
        no = p.level > 1;
        for (let j = i + 1; no && j < parts.length && parts[j].level > p.level; j++) if (items.has(parts[j].key)) no = false;
      } else no = isEx(p) && (l === '必抄' || lone(p));     /* 例题：只看必抄时不显示；题型下面单独的题目，按标签看时都不显示 */
      if (no) off.add(p.key);
    });
    return { items, off, row: lab => lab === l };
  }

  return { md, part, one, line, tex, symbols, strip, chip, refs, refsOf, tikzPre, toCP, fromCP, readSpan, readingRaw,
    isEx, lone, isItem, hidesAnswer, own, KINDS, isKind, CODE, deep, nest, cardRoles, readingName, regions, toc, tocName, target, keep, esc, LABELS };
}
root.MdRender = { make, esc };
if (typeof module !== 'undefined') module.exports = { make, esc };
})(typeof window !== 'undefined' ? window : globalThis);
