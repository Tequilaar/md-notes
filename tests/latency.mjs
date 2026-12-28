/* node tests/latency.mjs [每组次数] [条目数]。单独运行，避免整套回归争抢 CPU。 */
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {boot,sleep,ROOT} from './browser.mjs';

const n = Number(process.argv[2] || 20), size = Number(process.argv[3] || 48);
const sheet = ['---','format: cheatsheet-v1','---','','# 测试','','## L · 示范','',
  ...Array.from({length:size}, (_,i)=>[
    '### L-'+String(i+1).padStart(2,'0')+' 示范条目','标签：待定','',
    '本题只用自编数据做本机测试。'.repeat(7), '', '每个条目有一行公式 $x_1 + x_2 = 3$。',''
  ].join('\n'))].join('\n');
const b = await boot({sheet});
const {ev,send} = b;
const id = new URL(b.url).searchParams.get('f');
const py = `import sys,time,mdnote
notify = mdnote.notify
def measure(d):
    print("SAVED",time.time_ns()/1e6,flush=True)
    if sys.argv[1] != "fallback":
        notify(d)
mdnote.notify = measure
sys.exit(mdnote.main(sys.argv[2:]))`;
try {
  const post = (api,extra={}) => b.api('/api/'+api,{f:id,...extra});
  assert.ok((await post('practice/start')).ok);
  const c = await post('comment',{unit:'L-01',text:'示范批注'});
  assert.ok(c.ok);
  await ev('__mdnote.refresh()');
  await sleep(600);
  const target = await send('Target.createTarget',{url:'about:blank',newWindow:true});
  if (target.error) throw Error(target.error.message);
  await sleep(350);
  const status = await ev('[document.visibilityState,document.hasFocus()]');
  console.log(JSON.stringify({size,bytes:Buffer.byteLength(sheet),status}));
  assert.deepEqual(status,['visible',false]);
  await ev(`(()=>{
    const json=Response.prototype.json;
    Response.prototype.json=async function(){
      const value=await json.call(this), m=window.timing;
      if (m && /\\/api\\/(?:wait|rev)\\?/.test(this.url) && value.rev!==m.rev) m.signal??=Date.now();
      if (m && this.url.includes('/api/doc?') && value.doc?.rev!==m.rev) m.received??=Date.now();
      return value;
    };
    new MutationObserver(()=>{
      const m=window.timing, s=__mdnote.S;
      if(!m || !m.received || m.dom || s.doc.rev===m.rev) return;
      const score=document.querySelector('.score'), badge=document.querySelector('#sync-state');
      if(!badge || badge.hidden || !badge.offsetHeight || document.hidden || document.hasFocus()) return;
      if(m.what==='reply' ? !document.querySelector('#side')?.textContent.includes(m.expected)
         : !score?.offsetHeight || !score.title.endsWith('全轮 '+m.expected+' 分')) return;
      m.dom=Date.now();
      requestAnimationFrame(()=>requestAnimationFrame(()=>{m.frame=Date.now()}));
    }).observe(document.body,{subtree:true,childList:true,attributes:true});
  })()`);
  let index=0, score=0;
  async function one(what) {
    ++index;
    const reply = what==='reply';
    const expected = reply ? '更新-'+index+'-结束' : ++score;
    await ev(`window.timing={what:${JSON.stringify(what)},expected:${JSON.stringify(expected)},rev:__mdnote.S.doc.rev}`);
    const args = reply ? ['reply','--by','codex',b.file,c.id] : ['r2-attempt','--by','codex',b.file];
    const input = reply ? expected : JSON.stringify({source:'sample'+index,attempt_id:'id'+index,mode:'closed_book',
      units:[{unit:'L-01',result:'wrong'}],causes:[{unit:'L-01',cause_id:'err',parts:['a']}]});
    const start = Date.now();
    const out = execFileSync('python3',['-B','-c',py,what,...args],{env:b.env,encoding:'utf8',input,cwd:ROOT});
    const saved = Number(out.match(/SAVED (\S+)/)[1]);
    const t = await ev(`new Promise(resolve=>{
      const end=Date.now()+5500;
      function check(){ if(timing.frame || Date.now()>end)resolve(timing);else setTimeout(check,20); }
      check();
    })`);
    if(!t.frame) throw Error(JSON.stringify([t,b.errs,await ev("[document.querySelector('.score')?.title,document.querySelector('#sync-state')?.outerHTML,document.visibilityState,document.hasFocus()]")]));
    await sleep(65);
    const elapsed = Object.fromEntries(['signal','received','dom','frame'].map(k=>[k,Math.round(t[k]-saved)]));
    return {...elapsed, fromStart:t.frame-start};
  }
  await one('score');
  await one('reply');
  for(const what of ['score','reply','fallback']) {
    const samples=[];
    for(let i=0;i<(what==='fallback'?Math.min(n,10):n);i++) {
      // 后备检查每 1.25 秒一次。错开十个写入时点，避免每次都恰好在下一轮开始时写。
      if(what==='fallback') await sleep((i*7%10)*125);
      samples.push(await one(what));
    }
    const metrics={};
    for (const key of Object.keys(samples[0])) {
      const ms=samples.map(s=>s[key]).sort((a,b)=>a-b);
      assert.ok(ms.every(x=>Number.isFinite(x) && x>=-1));
      metrics[key]=[.5,.95,1].map(q=>ms[Math.ceil(ms.length*q)-1]);
    }
    console.log(JSON.stringify({what,n:samples.length,metrics,samples}));
  }
} finally { await b.end(); }
