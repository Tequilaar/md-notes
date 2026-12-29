/* 测试用的无头 Chrome 驱动：真的鼠标、真的键盘、真的粘贴事件。自己起一个临时服务，只碰临时文件夹。 */
import { spawn, execFileSync } from 'node:child_process'; import fs from 'node:fs'; import os from 'node:os'; import path from 'node:path'; import net from 'node:net';
export const HERE = path.dirname(new URL(import.meta.url).pathname), ROOT = path.dirname(HERE);
export const sleep = ms => new Promise(r => setTimeout(r, ms));
export async function boot({ shots, sheet } = {}) {
  const tmp = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'mdnote-e2e-'))), prof = tmp + '/chrome', course = tmp + '/课程 A', port = await new Promise(r => { const s = net.createServer().listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => r(p)); }); });
  fs.mkdirSync(course); fs.writeFileSync(course + '/Test_CheatSheet.md', sheet || fs.readFileSync(HERE + '/sample.md', 'utf8'));
  const env = { ...process.env, MDNOTE_DATA: tmp + '/data', MDNOTE_PORT: String(port), MDNOTE_OPEN_DRYRUN: '1', MDNOTE_BY: '' }, file = course + '/Test_CheatSheet.md';
  const cli = (args, input = '') => execFileSync(ROOT + '/mdnote.py', args, { env, input, encoding: 'utf8' });
  const url = cli(['open', '--no-browser', file]).trim();
  const ch = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new', '--remote-debugging-port=0', '--no-first-run', '--no-default-browser-check', '--user-data-dir=' + prof, 'about:blank'], { stdio: 'ignore' });
  let dp; for (let i = 0; i < 80 && !dp; i++) { await sleep(150); try { dp = fs.readFileSync(prof + '/DevToolsActivePort', 'utf8').split('\n')[0]; } catch { /* 还没起来 */ } }
  const t = (await (await fetch(`http://127.0.0.1:${dp}/json`)).json()).find(x => x.type === 'page'), ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise(r => ws.onopen = r);
  let id = 0; const wait = new Map(), errs = [], reqs = [];      /* reqs：页面发出的每个请求（先 send('Network.enable')），查导出的文件有没有去外面取东西 */
  ws.onmessage = e => { const m = JSON.parse(e.data); if (m.id) { wait.get(m.id)?.(m); wait.delete(m.id); } else if (m.method === 'Runtime.exceptionThrown') errs.push(m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); else if (m.method === 'Log.entryAdded' && m.params.entry.level === 'error') errs.push(m.params.entry.text + ' ' + (m.params.entry.url || '')); else if (m.method === 'Network.requestWillBeSent') reqs.push(m.params.request.url); };
  const send = (method, params = {}) => new Promise(r => { const i = ++id; wait.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  const ev = async x => { const r = await send('Runtime.evaluate', { expression: x, returnByValue: true, awaitPromise: true, userGesture: true }); if (r.result.exceptionDetails) throw new Error(x.slice(0, 200) + '\n' + r.result.exceptionDetails.exception?.description); return r.result.result.value; };
  const mouse = (type, x, y, n = 1) => send('Input.dispatchMouseEvent', { type, x, y, button: 'left', buttons: type === 'mouseReleased' ? 0 : 1, clickCount: n });
  const b = { tmp, course, file, port, url, env, cli, send, ev, errs, reqs, sleep, read: () => fs.readFileSync(b.file, 'utf8'), write: s => fs.writeFileSync(b.file, s) };
  b.size = (w, h = 950) => send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 2, mobile: false });
  /* 打开磁盘上的文件（导出的 .html）时把网络整个关掉：就算哪天导出写坏了、文件要去外面取东西，测试里也出不去；想取的那一下照样记在 reqs 里，查得到 */
  let shut = false;
  b.go = async u => { const f = u.startsWith('file:'); if (f || shut) { await send('Network.enable'); await send('Network.setBlockedURLs', { urls: f ? ['http://*', 'https://*', 'ws://*', 'wss://*', 'ftp://*'] : [] }); shut = f; } await send('Page.navigate', { url: u }); await sleep(900); };
  // 验收原有的跨章连续阅读场景时，明确点进全文模式。分块默认入口另有 tests/blocks.mjs。
  b.full = async url => {
    await b.go(url);
    if (await ev("!!document.querySelector('.block-head')")) await b.click('.block-head button','回全文');
  };
  b.dark = v => send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-color-scheme', value: v ? 'dark' : 'light' }] });
  b.shot = async (n, full) => { if (!shots) return; const h = full ? await ev('Math.ceil(document.documentElement.scrollHeight)') : await ev('innerHeight'); const r = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: !!full, ...(full ? { clip: { x: 0, y: 0, width: await ev('innerWidth'), height: Math.min(h, 3000), scale: 1 } } : {}) }); fs.writeFileSync(`${shots}/${n}.png`, Buffer.from(r.result.data, 'base64')); };
  b.move = (x, y) => send('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y, buttons: 0 });
  b.drag = async (p, q) => { await b.move(p.x, p.y); await mouse('mousePressed', p.x, p.y); for (let i = 1; i <= 8; i++) await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: p.x + (q.x - p.x) * i / 8, y: p.y + (q.y - p.y) * i / 8, button: 'left', buttons: 1 }); await mouse('mouseReleased', q.x, q.y); await sleep(120); };
  b.at = async (x, y) => { await b.move(x, y); await mouse('mousePressed', x, y); await mouse('mouseReleased', x, y); await sleep(160); };
  /* 按 CSS 选择器（可带文字）点 */
  b.click = async (sel, text) => { const p = await ev(`(()=>{const e=[...document.querySelectorAll(${JSON.stringify(sel)})].find(e=>e.offsetParent!==null&&getComputedStyle(e).visibility!=='hidden'&&${text === undefined ? 'true' : `e.textContent.trim().startsWith(${JSON.stringify(text)})`});if(!e)return null;e.scrollIntoView({block:'nearest'});let r=e.getBoundingClientRect();if(r.top<60){scrollBy(0,r.top-120);r=e.getBoundingClientRect()}return{x:r.left+r.width/2,y:r.top+r.height/2}})()`); if (!p) throw new Error('点不到 ' + sel + ' ' + (text || '')); await b.at(p.x, p.y); };
  /* 用鼠标从第 nth 处文字 a 拖到文字 b 的末尾 */
  b.select = async (root, a, z = a, nth = 0) => {
    const p = await ev(`(()=>{const R=document.querySelector(${JSON.stringify(root)});const find=(s,n,from)=>{const w=document.createTreeWalker(R,4);let t,on=!from;while(t=w.nextNode()){if(!on){if(t===from[0])on=true;else continue}let i=t.data.indexOf(s,from&&t===from[0]?from[1]:0);while(i>=0){if(!n--)return[t,i];i=t.data.indexOf(s,i+1)}}return null};const A=find(${JSON.stringify(a)},${nth}),B=${a === z ? 'A' : `find(${JSON.stringify(z)},0,A)`};if(!A||!B)return null;A[0].parentElement.scrollIntoView({block:'center'});const r=document.createRange();r.setStart(A[0],A[1]);r.setEnd(A[0],A[1]+1);const p=r.getBoundingClientRect();r.setStart(B[0],B[1]+${z.length - 1});r.setEnd(B[0],B[1]+${z.length});const q=r.getBoundingClientRect();return{a:{x:p.left+.5,y:p.top+p.height/2},b:{x:q.right-.5,y:q.top+q.height/2}}})()`);
    if (!p) throw new Error('找不到文字 ' + a + ' … ' + z);
    await b.drag(p.a, p.b);
    return ev('getSelection().toString().replace(/\\u200b/g,"")');
  };
  // 直接操作编辑器的文本缓冲，避免测试把公式预览的 DOM 当成原文。
  b.readyEditor = async (sel='.live-editor') => {
    // 冷启动时先有纯文本输入框，离线模块加载后才有可派发事务的视图。
    const until=Date.now()+5500;
    while (Date.now()<until) {
      if (await ev(`!!document.querySelector(${JSON.stringify(sel)})?.editor?.view`)) return;
      await sleep(40);
    }
    throw Error('编辑器未就绪 '+sel+' '+JSON.stringify(errs));
  };
  b.buffer = (sel='.live-editor') => ev(`document.querySelector(${JSON.stringify(sel)})?.editor.value`);
  b.editText = async (text,sel='.live-editor') => {
    await b.readyEditor(sel);
    return ev(`(()=>{
      const v=document.querySelector(${JSON.stringify(sel)}).editor.view;
      v.dispatch({changes:{from:0,to:v.state.doc.length,insert:${JSON.stringify(text)}}});
    })()`);
  };
  b.type = async s => { await send('Input.insertText', { text: s }); await sleep(60); };
  b.key = async (key, mods = 0, code = key) => { const o = { key, code, modifiers: mods, windowsVirtualKeyCode: { Enter: 13, Escape: 27 }[key] || key.toUpperCase().charCodeAt(0) }; await send('Input.dispatchKeyEvent', { type: 'rawKeyDown', ...o }); await send('Input.dispatchKeyEvent', { type: 'keyUp', ...o }); await sleep(250); };
  b.paste = (w = 300, h = 90) => ev(`(async()=>{const c=document.createElement('canvas');c.width=${w};c.height=${h};const g=c.getContext('2d');g.fillStyle='#fff';g.fillRect(0,0,${w},${h});g.fillStyle='#234';g.font='30px sans-serif';g.fillText('¬P(x) ✓',14,55);const f=await new Promise(r=>c.toBlob(r));const d=new DataTransfer();d.items.add(new File([f],'image.png',{type:'image/png'}));(document.activeElement||document.body).dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}));await new Promise(r=>setTimeout(r,500));return 1})()`);
  b.api = async (p, body) => (await fetch(`http://127.0.0.1:${port}${p}`, body ? { method: 'POST', headers: { 'X-Mdnote-Token': fs.readFileSync(tmp + '/data/token', 'utf8'), 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {})).json();
  b.doc = async () => (await b.api('/api/doc?f=' + new URL(b.url).searchParams.get('f'))).doc;
  b.end = async () => { try { cli(['stop']); } catch { /* 已经停了 */ } ws.close(); ch.kill(); await sleep(400); fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }); };
  await send('Page.enable'); await send('Runtime.enable'); await send('Log.enable'); await b.size(1240); await b.go(url);
  // 同时启动多组时，必须等首次基线和页面都就绪，才允许外部写入样本。
  for (let i=0; i<100; i++) {
    if (await ev('!!window.__mdnote?.S.doc')) return b;
    await sleep(60);
  }
  await b.end();
  throw Error('首次打开未完成 '+errs.join(' '));
}
