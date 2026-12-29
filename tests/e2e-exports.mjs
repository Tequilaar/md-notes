/* 对照阅读页、独立文件和打印结果。 */
import fs from 'node:fs';
import { sleep } from './browser.mjs';

export async function exports({
  b, step, check, text, cli, load5, load3, fid,
}) {
  const { ev, click, shot } = b;

  /* ---- 导出：一个自己就能看的 .html。打开它不该报错，也不该去任何地方取东西 ---- */
  const exDir = () => b.tmp + '/data/exports', exFile = n => fs.readFileSync(exDir() + '/' + n, 'utf8');
  const openFile = async f => { await b.send('Network.enable'); b.errs.length = 0; b.reqs.length = 0; await b.go('file://' + f); await sleep(300); };
  const quiet = f => b.reqs.every(u => u === 'file://' + encodeURI(f) || u === 'file://' + f || u.startsWith('data:'));
  /* PDF：有几页、纸多大（pt）。Chrome 做的 PDF 里每一页有一行 /Type /Page 和一个 /MediaBox */
  const pdfPages = buf => (buf.toString('latin1').match(/\/Type \/Page(?!s)/g) || []).length, pdfPaper = buf => (/\/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]/.exec(buf.toString('latin1')) || []).slice(1).map(x => Math.round(+x));
  /* 打印的样子下：哪些表格、公式、代码、图伸出了自己那一栏（里面东西的右边过了它自己的右边），或者伸出了纸 */
  const OVER = `(()=>{const out=[];for(const e of document.querySelectorAll('#doc .mb, #doc .tw, #doc pre, #doc img, #doc figure')){const box=e.getBoundingClientRect();let r=box.right;for(const x of e.querySelectorAll('.katex-base, table, svg, code'))r=Math.max(r,x.getBoundingClientRect().right);if(r>box.right+1.5||box.right>document.documentElement.clientWidth+1.5)out.push([e.className,Math.round(box.left),Math.round(box.right),Math.round(r)])}return out})()`;
  /* 页面上按标签看时显示的标题和表格行；导出的文件里的标题和表格行。两边应该一样 */
  const shownOnPage = `(()=>{const vis=e=>!e.closest('.off')&&!e.closest('.exs[hidden]');return{heads:[...document.querySelectorAll('#doc .pt > .hd > :is(h1,h2,h3,h4,h5,h6)')].filter(vis).map(e=>e.textContent),rows:[...document.querySelectorAll('#doc tr[data-lab]')].filter(vis).map(r=>[...r.cells].filter(c=>!c.classList.contains('lc')).map(c=>c.textContent).join('|'))}})()`;
  const shownInFile = h => ev(`(()=>{const d=new DOMParser().parseFromString(${JSON.stringify(h)},'text/html');return{heads:[...d.querySelectorAll('#doc .pt > .hd > :is(h1,h2,h3,h4,h5,h6)')].map(e=>e.textContent),rows:[...d.querySelectorAll('#doc tbody tr')].filter(r=>r.querySelector('td.lc')).map(r=>[...r.cells].filter(c=>!c.classList.contains('lc')).map(c=>c.textContent).join('|'))}})()`);
  const sameAsPage = async what => {
    for (const l of ['必抄', '待定', '可删']) {
      await click('#live .seg button', l); await sleep(250);
      const page = await ev(shownOnPage), j = await b.api('/api/export', { f: fid(), only: l, solutions: 'show' }), file = await shownInFile(exFile(j.name));
      check(`${what}：只导出「${l}」，留下的标题和页面上按标签看的一样`, page.heads.length > 1 && JSON.stringify(page.heads) === JSON.stringify(file.heads), [page.heads, file.heads]);
      check(`${what}：只导出「${l}」，带标签的表格里留下的行也一样`, JSON.stringify(page.rows) === JSON.stringify(file.rows), [page.rows, file.rows]);
    }
    await click('#live .seg button', '全部'); await sleep(200);
  };
  await step('export', async () => {
    await b.size(1240); await load3('导出'); const before = b.read(), beside = fs.readdirSync(b.course), raw = (await b.doc()).parts.find(p => p.key === 'L-02').raw, at = (a, z) => { const s = raw.indexOf(a); return [s, z ? raw.indexOf(z, s) + z.length : s + a.length]; };
    for (const [a, z] of [['L-02 把'], ['每个量词都要变'], ['是不是', '，不能'], ['A\\land\\neg B'], ['$x_1^2$'], ['\\forall']]) { const [s, e] = at(a, z); await b.api('/api/comment', { f: fid(), unit: 'L-02', text: '', mark: true, start: s, end: e }); }
    await b.go(b.url); await sleep(500);
    const pageMarks = await ev(`__mdnote.S.hl.map(m=>__mdnote.ranges(m.unit,m.s,m.e).map(r=>r.toString().replace(/\\u200b/g,'')).join(''))`);
    check('页面上六处标记都找得到字', pageMarks.length === 6 && pageMarks.every(t => t.length > 0), pageMarks);
    /* 页面：更多 › 导出… */
    await click('#live .seg button', '待定'); await sleep(200); await click('#bar button', '更多'); await click('.menu button', '导出…'); await sleep(200);
    check('导出的小表单：条目、解答、打印、例题、标记、PDF', await ev(`(()=>{const m=document.querySelector('.menu.form');return !!m&&m.getAttribute('role')==='dialog'&&m.querySelectorAll('.seg').length===3&&m.querySelectorAll('input[type=checkbox]').length===3&&m.textContent.includes('批注不在里面')})()`), await text('.menu.form'));
    check('条目先跟着现在按哪个标签看', await ev(`document.querySelector('.menu.form .seg button.on').textContent`) === '待定'); await shot('n1-export-form');
    check('打印可以选一到四栏（和命令行的 --columns 一样）', await ev(`[...document.querySelectorAll('.menu.form .seg')][2].textContent`) === '一栏两栏三栏四栏', await ev(`[...document.querySelectorAll('.menu.form .seg')].map(e=>e.textContent)`));
    await click('.menu.form .seg button', '全部'); await click('.menu.form label', '把我做的标记画成底色'); await click('.menu.form .seg button', '两栏');
    check('点了以后选上了', await ev(`[...document.querySelectorAll('.menu.form .seg button.on')].map(e=>e.textContent).join()+document.querySelectorAll('.menu.form input:checked').length`) === '全部,收着,两栏2');
    await click('.menu.form button', '导出'); let t = ''; for (let i = 0; i < 100 && !t.includes('已导出'); i++) { await sleep(200); t = await text('#toast'); }
    const name = (/已导出：(.+\.html)/.exec(t) || [])[1]; check('页面说导出了，给了文件名', !!name && fs.existsSync(exDir() + '/' + name), t); check('表单收起来了', await ev(`!document.querySelector('.menu')`)); await shot('n2-exported');
    const katexPx = await ev(`getComputedStyle(document.querySelector('#doc .katex')).fontSize`);
    await b.send('Network.enable'); b.reqs.length = 0;
    await click('#toast button', '在访达里显示'); await sleep(400); check('「在访达里显示」不报错', !/出错|只能|没有这个/.test(await text('#toast')), await text('#toast'));
    check('点「在访达里显示」：真的去问了服务（测试里服务不真的打开访达）', b.reqs.filter(u => u.endsWith('/api/export/reveal')).length === 1, b.reqs);
    const rv = await b.api('/api/export/reveal', { name }); check('测试里不真的打开访达；指的是导出文件夹里的那个文件', rv.ok && rv.dry === true && rv.path === fs.realpathSync(exDir()) + '/' + name, rv);
    check('导出文件夹以外的不给显示', (await b.api('/api/export/reveal', { name: '../token' })).ok === false && (await b.api('/api/export/reveal', { name: b.file })).ok === false);
    check('导出不改 MD', b.read() === before); await click('#live .seg button', '全部');
    /* 打开导出的文件 */
    const file = exDir() + '/' + name; await openFile(file);
    check('打开导出的文件：控制台没有报错', b.errs.length === 0, b.errs); check('打开导出的文件：没有向任何地方取东西', b.reqs.length > 0 && quiet(file), b.reqs.filter(u => !u.startsWith('data:')));
    check('文件里没有脚本，也没有带事件的标签', await ev(`document.scripts.length===0&&[...document.querySelectorAll('*')].every(e=>[...e.attributes].every(a=>!/^on/i.test(a.name)))`));
    check('标题、目录、标签、公式、表格都在', await ev(`!!document.querySelector('#doc h1')&&document.querySelectorAll('nav.toc a').length>=4&&document.querySelectorAll('span.chip').length>=5&&document.querySelectorAll('.katex').length>=12&&document.querySelectorAll('#doc table').length===1&&document.querySelectorAll('.bad').length===0`));
    check('最上面一行写着文件、时间、版本，和「不含批注」', /^三级 导出\.md · \d{4}-\d\d-\d\d \d\d:\d\d 导出 · MD 批注 \d+\.\d+(?:\.\d+)?(?:rc\d+)? · .*打印时分 2 栏 · 带着我做的标记，不含批注$/.test(await text('.stamp')) && (await text('.stamp')).includes('MD 批注 '+(await b.api('/api/ping')).version+' · '), await text('.stamp'));
    check('公式和页面上一样大', await ev(`getComputedStyle(document.querySelector('#doc .katex')).fontSize`) === katexPx && parseFloat(katexPx) > 12, [katexPx, await ev(`getComputedStyle(document.querySelector('#doc .katex')).fontSize`)]);
    check('公式的字体在文件里，用上了', await ev(`document.fonts.ready.then(()=>[...document.fonts].every(f=>f.status!=='error')&&document.fonts.check('1em KaTeX_Main')&&document.fonts.check('italic 1em KaTeX_Math')&&getComputedStyle(document.querySelector('.katex .mathnormal')).fontFamily.startsWith('KaTeX_Math'))`));
    check('LaTeX 图直接画在文件里', await ev(`(()=>{const s=document.querySelector('figure.tikz svg');return !!s&&s.getBoundingClientRect().width>50&&s.querySelectorAll('path,use').length>3})()`));
    const fileMarks = await ev(`[...document.querySelectorAll('.hl')].filter(e=>!e.parentElement.closest('.hl')).map(e=>e.textContent.replace(/\\u200b/g,'')).join('')`);
    check('标记画在和页面上相同的字上', fileMarks === pageMarks.join(''), [fileMarks, pageMarks]);
    check('标记有底色', await ev(`getComputedStyle(document.querySelector('mark.hl')).backgroundColor`) !== 'rgba(0, 0, 0, 0)'); await shot('n3-file');
    check('解答收着，不用脚本也点得开', await ev(`(()=>{const d=[...document.querySelectorAll('details.pt')];return d.length===2&&d.every(x=>!x.open&&!x.querySelector('.in').checkVisibility()&&x.querySelector('summary').checkVisibility())})()`));
    await click('details.pt > summary'); await sleep(200); check('点一下标题：展开了', await ev(`document.querySelector('details.pt').open&&document.querySelector('details.pt .in').checkVisibility()&&document.querySelector('details.pt .katex').getBoundingClientRect().height>5`));
    await ev('scrollTo(0,0)'); await click('nav.toc a', 'P'); await sleep(300); check('点目录：跳到那一节', await ev(`(()=>{const e=document.querySelector(location.hash||'html'),r=e.getBoundingClientRect();return /^#sec-\\d+$/.test(location.hash)&&e.querySelector('h2').textContent==='P · Probability'&&scrollY>100&&r.top>=-2&&r.top<innerHeight-40})()`), await ev('[location.hash,scrollY]'));
    await b.size(375, 800); await sleep(300); check('手机上：整页不用左右滑', await ev(`document.documentElement.scrollWidth<=innerWidth&&document.body.scrollWidth<=innerWidth`), await ev(`[document.documentElement.scrollWidth,innerWidth]`));
    check('手机上：两边留得窄一点，表格的格子紧一点（导出自己的手机样式起作用了）', await ev(`(()=>{const w=getComputedStyle(document.querySelector('.wrap')),c=getComputedStyle(document.querySelector('#doc td'));return [w.paddingLeft,w.paddingRight,c.paddingLeft,getComputedStyle(document.querySelector('#doc h1')).fontSize].join()})()`) === '15px,15px,8px,21px', await ev(`(()=>{const w=getComputedStyle(document.querySelector('.wrap')),c=getComputedStyle(document.querySelector('#doc td'));return [w.paddingLeft,w.paddingRight,c.paddingLeft,getComputedStyle(document.querySelector('#doc h1')).fontSize].join()})()`));
    check('手机上：字没有缩小，标题没有被切掉', await ev(`parseFloat(getComputedStyle(document.querySelector('#doc p')).fontSize)>=15&&document.querySelector('#doc h1').getBoundingClientRect().right<=innerWidth`)); await shot('n4-phone', true);
    await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(200);
    check('打印：分两栏，行和图不拆到两页', await ev(`getComputedStyle(document.querySelector('#doc > div')).columnCount==='2'&&getComputedStyle(document.querySelector('#doc tr')).breakInside==='avoid'&&getComputedStyle(document.querySelector('figure.tikz')).breakInside==='avoid'&&getComputedStyle(document.body).backgroundColor==='rgb(255, 255, 255)'`));
    await b.send('Emulation.setEmulatedMedia', { media: '' }); await b.size(1240);
    check('打开和点来点去之后：还是没有报错，没有取过东西', b.errs.length === 0 && quiet(file), [b.errs, b.reqs.filter(u => !u.startsWith('data:'))]);
    /* PDF：后台的 Chrome，不出窗口 */
    const out = b.tmp + '/out.html', said = cli(['export', b.file, '-o', out, '--pdf', '--columns', '2']);
    check('mdnote export --pdf：多一份 PDF，解答在里面是展开的', fs.existsSync(out) && fs.readFileSync(b.tmp + '/out.pdf').subarray(0, 5).toString() === '%PDF-' && said.includes('PDF：' + b.tmp + '/out.pdf') && said.includes('PDF 里的解答是展开的'), said);
    check('PDF 的纸是 A4', pdfPaper(fs.readFileSync(b.tmp + '/out.pdf')).join('x') === '595x842', pdfPaper(fs.readFileSync(b.tmp + '/out.pdf')));
    check('导出的 HTML 自己不定纸张（谁印谁选）', !/@page\s*\{[^}]*size/.test(fs.readFileSync(out, 'utf8')));
    /* 这个驱动打开磁盘上的文件时，网络是关着的；回到页面又开了 */
    fs.writeFileSync(b.tmp + '/blank.html', '<!DOCTYPE html><meta charset="utf-8"><title>空的</title><p>空的</p>'); await openFile(b.tmp + '/blank.html');
    check('测试里打开磁盘上的文件时出不了网（想出去的那一下记得下来）', await ev(`fetch('http://127.0.0.1:${b.port}/api/ping',{mode:'no-cors'}).then(()=>'通',()=>'不通')`) === '不通' && b.reqs.some(u => u.endsWith('/api/ping')), b.reqs);
    check('MD 旁边没有多出文件（只多了批注记录，那是做标记时写的）', fs.readdirSync(b.course).filter(n => !beside.includes(n)).join() === '三级 导出.批注.jsonl', fs.readdirSync(b.course));
    /* 和页面上按标签看对得上：三级的和五级的小抄 */
    await b.go(b.url); await sleep(400); check('回到页面：网络又通了', (await ev(`fetch('/api/ping').then(r=>r.ok,()=>false)`)) === true); await sameAsPage('三级');
    await load5('导出'); await sameAsPage('五级');
    const j = await b.api('/api/export', { f: fid(), examples: false }); await openFile(exDir() + '/' + j.name);
    check('五级的小抄：不要例题，「题目」那一栏也不留；文内链接指得到', await ev(`!document.body.textContent.includes('D5-e1')&&![...document.querySelectorAll('h4')].some(h=>h.textContent==='题目')&&document.querySelector('#doc .deep')!==null&&[...document.querySelectorAll('#doc a[href^="#"]')].every(a=>document.querySelector(a.getAttribute('href')))&&document.querySelectorAll('#doc a[href^="#"]').length===2`));
    check('五级的小抄：没有报错，没有取过东西', b.errs.length === 0 && quiet(exDir() + '/' + j.name), b.errs);
  });
  await step('exportsafe', async () => {                      /* 坏样本：每一段都想运行点什么或者去外面取点什么 */
    const dir = b.course, png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAIAAAD91JpzAAAAEElEQVR4nGP4z8AARAwQCgAf7gP9i18U1AAAAABJRU5ErkJggg==', 'base64');
    fs.writeFileSync(dir + '/hostile.md', fs.readFileSync(new URL('./hostile.md', import.meta.url))); fs.writeFileSync(dir + '/ok.png', png); fs.writeFileSync(dir + '/fake.png', '<script>alert(1)</script>');
    fs.writeFileSync(dir + '/bad.svg', '<svg xmlns="http://www.w3.org/2000/svg" width="40" height="20" onload="window.pwned=2"><script>window.pwned=3</script><rect width="40" height="20" fill="#0a0"/><image href="https://evil.example/i.png" width="9" height="9"/><foreignObject width="9" height="9"><iframe xmlns="http://www.w3.org/1999/xhtml" src="https://evil.example/f"></iframe></foreignObject></svg>');
    const out = b.tmp + '/hostile.html', said = cli(['export', dir + '/hostile.md', '-o', out, '--solutions', 'show']); check('坏样本也导得出来', fs.existsSync(out) && said.startsWith('已导出：'), said);
    await openFile(out); await sleep(700);
    check('坏样本：控制台没有报错（没有东西被浏览器拦下，因为根本没写进去）', b.errs.length === 0, b.errs); check('坏样本：没有向任何地方取东西', b.reqs.length > 0 && quiet(out), b.reqs.filter(u => !u.startsWith('data:')));
    check('坏样本：什么都没有运行', await ev(`window.pwned===undefined&&document.scripts.length===0&&location.href.startsWith('file:')`));
    check('坏样本：没有带事件的标签，没有能取东西、能提交的标签', await ev(`[...document.querySelectorAll('*')].every(e=>[...e.attributes].every(a=>!/^on/i.test(a.name)))&&!document.querySelector('iframe,object,embed,form,input,button,link,base,video,audio,foreignObject,meta[http-equiv=refresh],[srcset],[style*="url("],[style*="fixed"]')`));
    check('坏样本：链接只剩网址、邮箱和文内的', await ev(`[...document.querySelectorAll('a[href]')].every(a=>/^(#sec-\\d+|https:\\/\\/example\\.org\\/|mailto:a@example\\.org$)/.test(a.getAttribute('href')))&&document.querySelectorAll('a[href]').length>=10`), await ev(`[...document.querySelectorAll('#doc a[href]')].map(a=>a.getAttribute('href'))`));
    check('坏样本：图片只剩放在文件里的三张，都画得出来（过了清单的 SVG 也是）', await ev(`(()=>{const i=[...document.images];return i.length===3&&i.every(x=>x.src.startsWith('data:image/')&&x.complete&&x.naturalWidth>0)})()`), await ev(`[...document.images].map(x=>[x.src.slice(0,30),x.naturalWidth])`));
    check('坏样本：没配对的标签只管得到自己那一条，后面的条目还在原位', await ev(`(()=>{const find=t=>[...document.querySelectorAll('#doc section.pt')].filter(s=>s.querySelector(':scope > .hd')?.textContent.includes(t)).pop();const m=find('N · 后面的'),n=find('N-01 后面的一条'),bad=find('M-03 没配对的标签');return !!m&&!!n&&!!bad&&n.parentElement.parentElement.parentElement===m&&m.parentElement.parentElement.parentElement===document.querySelector('#doc > div > section')&&!n.closest('details')&&!bad.contains(n)&&document.querySelector('.wrap').contains(n)&&n.getBoundingClientRect().height>20})()`));
    check('坏样本：写了的字都还看得见', await ev(`['window.pwned = 1','盖住整页的一层','[脚本](javascript:alert(20))','网上的图片，没有加载','图片没有放进来：/etc/passwd'].every(t=>document.body.innerText.includes(t))`)); await shot('n5-hostile', true);
  });
  await step('columns', async () => {                         /* 分栏打印：一栏里放不下的表格和公式不能压到旁边那一栏上、也不能伸到纸外面 */
    const src = b.course + '/wide.md'; fs.writeFileSync(src, fs.readFileSync(new URL('./wide.md', import.meta.url)));
    await b.size(695, 980);                                    /* A4 去掉页边，正文大约这么宽 */
    for (const n of [1, 2, 3, 4]) {
      const out = `${b.tmp}/wide${n}.html`; cli(['export', src, '-o', out, '--columns', String(n), '--solutions', 'show']);
      await openFile(out); await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(300);
      const st = await ev(`({cols:getComputedStyle(document.querySelector('#doc > div')).columnCount,n:document.querySelectorAll('#doc .mb, #doc .tw').length,wide:document.querySelectorAll('#doc .wide').length,span:[...document.querySelectorAll('#doc .wide')].every(e=>getComputedStyle(e).columnSpan==='all'&&e.getBoundingClientRect().width>document.querySelector('#doc').getBoundingClientRect().width-2),plain:[...document.querySelectorAll('#doc .mb:not(.wide), #doc .tw:not(.wide)')].every(e=>getComputedStyle(e).columnSpan==='none')})`), over = await ev(OVER);
      check(`分 ${n} 栏打印：表格、公式、代码都没有伸出自己那一栏`, st.n === 8 && st.cols === (n > 1 ? String(n) : 'auto') && over.length === 0, [st, over]);
      if (n === 1) { await b.send('Emulation.setEmulatedMedia', { media: '' }); continue; }
      check(`分 ${n} 栏打印：一栏放不下的几块横跨所有的栏，放得下的留在栏里`, st.wide === [0, 0, 4, 5, 5][n] && st.span && st.plain, st);
      check(`分 ${n} 栏打印：折得开的长公式留在栏里，折成了几行`, await ev(`(()=>{const m=document.querySelector('#doc .mb:not(.wide)'),tops=new Set([...m.querySelectorAll('.katex-html > .katex-base')].map(e=>Math.round(e.getBoundingClientRect().top)));return m.textContent.includes('以及')&&tops.size>1})()`));
      await shot('n7-columns-' + n, true);
      await ev(`document.querySelectorAll('#doc .wide').forEach(e=>e.classList.remove('wide'))`); await sleep(250);
      check(`分 ${n} 栏打印：不横跨的话确实放不下（这个量法量得出来）`, (await ev(OVER)).length >= 2, await ev(OVER));
      await b.send('Emulation.setEmulatedMedia', { media: '' });
    }
    /* 真的印成 PDF 看一眼：三栏，一页 A4，没有多出一页 */
    const said = cli(['export', src, '-o', b.tmp + '/wide-p.html', '--columns', '3', '--solutions', 'show', '--pdf']), pdf = fs.existsSync(b.tmp + '/wide-p.pdf') ? fs.readFileSync(b.tmp + '/wide-p.pdf') : Buffer.alloc(0);
    check('三栏的 PDF：A4，一页', pdfPaper(pdf).join('x') === '595x842' && pdfPages(pdf) === 1, [said, pdfPaper(pdf), pdfPages(pdf)]);
    await b.size(1240);
  });
  await step('print', async () => {                           /* 打印现在看到的这一页：只印正文；按标签看着时，印的是筛出来的，收起的都展开 */
    await b.size(1240); await load3('打印'); const shown = q => ev(`[...document.querySelectorAll(${JSON.stringify(q)})].map(e=>getComputedStyle(e).display!=='none'&&e.getClientRects().length>0)`);
    await click('#live .seg button', '待定'); await sleep(200); check('屏幕上：例题先收着', (await shown('[data-k="L-02"] .exb')).join() === 'false' && (await shown('[data-k="L-02e1"] > .in')).join() === 'false');
    await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(250);
    check('打印：顶栏、目录、批注栏、小按钮都不印', (await shown('#bar,#toc,#side,#bands,.tools,.fold,#toast')).every(x => !x));
    check('打印：筛掉的条目不印', (await shown('[data-k="L-01"],[data-k="L-03"],[data-k="P-01"]')).every(x => !x) && (await shown('[data-k="L-02"]')).join() === 'true');
    check('打印：筛出来的条目里，收着的例题和解答都展开', (await shown('[data-k="L-02"] .exb,[data-k="L-02e1"] > .in,[data-k="L-02e1/解答"] > .in,[data-k="L-02e2/解答"] > .in')).every(x => x), await shown('[data-k="L-02"] .exb,[data-k="L-02e1"] > .in,[data-k="L-02e1/解答"] > .in'));
    check('打印：白底黑字，正文占满纸宽', await ev(`getComputedStyle(document.body).backgroundColor==='rgb(255, 255, 255)'&&document.querySelector('#doc').getBoundingClientRect().width>innerWidth-60`), await ev(`[getComputedStyle(document.body).backgroundColor,document.querySelector('#doc').getBoundingClientRect().width,innerWidth]`));
    check('打印：表格的一行、图、单独成行的公式不拆到两页，标题不落在页尾', await ev(`['tr','figure','.mb'].every(q=>getComputedStyle(document.querySelector('#doc '+q)).breakInside==='avoid')&&getComputedStyle(document.querySelector('#doc .hd')).breakAfter==='avoid'`)); await shot('n6-print', true);
    await b.send('Emulation.setEmulatedMedia', { media: '' }); await click('#live .seg button', '必抄'); await sleep(200); await b.send('Emulation.setEmulatedMedia', { media: 'print' }); await sleep(250);
    check('打印只看必抄：表格里筛掉的行不印，例题不印', (await shown('[data-k="L-01"] tr[data-lab]')).join() === 'true,true,false' && (await shown('.exs')).every(x => !x) && (await shown('[data-k="L-02"]')).join() === 'false', await shown('[data-k="L-01"] tr[data-lab]'));
    /* 内容不满一页时只印一页：以前 body 至少占一屏，纸上多出一张白纸 */
    const one = Buffer.from((await b.send('Page.printToPDF', { printBackground: true, preferCSSPageSize: true, paperWidth: 8.27, paperHeight: 11.69 })).result.data, 'base64');
    check('打印只看必抄（内容不满一页）：只有一页，没有多印一张白纸', pdfPages(one) === 1, pdfPages(one));
    check('打印：单独成行的长公式可以折行，不伸到纸外面', await ev(`getComputedStyle(document.querySelector('#doc .katex-display > .katex')).whiteSpace`) === 'normal');
    await b.send('Emulation.setEmulatedMedia', { media: '' }); check('屏幕上：长公式还是在自己那一格里左右滑，不折行', await ev(`getComputedStyle(document.querySelector('#doc .katex-display > .katex')).whiteSpace`) === 'nowrap');
    await click('#live .seg button', '全部'); await sleep(200);
    check('回到屏幕：还是原来的样子', (await shown('#bar')).join() === 'true' && (await shown('[data-k="L-02"] .exb')).join() === 'false');
  });
}
