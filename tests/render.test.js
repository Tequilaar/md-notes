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
/* 属性写得再怪也不能卡死：以前同一串字有很多种切法，一行一百来个字就要算好几分钟 */
{
  const t0 = Date.now(), long = ['<p a=' + 'a=a'.repeat(40) + '"">', '<p ' + 'openx=1 '.repeat(40) + '"">', '<p a=' + 'a'.repeat(5000) + '"">', '<p ' + 'open'.repeat(2000) + '"">'];
  const child = require('child_process').spawnSync(process.execPath, ['-e', `const R=require(${JSON.stringify(S + '/render.js')}).make(require(${JSON.stringify(S + '/markdown-it/markdown-it.umd.min.js')}),require(${JSON.stringify(S + '/katex/katex.min.js')}));for(const x of ${JSON.stringify(long)})R.one(x+'\\n\\n乙');console.log('done')`], { timeout: 20000, encoding: 'utf8' });
  ok(child.stdout === 'done\n', '很怪的属性不会让页面卡死 ' + (Date.now() - t0) + ' ms');
  for (const [x, want] of [['<p align=center>', '<p>'], ['<div class="a" id=\'b\' width=50%>', '<div>'], ['<br/>', '<br>'], ['<br clear=all />', '<br>'], ['<ol reversed start=3>', '<ol>'], ['<details open>', '<details open>'], ['<td nowrap colspan = 2>', '<td>'],
    ['<span style="color:red">', '<span style="color:red">'], ['<font color=red size=2>', '<span style="color:red">']]) ok(R.one('甲' + x + '乙').includes(want), '平常的属性照旧：' + x + ' → ' + R.one('甲' + x + '乙'));
  ok(/<img[^>]* data-p="a\.png\?x=1"/.test(R.one('<div>\n<img src=a.png?x=1 width=50%>\n</div>')), '没有引号的地址里可以有等号');
}
/* ---- 页面和导出共用的几条规则：哪一段是什么、放在谁下面、按标签看时留下什么、目录列什么、链接指到哪里 ---- */
{
  const P = (key, level, title, label, id) => ({ key, level, title, label: label || null, id: id === undefined ? (/^[A-Z]{1,3}\d{0,2}-(?:\d+e\d+|e\d+|\d+)/.exec(title) || [''])[0] : id, raw: '#'.repeat(level) + ' ' + title + '\n' });
  /* 五级的小抄：模块 → 题型 → 分类 → 条目；题目是题型下面单独的例题 */
  const deep = [
    P('front', 0, ''), P('T', 1, 'Test'), P('T/A', 2, 'A · 甲'), P('T/A/A1', 3, 'A1 · 题型一'), P('T/A/A1/知识点', 4, '知识点'), P('A1-01', 5, 'A1-01 表', '必抄'), P('A1-02', 5, 'A1-02 只是待定', '待定'),
    P('T/A/A1/题目', 4, '题目'), P('A1-e1', 5, 'A1-e1 一道题'), P('A1-e1/解答', 6, '解答'),
    P('T/B', 2, 'B · 乙'), P('T/B/B1', 3, 'B1 · 题型二'), P('T/B/B1/易错', 4, '易错'), P('B1-01', 5, 'B1-01 可删的', '可删'), P('B1-02', 5, 'B1-02 没写标签'),
  ];
  const rows = { 'A1-01': ['必抄', '可删'], 'A1-02': ['待定', '待定'] }, rowsOf = p => rows[p.key] || [];
  const off = l => [...R.keep(deep, l, rowsOf).off].sort().join(' '), shown = l => [...R.keep(deep, l, rowsOf).items].sort().join(' ');
  ok(R.isItem(deep[5]) && !R.isItem(deep[8]) && R.isEx(deep[8]) && R.lone(deep[8]) && !R.lone({ id: 'L-02e1' }) && R.isEx({ id: 'L-02e1' }) && R.hidesAnswer(deep[9]) && !R.hidesAnswer({ title: '解答方法' }) && R.isKind(deep[4]) && !R.isKind(deep[3]), '哪一段是什么');
  ok(shown('必抄') === 'A1-01', '必抄：有带标签的行，就看有没有一行对得上 ' + shown('必抄'));
  ok(shown('可删') === 'A1-01 B1-01', '可删：表里有一行可删的条目也算；自己标着可删的算 ' + shown('可删'));
  ok(shown('待定') === 'A1-02 B1-02', '待定：没写标签的条目算待定；A1-01 的行没有一行是待定，不算 ' + shown('待定'));
  ok(off('必抄') === ['A1-02', 'A1-e1', 'B1-01', 'B1-02', 'T/A/A1/题目', 'T/B', 'T/B/B1', 'T/B/B1/易错', 'front'].sort().join(' '), '必抄：没有要显示的条目的模块、题型、分类都不显示；全文的名字一直在 ' + off('必抄'));
  ok(off('待定').split(' ').includes('A1-e1') && off('待定').split(' ').includes('T/A/A1/题目') && !off('待定').split(' ').includes('T/B'), '按标签看时，题型下面的题目都不显示 ' + off('待定'));
  ok(R.keep(deep, '必抄', rowsOf).row('必抄') && !R.keep(deep, '必抄', rowsOf).row('可删'), '表格里只留对得上的行');
  ok([...R.keep(deep, '待定', null, new Set(['B1-01'])).off].includes('A1-02') && ![...R.keep(deep, '待定', null, new Set(['B1-01'])).off].includes('B1-01'), '页面点筛选时定下来的那些条目，之后照着它算');
  /* 三级的小抄：条目下面的例题放进「例题 N 道」，只看必抄时不显示 */
  const flat = [P('T', 1, 'Test'), P('T/L', 2, 'L · 甲'), P('L-01', 3, 'L-01 条目', '待定'), P('L-01e1', 4, 'L-01e1 例题'), P('L-01e1/解答', 5, '解答'), P('L-01/注', 4, '注'), P('L-02', 3, 'L-02 另一条', '必抄')];
  ok([...R.keep(flat, '必抄', () => []).off].sort().join(' ') === 'L-01 L-01e1' && [...R.keep(flat, '待定', () => []).off].sort().join(' ') === 'L-02', '三级：必抄不带例题，别的标签带 ' + [...R.keep(flat, '待定', () => []).off]);
  const at = R.nest(flat, true);
  ok(at.map(a => a.up).join() === '-1,0,1,2,3,2,1' && at.map(a => +a.ex).join('') === '0001000', '谁放在谁下面 ' + at.map(a => a.up + (a.ex ? 'e' : '')).join());
  ok(R.nest(flat, false).every(a => !a.ex) && R.nest(deep, true).every(a => !a.ex), '不是小抄、或者是题型下面单独的题目：不进「例题 N 道」');
  ok(R.deep(deep, true) && !R.deep(flat, true) && !R.deep(deep, false), '五级还是三级');
  const t5 = R.toc(deep, true), t3 = R.toc(flat, true);
  ok(t5[0].name && t5[0].d === 0 && t5.filter(r => r.d < 2 && !r.name).map(r => r.p.key).join() === 'T/A,T/A/A1,T/B,T/B/B1' && t5.some(r => r.p.key === 'A1-01' && r.d === 3) && !t5.some(r => r.p.key === 'A1-e1/解答'), '五级的目录 ' + t5.map(r => r.p.key + ':' + r.d).join());
  ok(t3.map(r => r.p.key + ':' + r.d).join() === 'T:0,T/L:0,L-01:1,L-02:1', '三级的目录不列例题 ' + t3.map(r => r.p.key + ':' + r.d).join());
  ok(JSON.stringify(R.tocName(deep[3])) === '{"code":"A1","text":"题型一"}' && JSON.stringify(R.tocName(deep[5])) === '{"code":"","text":"表"}' && R.tocName({ title: '随便', id: '' }).text === '随便', '目录里一行写什么');
  ok(R.target(deep, 'a1-01') === deep[5] && R.target(deep, 'A1') === deep[3] && R.target(deep, 'a1 · 题型一') === deep[3] && R.target(deep, '没有') === null, '文内链接指到哪一段');
  ok(R.line('**粗** $x$') .startsWith('<strong>') && !/data-[se]=/.test(R.line('**粗** $x$')), '一行字不带位置');
  ok(R.fromCP('a😀b', 2) === 3 && R.toCP('a😀b', 3) === 2 && R.fromCP('abc', 2) === 2, '字数和 UTF-16 位置互换');
  ok(R.tikzPre([{ raw: '```tikz preamble\n\\usetikzlibrary{x}\n```\n' }, { raw: '~~~tikz preamble\nB\n~~~\n' }]) === '\\usetikzlibrary{x}\nB' && Object.keys(R.refsOf([{ raw: '[a]: https://example.org\n' }])).length === 1, '全文的 tikz 前言和引用式链接');
}

/* v2 使用服务给出的对象种类和码点范围。测试不读写真实文件。 */
{
  const raw = '### Q-e2 🛠 Return\n\n起点🎯 $x_1$。\n\n$$\ny_2\n$$\n\n- 主知识点：A1-01\n- 关联：B1-01\n';
  const base = 130, pos = s => base + R.toCP(raw, raw.indexOf(s));
  const obj = {id:'Q-e2',kind:'synthesis',valid:true,range:[base,base+[...raw].length],
    prompt_range:[pos('起点'),pos('\n\n- 主知识点')], meta_range:[pos('- 主知识点'),base+[...raw].length-1]};
  const a = verify(raw, {level:3,object:obj}, 'v2 综合题');
  ok(!a.body.includes('主知识点') && !a.body.includes('B1-01') && a.body.includes('起点'), '只隐藏关系尾行');
  ok(a.body.includes('data-s="'+raw.indexOf('$x_1$')+'"') && a.body.includes('data-s="'+raw.indexOf('$$')+'"'), '行内和块级公式在原文中的位置');
  for(const meta_range of [null,[1,3],[base+50,base+999],[base+4,base+1]]) {
    ok(R.part(raw,{level:3,object:{...obj,meta_range}}).body.includes('主知识点'),'坏范围不隐藏 '+meta_range);
  }
  const span = R.readSpan?.(raw,obj,obj.prompt_range);
  ok(span && raw.slice(...span)==='起点🎯 $x_1$。\n\n$$\ny_2\n$$', '题干按码点换算');
  ok(!R.readSpan?.(raw,obj,[base,base+999]), '超界切片拒绝截断');
  const ps = [['point','A1-01','A1-01 位移',4],['single','A1-01e1','A1-01e1 Move',5],
    ['answer','a','解答',6],['attempt','b','我的做法',6],['method','A1-01/A1-m1 方法','A1-m1 方法',5],
    ['synthesis','Q-e2','Q-e2 Return',3],['entry','附录/APP-a1 表','APP-a1 表',3]].map(([kind,key,title,level])=>({kind,key,title,level}));
  const by_key = Object.fromEntries(ps.map(p=>[p.key,{kind:p.kind,valid:true,id:p.title.split(' ')[0]}]));
  const view = {schema:'v2',by_key,by_id:{'A1-m1':ps[4].key,'APP-a1':ps[6].key},duplicates:['A1-01']};
  const roles = R.cardRoles(ps,false,R.nest(ps,false),view);
  ok(roles.get('A1-01e1').badge==='例题' && R.readingName(ps[1],roles)==='例题 · A1-01e1 Move','题卡和查找称例题');
  ok(roles.get('Q-e2').badge==='综合题','综合题不改名');
  for(const p of ps) ok(roles.get(p.key)?.kind === p.kind, '明确角色 '+p.kind);
  const names = R.toc(ps,false,view).map(r=>r.p.key);
  ok(names.includes('Q-e2') && names.includes('A1-01e1') && !names.includes('a') && !names.includes('b'),'目录只收题目');
  for(const id of ['A1-m1','APP-a1']) ok(R.target(ps,id,view)?.key===view.by_id[id], '编号跳转 '+id);
  for(const id of ['A1-01','a1-m1','A1-m1 方法','__proto__']) ok(!R.target(ps,id,view),'不猜测 '+id);
  ok(R.target(ps,'A1-m1 方法')===ps[4], '旧稿仍可按标题跳转');
}

/* 真实笔记（只读）：参数里给文件 */
const fs = require('fs'), split = t => { const out = []; let cur = '', fence = null; for (const l of t.split(/(?<=\n)/)) { const f = /^[ \t]*(`{3,}|~{3,})(.*)$/m.exec(l); if (fence) { if (f && f[1][0] === fence[0] && f[1].length >= fence.length && !f[2].trim()) fence = null; } else if (f) fence = f[1]; else if (/^ {0,3}#{1,6}[ \t]/.test(l)) { out.push(cur); cur = ''; } cur += l; } out.push(cur); return out; };
for (const f of process.argv.slice(2)) {
  const before = bad, t = fs.readFileSync(f, 'utf8').replace(/\r\n/g, '\n'); let k = 0, t0 = Date.now(), tx = 0, sy = 0, er = 0;
  for (const p of split(t)) { const r = verify(p, { level: /^ {0,3}#/.test(p) ? 2 : 0 }, path.basename(f)); k += r.k; er += (r.html.match(/class="bad"/g) || []).length; for (const m of r.html.matchAll(/data-t="([^"]*)"/g)) { tx++; if (R.symbols(un(m[1]))) sy++; } }
  console.log(`${path.basename(f)}：${k} 处位置，${tx} 条公式（${sy} 条能单选符号，${er} 条报错），${Date.now() - t0} ms，${bad - before} 处不符`);
}
console.log(`${n} 项检查，${bad} 项不对`); process.exit(bad ? 1 : 0);
