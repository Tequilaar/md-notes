/* 在每个测试进程中创建一份。模块导入本身不启动服务或浏览器。 */
import fs from 'node:fs';
import { sleep } from './browser.mjs';

export function helpers(b) {
  const { ev, click } = b;
  const editing = async on => { if (await ev(`document.body.classList.contains('editing')`) !== on) await click('.edb'); await sleep(150); };
  const CMD = 4, cards = () => ev(`[...document.querySelectorAll('.card')].filter(e=>getComputedStyle(e).visibility!=='hidden'&&e.offsetHeight).length`);
  const text = s => ev(`document.querySelector(${JSON.stringify(s)})?.innerText||''`);
  const cli = (a, i) => { try { return b.cli(a, i); } catch (e) { return 'ERR ' + e.stderr; } };
  const orig = b.read(), last = async () => (await b.doc()).comments.at(-1);

  const deep = () => fs.readFileSync(new URL('./sample5.md', import.meta.url), 'utf8');
  const load5 = async (n, t = deep()) => { b.file = `${b.course}/五级 ${n}.md`; fs.writeFileSync(b.file, t); b.url = cli(['open', '--no-browser', b.file]).trim(); await b.full(b.url); await sleep(300); };      /* 每一步用自己的文件 */
  const load3 = async n => { b.file = `${b.course}/三级 ${n}.md`; fs.writeFileSync(b.file, fs.readFileSync(new URL('./sample.md', import.meta.url))); b.url = cli(['open', '--no-browser', b.file]).trim(); await b.go(b.url); await sleep(300); };
  const loadText = async (n, t) => { b.file = `${b.course}/${n}.md`; fs.writeFileSync(b.file, t); b.url = cli(['open', '--no-browser', b.file]).trim(); await b.full(b.url); await sleep(300); await ev(`window.__kd=[];addEventListener('keydown',e=>__kd.push(e.key+':'+e.defaultPrevented))`); b.errs.length = 0; };      /* __kd：每个按键最后有没有被页面用掉 */

  const fid = () => new URL(b.url).searchParams.get('f'), press = (q, t) => ev(`(e=>{if(!e)throw new Error('没有 ${t}');e.click()})([...document.querySelectorAll(${JSON.stringify(q)})].filter(e=>e.offsetParent).find(e=>e.textContent.trim().startsWith(${JSON.stringify(t)})))`);
  const put = (q, v) => ev(`(t=>{if(!t)throw new Error('没有 ${q.replace(/['"\\]/g, '')}');t.focus();t.value=${JSON.stringify(v)};t.dispatchEvent(new Event('input',{bubbles:true}))})(document.querySelector(${JSON.stringify(q)}))`), val = q => ev(`document.querySelector(${JSON.stringify(q)})?.value`), toastBtn = (a, t) => ev(`(e=>{if(!e)throw new Error('没有提示 ${a}');[...e.querySelectorAll('button')].find(x=>x.textContent==='${t}').click()})([...document.querySelectorAll('#toast > div')].reverse().find(e=>e.textContent.includes('${a}')))`);
  const log = () => { const f = b.file.replace(/\.md$/, '.批注.jsonl'); return fs.existsSync(f) ? fs.readFileSync(f, 'utf8').split('\n').filter(Boolean).map(l => JSON.parse(l)) : []; };
  const toastText = () => text('#toast');
  const tagsOn = sel => ev(`JSON.stringify([...document.querySelectorAll(${JSON.stringify(sel)})].map(e=>e.tagName==='BUTTON'?e.textContent+(e.getAttribute('aria-pressed')==='true'?'✓':''):e.textContent))`);

  const labOf = async k => (await b.doc()).parts.find(p => p.key === k).label, counts = async () => (await b.doc()).counts;
  /* 页面现在显示的：带标签按钮的标题就是条目；没被筛掉、看得见的算显示着 */
  const onPage = `(()=>{const vis=e=>!e.closest('.off')&&e.offsetHeight>0,chips=[...document.querySelectorAll('#doc .pt > .hd > .chip')];return{items:chips.filter(vis).length,rows:[...document.querySelectorAll('#doc tr[data-lab]')].filter(vis).length,own:Object.fromEntries(['必抄','待定','可删'].map(l=>[l,chips.filter(c=>c.textContent===l).length])),btn:[...document.querySelectorAll('#live .seg button')].map(b=>+b.dataset.n),drawn:[...document.querySelectorAll('#live .seg button')].map(b=>getComputedStyle(b,'::after').content.replace(/"/g,'')).join()}})()`;
  const rv = () => ev(`(()=>{const e=document.querySelector('#rv'),c=document.querySelector('.rvc'),v=__mdnote.S.rv,r=c&&c.getBoundingClientRect(),br=e.getBoundingClientRect();return{open:!e.hidden&&e.offsetHeight>0,text:(e.querySelector('.rvp')||{}).textContent||'',name:(e.querySelector('.rvn')||{}).textContent||'',cur:v.cur?v.cur.k+(v.cur.row===null?'':':'+v.cur.row):'',mark:c?(c.dataset.k||'tr:'+c.dataset.l.split(',')[0]):'',marks:document.querySelectorAll('.rvc').length,seen:!!r&&r.top>=40&&r.top<br.top-30,pressed:(document.querySelector('#live .rvb')||{getAttribute:()=>''}).getAttribute('aria-pressed'),asks:[...e.querySelectorAll('.rva')].map(a=>a.textContent)}})()`);
  const VK = { ' ': 32, ArrowLeft: 37, ArrowRight: 39, ArrowDown: 40, Escape: 27, Enter: 13 }, ALT = 1, CTRL = 2, SHIFT = 8;
  /* 向无头测试页发送按键。o.modifiers：按着哪个修饰键；o.autoRepeat：按住不放时连发的那种；o.wait：按完等多久 */
  const hit = async (k, o = {}) => { const base = { key: k, code: k === ' ' ? 'Space' : /^\d$/.test(k) ? 'Digit' + k : k, windowsVirtualKeyCode: VK[k] || k.toUpperCase().charCodeAt(0), modifiers: o.modifiers || 0 }; await b.send('Input.dispatchKeyEvent', { type: k.length === 1 && !o.modifiers ? 'keyDown' : 'rawKeyDown', ...base, ...(k.length === 1 && !o.modifiers ? { text: k } : {}), autoRepeat: !!o.autoRepeat }); await b.send('Input.dispatchKeyEvent', { type: 'keyUp', ...base }); await sleep(o.wait ?? 380); };
  const openBar = async () => { await click('#live button', '过标签'); await sleep(350); };
  const toastInner = () => ev(`document.querySelector('#toast').innerText`);
  /* 暂时拦住页面对版本变化的查询。要测「别处刚改过、这一页还不知道」，先让它问不出来 */
  const holdPolls = () => ev(`(()=>{const f=window.fetch;window.fetch=(u,o)=>/\\/api\\/(rev|wait)/.test(String(u))?f(u,o).then(r=>r.json()).then(j=>new Response(JSON.stringify({...j,rev:__mdnote.S.doc.rev}))):f(u,o);window.__free=()=>{window.fetch=f};
    // 让正在等候的旧请求也失效。新一轮查询会经过上面的拦截。
    window.dispatchEvent(new Event('online'));
  })()`);

  return {
    editing, CMD, cards, text, cli, orig, last,
    deep, load5, load3, loadText, fid, press, put, val, toastBtn,
    log, toastText, tagsOn, labOf, counts, onPage, rv,
    ALT, CTRL, SHIFT, hit, openBar, toastInner, holdPolls,
  };
}
