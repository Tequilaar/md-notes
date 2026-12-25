/* node tests/render.test.js —— 只测渲染层：位置必须和原文逐字对上 */
const path = require('path'), S = path.join(__dirname, '..', 'static');
const mdit = require(S + '/markdown-it/markdown-it.umd.min.js'), katex = require(S + '/katex/katex.min.js');
const R = require(S + '/render.js').make(mdit, katex);
let bad = 0, n = 0;
const ok = (c, m) => { n++; if (!c) { bad++; console.log('FAIL', m); } };
const un = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&amp;/g, '&');
/* 每个带位置的普通文字 span，都要和原文那一截完全相同 */
function verify(raw, o, name) {
  const { head, body } = R.part(raw, o);
  let k = 0;
  for (const m of (head + body).matchAll(/<span data-s="(\d+)" data-e="(\d+)">([^<]*)<\/span>/g)) { k++; ok(raw.slice(+m[1], +m[2]) === un(m[3]), `${name}: ${m[3]} ≠ ${raw.slice(+m[1], +m[2])}`); }
  for (const m of (head + body).matchAll(/class="tex[^"]*" data-s="(\d+)" data-e="(\d+)" data-c="(\d*)" data-t="([^"]*)"/g)) {
    k++; ok(/^\$/.test(raw.slice(+m[1], +m[2])) && /\$$/.test(raw.slice(+m[1], +m[2])), `${name}: 公式边界 ${raw.slice(+m[1], +m[2])}`);
    if (m[3]) ok(raw.substr(+m[3], un(m[4]).length) === un(m[4]), `${name}: 公式内容 ${m[4]}`);
  }
  ok(!/class="nopos"/.test(head + body), `${name}: 有字没有位置 ` + (/class="nopos">([^<]*)/.exec(head + body) || [])[1]);
  return { html: head + body, k, head, body };
}
const F = ['\\neg\\forall x\\,P(x)\\equiv\\exists x\\,\\neg P(x)', 'A\\Rightarrow B\\equiv\\neg A\\lor B', 'P(A\\mid B)=P(A,B)/P(B)', 'x_1+x_2\\neq y^2', '\\forall x\\,(S(x)\\Rightarrow H(x))', 'KB\\models\\alpha', 'a\\le b\\ge c', '\\text{Wert}\\in\\mathbb{R}', '\\mathrm{pop}(x)', 'P(x_{t+1})', '\\alpha\\land\\beta', 'x\\notin M', "f'(x)", '\\{a,b\\}', 'U(s)\\leftarrow R(s)', '\\gamma\\max_a Q', '\\neg(\\neg P(x)\\land\\neg Q(x))'];
let sel = 0; for (const f of F) { const s = R.symbols(f); if (s) { sel++; for (const t of s) ok(t.g.length > 0 && !/\s$/.test(f.slice(t.s, t.e)), f); } else console.log('  只能整条选：', f); }
ok(sel >= 15, '能单选符号的公式太少 ' + sel);
ok(R.symbols('\\frac{a}{b}') === null, '分数只能整条选');
const t1 = '### L-02 把 $\\neg$ 往里推 ###\n标签：待定\n\n看到「不是」 a \\* b **粗 体** 和 `x|y` [z](http://a.b)z &amp; *i*\n第二行 2*3*4 _q_ <br> x ** y == z ==高亮 $x$== 末\n\n> 1. 引用 $a_1$ 里\n>    第二行 **粗**\n\n| 名 | 式 | 标签 |\n|---|---|---|\n| 否定 | $\\neg A$ c\\|d | |\n| b | $P(a\\|b)$ | 必抄 |\n\n$$\nx = 1 \\\\\ny\n$$\n\n- [ ] 任务 $z$\n- [x] 好\n\n```py\ndef f(): # 注释\n  return 1\n```\n';
const v = verify(t1, { level: 3, label: '待定' }, 't1');
ok(!v.html.includes('标签：'.concat('待定\n')) && !/>标签：待定</.test(v.body), '标签行不该显示成正文');
ok((v.body.match(/class="chip/g) || []).length === 2, '公式表两行各有一个标签按钮');
ok(/data-lab="待定"/.test(v.body) && /data-lab="必抄"/.test(v.body), '行标签');
ok(/<mark>/.test(v.body) && /☐/.test(v.body) && /☑/.test(v.body), '高亮和任务');
const w = R.part('甲乙丙丁 $x$ 戊\n', { ins: [{ at: 2, html: '<ins>新</ins>' }, { at: 8, html: '<ins>二</ins>' }] });
ok(/乙<\/span><ins>新<\/ins><span[^>]*>丙/.test(w.body), '建议插在选中的字后面 ' + w.body); ok(/<\/span><ins>二<\/ins>/.test(w.body) && !w.left, '建议插在公式后面');
for (const x of ['<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '<a href="javascript:alert(1)">x</a>', '[x](javascript:alert(1))', '<span style="color:red;background:url(http://x)">a</span>', '<svg onload=alert(1)>', '<iframe src=x></iframe>', '![x](http://evil/a.png)', '$\\href{javascript:alert(1)}{x}$', '<div onclick="x">\n\n<b onmouseover=x>'])
  ok(!/<script|<iframe|<svg|\son\w+=|href="javascript|url\(|src="http/i.test((R.one(x).replace(/title="[^"]*"/g, '').replace(/data-t="[^"]*"/g, '').match(/<[^>]*>/g) || []).join('')), '不该放行：' + x + ' → ' + R.one(x).slice(0, 200));
ok(!/tex/.test(R.one('价格 $5 和 $6 块')), '钱数不是公式'); ok(/class="tex/.test(R.one('看$x$的')), '紧挨中文的公式');
/* 审查找到的问题 */
const D = { '\\sum_{i=1}^n x_i': '\\sum', 'U(s)=R(s)+\\gamma\\max_a\\sum_{s\'}P(s\'\\mid s,a)U(s\')': '\\max', 'P(e)=\\sum_h P(e,h)': '\\sum' };
for (const [f, want] of Object.entries(D)) { const s = R.symbols(f, true); ok(s && s.some(t => f.slice(t.s, t.e) === want), '单独成行的公式里能选到 ' + want); if (s) { const g = { '\\sum': '∑', '\\max': 'max' }[want]; ok(s.find(t => t.g === g) && f.slice(s.find(t => t.g === g).s, s.find(t => t.g === g).e) === want, '选到的就是 ' + want); } }
const nop = s => /class="nopos"/.test(s), pl = R.part('Zweiter Absatz $$x+y$$ danach folgt Text\n').body;
ok(!/<div/.test(pl) && /<\/p>/.test(pl), '段落中间的 $$ 不拆开段落');
for (const x of ['**a**`offen und dann viel Text', 'Dann <https://www.example.org/path> weiter', '- lange erste Zeile\n\tzweite Zeile wichtig', '**注意：**这里，再看**第二处**的']) ok(!nop(R.part(x).body), '每个字都有位置：' + x);
ok((R.one('**注意：**这里，再看**第二处**的').match(/<strong>/g) || []).length === 2 && !R.one('**注意：**这里').includes('**'), '中文标点旁边的粗体');
const vis = s => un(R.one(s).replace(/<[^>]*>/g, ''));
ok(vis('[注]: 这一步不能省略，考试会考').includes('考试会考'), '像链接定义的一行也看得见'); ok(vis('| a | b |\n|---|---|\n| eins | zwei | dritte Zelle |').includes('dritte Zelle'), '多出来的格子看得见');
ok(vis('Für 0<p und q>1 gilt').includes('p und q'), '大小比较不是标签'); ok(vis('甲 <!-- 没关\n\n乙').includes('乙'), '没关的注释不吞掉后面');
ok(R.one('$$\na=1\n$$.\n\nMittel\n\n$$\nb=2\n$$').match(/class="tex disp"/g).length === 2, '「$$.」收尾不影响后面');
ok(/标签：必抄 因为/.test(vis('x\n') + un(R.part('### L-01 x\n标签：必抄 因为老师说\n', { level: 3, label: '待定' }).body.replace(/<[^>]*>/g, ''))), '标签行后面写了话就照样显示');
ok(!nop(R.part('a\rb\r\rc <b>x</b>\n\n<div>\ny\n</div>\n').body), '单独的回车符');
ok(/data-s="0" data-e="7"/.test(R.part('![a][b] x\n\n[b]: images/a.png\n', { refs: R.refs('[b]: images/a.png') }).body), '引用式图片有位置');
/* 真实笔记（只读）：参数里给文件 */
const fs = require('fs'), split = t => { const out = []; let cur = '', fence = null; for (const l of t.split(/(?<=\n)/)) { const f = /^[ \t]*(`{3,}|~{3,})(.*)$/m.exec(l); if (fence) { if (f && f[1][0] === fence[0] && f[1].length >= fence.length && !f[2].trim()) fence = null; } else if (f) fence = f[1]; else if (/^ {0,3}#{1,6}[ \t]/.test(l)) { out.push(cur); cur = ''; } cur += l; } out.push(cur); return out; };
for (const f of process.argv.slice(2)) {
  const before = bad, t = fs.readFileSync(f, 'utf8').replace(/\r\n/g, '\n'); let k = 0, t0 = Date.now(), tx = 0, sy = 0, er = 0;
  for (const p of split(t)) { const r = verify(p, { level: /^ {0,3}#/.test(p) ? 2 : 0 }, path.basename(f)); k += r.k; er += (r.html.match(/class="bad"/g) || []).length; for (const m of r.html.matchAll(/data-t="([^"]*)"/g)) { tx++; if (R.symbols(un(m[1]))) sy++; } }
  console.log(`${path.basename(f)}：${k} 处位置，${tx} 条公式（${sy} 条能单选符号，${er} 条报错），${Date.now() - t0} ms，${bad - before} 处不符`);
}
console.log(`${n} 项检查，${bad} 项不对`); process.exit(bad ? 1 : 0);
