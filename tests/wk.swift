// 在 Safari 的引擎（WKWebView）里用真的鼠标、键盘事件走一遍。用法：wk <网址> <截图.png>
// 这些事件是直接交给网页视图的，不经过系统，所以不会动到正在用电脑的人的鼠标和键盘。也不碰剪贴板（贴图用页面里合成的事件）。
// 窗口要在屏幕上页面才会排版，但它几乎全透明（0.01）、点不到、排在所有窗口后面，不会成为当前窗口；进程不上 Dock，系统也不许它到最前面。
// 可以用 tests/quiet.swift 一边跑一边取样核对。
import AppKit
import WebKit
/// 不到最前面的应用对象：有谁想把它叫到最前面，只记一笔，不照办。
final class Still: NSApplication {
    var asked = 0, came = 0, stray: [String] = []                      // stray：中途冒出来的别的窗口
    override func activate(ignoringOtherApps flag: Bool) { asked += 1 }
    override func activate() { asked += 1 }
}
/// 不会成为当前窗口的窗口。
final class Pane: NSWindow {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}
final class T: NSObject, WKNavigationDelegate {
    let w = Pane(contentRect: NSRect(x: 0, y: 0, width: 1240, height: 900), styleMask: [.titled], backing: .buffered, defer: false)
    let v: WKWebView; var ok = 0, bad = 0; let shot = CommandLine.arguments[2]
    override init() {
        let c = WKWebViewConfiguration(); c.websiteDataStore = .nonPersistent()
        c.userContentController.addUserScript(WKUserScript(source: "window.__e=[];addEventListener('error',e=>__e.push(e.message+' '+e.lineno));addEventListener('unhandledrejection',e=>__e.push(String(e.reason&&e.reason.msg||e.reason)));", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        v = WKWebView(frame: NSRect(x: 0, y: 0, width: 1240, height: 900), configuration: c); super.init()
        w.alphaValue = 0.01; w.ignoresMouseEvents = true; w.hasShadow = false; w.contentView = v
        // 页面被挡住时 WebKit 会把它当成看不见的，放慢甚至停掉里面的定时和重画。这个窗口总是被挡着，所以关掉这个判断
        let occ = NSSelectorFromString("_setWindowOcclusionDetectionEnabled:")
        if v.responds(to: occ), let m = v.method(for: occ) { unsafeBitCast(m, to: (@convention(c) (AnyObject, Selector, Bool) -> Void).self)(v, occ, false) }
        w.orderBack(nil); v.navigationDelegate = self
    }
    func js(_ s: String) async -> Any? { do { return try await v.callAsyncJavaScript("return await (async()=>{\(s)})()", contentWorld: .page) } catch { print("JS 出错", error, s.prefix(160)); bad += 1; return nil } }
    func nap(_ ms: UInt64) async { try? await Task.sleep(nanoseconds: ms * 1_000_000) }
    func check(_ n: String, _ c: Bool, _ x: Any? = nil) { if c { ok += 1 } else { bad += 1; print("FAIL", n, x ?? "") } }
    func ev(_ t: NSEvent.EventType, _ x: Double, _ y: Double) -> NSEvent { NSEvent.mouseEvent(with: t, location: NSPoint(x: x, y: 900 - y), modifierFlags: [], timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: w.windowNumber, context: nil, eventNumber: 0, clickCount: 1, pressure: t == .leftMouseUp ? 0 : 1)! }
    func drag(_ a: (Double, Double), _ b: (Double, Double)) async {
        v.mouseDown(with: ev(.leftMouseDown, a.0, a.1)); await nap(40)
        for i in 1...10 { let k = Double(i) / 10; v.mouseDragged(with: ev(.leftMouseDragged, a.0 + (b.0 - a.0) * k, a.1 + (b.1 - a.1) * k)); await nap(12) }
        v.mouseUp(with: ev(.leftMouseUp, b.0, b.1)); await nap(260)
    }
    func click(_ x: Double, _ y: Double) async { v.mouseDown(with: ev(.leftMouseDown, x, y)); await nap(25); v.mouseUp(with: ev(.leftMouseUp, x, y)); await nap(300) }
    func pt(_ s: String) async -> (Double, Double)? { guard let d = await js(s) as? [Double], d.count == 2 else { return nil }; return (d[0], d[1]) }
    func press(_ sel: String, _ t: String = "") async { if let p = await pt("const e=[...document.querySelectorAll(\(q(sel)))].find(e=>e.offsetParent&&getComputedStyle(e).visibility!=='hidden'&&e.textContent.trim().startsWith(\(q(t))));if(!e)return null;const r=e.getBoundingClientRect();return[r.left+r.width/2,r.top+r.height/2]") { await click(p.0, p.1) } else { check("点得到 \(sel) \(t)", false) } }
    func q(_ s: String) -> String { String(decoding: try! JSONSerialization.data(withJSONObject: [s]), as: UTF8.self).dropFirst().dropLast().description }
    /// 从 root 里第 n 处 a 拖到其后的 z
    func select(_ root: String, _ a: String, _ z: String, _ n: Int = 0) async -> String {
        let d = await js("const R=document.querySelector(\(q(root))),f=(s,n,o)=>{const w=document.createTreeWalker(R,4);let t,on=!o;while(t=w.nextNode()){if(!on){if(t===o[0])on=true;else continue}let i=t.data.indexOf(s,o&&t===o[0]?o[1]:0);while(i>=0){if(!n--)return[t,i];i=t.data.indexOf(s,i+1)}}};const A=f(\(q(a)),\(n)),B=f(\(q(z)),0,A);A[0].parentElement.scrollIntoView({block:'center'});const r=document.createRange();r.setStart(A[0],A[1]);r.setEnd(A[0],A[1]+1);const p=r.getBoundingClientRect();r.setStart(B[0],B[1]+\(z.count - 1));r.setEnd(B[0],B[1]+\(z.count));const k=r.getBoundingClientRect();return[p.left+.6,p.top+p.height/2,k.right-.6,k.top+k.height/2]") as? [Double] ?? [0, 0, 0, 0]
        await drag((d[0], d[1]), (d[2], d[3]))
        return await js("return getSelection().toString().replace(/\\u200b/g,'').trim()") as? String ?? ""
    }
    func quote() async -> String { await js("const d=(await (await fetch('/api/doc?f='+__mdnote.S.id)).json()).doc.comments;const c=d.at(-1);return c?c.anchor.quote+'|'+c.text:''") as? String ?? "" }
    func note(_ t: String) async {
        await press("#pop button", "批注"); check("点批注后光标就在输入框", await js("return document.activeElement.tagName") as? String == "TEXTAREA")
        v.perform(NSSelectorFromString("insertText:"), with: t); await nap(150)
        if await js("return document.activeElement.value") as? String != t { _ = await js("document.execCommand('insertText',false,\(q(t)))") }
        await click(30, 600); await nap(450)
    }
    /// 只向这个隐身的 WebView 投递鼠标事件。用页面缩放模拟窄窗口，坐标换回视图点。
    func toolbar() async {
        func hit(_ selector: String) async {
            let point = await pt("""
              const e=document.querySelector(\(q(selector)))
              if (!e?.offsetHeight) return null
              if (!e.closest('#bar,dialog')) e.scrollIntoView({block:'center'})
              const r=e.getBoundingClientRect()
              return [r.left+r.width/2,r.top+r.height/2]
              """)
            guard let p = point else { return check("点得到 \(selector)", false) }
            await click(p.0 * v.pageZoom, p.1 * v.pageZoom)
        }
        func toggle(_ name: String) async {
            await hit("#collect-toggle")
            let result = await js("""
              const b=document.querySelector('#collect-toggle'), t=document.querySelector('#collect-tools')
              return b?.innerText==='结束收录' && b.getAttribute('aria-pressed')==='true' &&
                !!t?.querySelector('[data-brush=must]')?.offsetHeight && !!t.querySelector('[data-collect-filter]') &&
                t.getBoundingClientRect().top>=b.getBoundingClientRect().bottom
              """) as? Bool == true
            check(name, result)
            print("鼠标收录", name, result)
            if await js("return !!document.querySelector('#collect-tools')") as? Bool == true { await hit("#collect-toggle") }
        }
        _ = await js("""
          window.mouseLog=[]
          for (const k of ['mousedown','mouseup','click']) window.addEventListener(k,e=>{
            if (e.target.closest?.('#collect-toggle')) mouseLog.push(k)
          },true)
          """)
        await hit("#bar .edb")
        await hit("[data-k='A1-01e1'] .m-edit")
        _ = await js("document.querySelector('.live-editor .cm-content')?.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}))")
        check("正文框内开始组字", await js("return __mdnote.S.ime") as? Bool == true)
        await hit(".live-cancel")
        await hit("#bar .edb")
        await toggle("取消编辑未收到组字结束")
        _ = await js("window.dispatchEvent(new Event('blur'))")
        check("失焦复位输入状态", await js("return !__mdnote.S.ime") as? Bool == true)
        _ = await js("document.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true}))")
        await hit("#bar .name")
        check("文件菜单可打开", await js("return !!document.querySelector('.menu')") as? Bool == true)
        await hit("#bar .name")
        check("再点文件名关闭", await js("return !document.querySelector('.menu')") as? Bool == true)
        await hit("#bar input")
        await toggle("文件菜单和搜索切回收录")
        if let p = await pt("const r=document.querySelector('#collect-toggle').getBoundingClientRect();return [r.left+r.width/2,r.top+r.height/2]") {
            v.mouseDown(with: ev(.leftMouseDown, p.0, p.1))
            await nap(60)
            _ = await js("await __mdnote.refresh()")
            v.mouseUp(with: ev(.leftMouseUp, p.0, p.1))
            await nap(260)
            let on = await js("return !!document.querySelector('#collect-tools')?.offsetHeight") as? Bool == true
            print("鼠标收录 按下时刷新", on)
            check("按住收录刷新后仍能点击", on)
            if on { await hit("#collect-toggle") }
        } else { check("刷新前有收录按钮", false) }
        await hit(".block-nav .next")
        check("切到第二块", await js("return document.querySelector('.block-count')?.innerText==='第 2 / 2 块'") as? Bool == true)
        v.pageZoom = 1.65
        await nap(300)
        check("缩放到窄版", await js("return innerWidth<800") as? Bool == true)
        await toggle("缩放窄版换块")
        v.pageZoom = 1
        await nap(300)
        await hit(".block-nav .prev")
        let sequence = await js("return mouseLog.slice(0,3).join(' ')") as? String
        check("鼠标按下抬起再点击", sequence == "mousedown mouseup click", sequence)
    }
    func reader(_ url: String) async {
        _ = await js("await __mdnote.open(new URL(\(q(url))).searchParams.get('f'))")
        await nap(350)
        check("新版只显示两块与独立附录入口", await js("""
          return document.querySelector('.block-count')?.innerText==='第 1 / 2 块' &&
            document.querySelectorAll('#toc [data-special]').length===2 && !document.querySelector('.chip')
          """) as? Bool == true)
        await toolbar()
        await press("#bar button", "更多")
        await press(".menu button", "新手导览")
        check("导览试写与当前文件分开，关闭后还在同一页", await js(#"""
          const d=__mdnote.S.doc, page=location.href, g=document.querySelector('#guide-window[open]')
          if (!g) return false
          const hit=(s,t)=>[...g.querySelectorAll(s)].find(x=>x.textContent.startsWith(t)).click()
          hit('.guide-demo button','批注')
          const box=g.querySelector('textarea')
          box.value='按方向相加'
          box.dispatchEvent(new Event('input',{bubbles:true}))
          hit('.guide-demo button','保存')
          if (!g.innerText.includes('按方向相加')) return false
          g.querySelector('[data-lesson="2"]').click()
          hit('.guide-demo button','编辑')
          for(let i=0;i<50&&!g.querySelector('.cm-content');i++) await new Promise(r=>setTimeout(r,50))
          const ready=!!g.querySelector('.cm-content')
          hit('button','回到正文')
          return ready && !g.open && location.href===page && d.id===__mdnote.S.doc.id &&
            d.rev===__mdnote.S.doc.rev && !__mdnote.S.live && !document.querySelector('#guide-window')
          """#) as? Bool == true)
        check("单窗公式和表格随光标展开，组字期间不提交，失焦可复位", await js(#"""
          const $=s=>document.querySelector(s), wait=()=>new Promise(r=>setTimeout(r,60))
          $('#bar .edb').click()
          $('[data-k="A1-01"] > .hd .m-edit').click()
          try{
            for(let i=0;i<35&&!$('.live-editor .cm-content');i++)await wait()
            const v=$('.live-editor')?.editor?.view
            if(!v)return false
            const add='\n\n$$\nx=1\n$$\n\n| x | y |\n| --- | --- |\n| $x$ | $y$ |'
            v.dispatch({changes:{from:v.state.doc.length,insert:add},selection:{anchor:0}})
            await wait()
            if(!$('.cm-content .katex-display')||!$('.cm-content table .katex'))return false
            v.dispatch({selection:{anchor:v.state.doc.toString().indexOf('x=1')}})
            if($('.cm-content .katex-display'))return false
            v.dispatch({selection:{anchor:v.state.doc.length}})
            if($('.cm-content table')||!$('.cm-content .katex-display'))return false
            v.contentDOM.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}))
            v.contentDOM.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',metaKey:true,bubbles:true,cancelable:true}))
            await wait()
            if(!__mdnote.S.ime||!v.state.doc.toString().endsWith(add))return false
            window.dispatchEvent(new Event('blur'))
            return !__mdnote.S.ime && !!$('.live-editor')
          }finally{
            $('.live-cancel')?.click();$('.live-discard')?.click();$('.m-cancel')?.click()
            if(__mdnote.S.edit)$('#bar .edb').click()
          }
          """#) as? Bool == true)
        _ = await js("document.querySelector('[data-special=combined]')?.click()")
        await nap(200)
        check("无解答题保留题干，关系行不混入正文", await js("""
          const q=document.querySelector('[data-k="Q-e2"] .bd');
          return !!q?.offsetHeight && q.innerText.includes('through 6') && !q.innerText.includes('主知识点')
          """) as? Bool == true)
        check("单窗综合题剥离题头与关系，保存中文和公式再撤销", await js(#"""
          const $=s=>document.querySelector(s), pause=()=>new Promise(r=>setTimeout(r,60))
          const raw=()=>__mdnote.S.doc.parts.find(p=>p.key==='Q-e2').raw, old=raw()
          $('#bar .edb').click()
          $('[data-k="Q-e2"] > .hd .m-edit').click()
          try{
            for(let i=0;i<35&&!$('.live-editor .cm-content');i++)await pause()
            const v=$('.live-editor')?.editor?.view
            if(!v || !old.includes('主知识点') || /主知识点|Q-e2|关联/.test(v.state.doc.toString()))return false
            const label='检查方向 🧭 $d<0$。\n\n'
            v.contentDOM.dispatchEvent(new CompositionEvent('compositionstart',{bubbles:true}))
            v.dispatch({changes:{from:0,insert:label},selection:{anchor:label.length}})
            v.contentDOM.dispatchEvent(new CompositionEvent('compositionend',{bubbles:true,data:'检查方向'}))
            await pause()
            if(__mdnote.S.ime||!$('.cm-content .katex'))return false
            $('.live-save').click()
            for(let i=0;i<60&&$('.live-editor');i++)await pause()
            if(raw()!==old.replace('On a ring',()=>label+'On a ring'))return false
            $('#toast [data-u] button').click()
            for(let i=0;i<60&&raw()!==old;i++)await pause()
            return raw()===old
          }finally{
            $('.live-cancel')?.click();$('.live-discard')?.click()
            if(__mdnote.S.edit)$('#bar .edb').click()
          }
          """#) as? Bool == true)
        _ = await js("document.querySelector('.region-head button')?.click()")
        await nap(200)
        check("返回原块与中文公式偏移", await js("""
          const k='A1-01', e=document.querySelector('[data-k="A1-01"] .tex');
          return !!e?.offsetHeight && __mdnote.S.doc.parts.find(p=>p.key===k).raw.slice(+e.dataset.s,+e.dataset.e)==='$s$'
          """) as? Bool == true)
        check("并排复用原题，解答保持收起", await js("""
          const q=document.querySelector('[data-k="A1-01e1"]')
          document.querySelector('[data-k="A1-01"] .split-open')?.click()
          return !!q && q===document.querySelector('.split-right > .pt') &&
            !!q.querySelector('[data-kind=answer] > .in[hidden]') && document.querySelector('#toc').hidden
          """) as? Bool == true)
        check("并排隐藏收录", await js("return !document.querySelector('#collect-toggle')?.offsetHeight") as? Bool == true)
        check("附录在原题上方预览，浮窗沿用同一张表", await js("""
          document.querySelector('.split-left a[data-href="#APP-a1"]')?.click()
          const table=document.querySelector('#peek.docked table')
          document.querySelector('#peek .peek-switch')?.click()
          return !!table && table===document.querySelector('#peek.floating table') &&
            !!document.querySelector('.split-right > [data-k="A1-01e1"]')
          """) as? Bool == true)
        check("退出后原题归位，块号不变", await js("""
          document.querySelector('.peek-close')?.click()
          document.querySelector('.split-exit')?.click()
          return !document.querySelector('.split-view,#peek') &&
            document.querySelectorAll('[data-k="A1-01"] [data-k="A1-01e1"]').length===1 &&
            document.querySelector('.block-count')?.innerText==='第 1 / 2 块'
          """) as? Bool == true)
        check("整段单窗、组字回车不提交、取消不改稿", await js(#"""
          const $=s=>document.querySelector(s), state=__mdnote.S
          window.beforeEdit=state.doc.structure.snapshot
          $('#bar .edb').click()
          $('[data-k="A1-01e1"] .m-edit').click()
          await new Promise(r=>setTimeout(r,100))
          const v=$('.live-editor').editor.view
          const original=v.state.doc.toString()
          v.dispatch({changes:{from:0,to:original.length,insert:'Move left by\n$2$.'},selection:{anchor:0}})
          const e=new KeyboardEvent('keydown',{key:'Enter',metaKey:true,bubbles:true,cancelable:true})
          Object.defineProperty(e,'keyCode',{value:229})
          v.contentDOM.dispatchEvent(e)
          await new Promise(r=>setTimeout(r,200))
          const kept=original.includes('Start at 3') && !$('#maintain') && !!$('.cm-content .katex') &&
            v.state.doc.toString()==='Move left by\n$2$.'
          $('.live-cancel')?.click()
          if(!$('.live-discard'))return false
          $('.live-discard').click()
          return kept && !$('.live-editor') && beforeEdit===state.doc.structure.snapshot
          """#) as? Bool == true)
        check("局部对照保存和撤销恢复原文", await js("""
          const $=s=>document.querySelector(s), pause=()=>new Promise(r=>setTimeout(r,60))
          const root=$('[data-k="A1-01e1"] > .in > .bd'), w=document.createTreeWalker(root,4)
          let t
          while((t=w.nextNode())&&!t.data.includes('move two')){}
          const i=t.data.indexOf('move two'), r=document.createRange()
          r.setStart(t,i);r.setEnd(t,i+8)
          getSelection().removeAllRanges();getSelection().addRange(r)
          root.dispatchEvent(new MouseEvent('mouseup',{bubbles:true,clientX:r.getBoundingClientRect().left}))
          await pause()
          ;[...document.querySelectorAll('#pop button')].find(x=>x.textContent==='局部编辑')?.click()
          if($('#maintain mark')?.textContent!=='move two')return false
          $('#maintain textarea').value='move exactly two'
          $('.m-save').click()
          for(let i=0;i<50 && $('#maintain');i++)await pause()
          if(!root.innerText.includes('move exactly two'))return false
          $('#toast [data-u] button').click()
          for(let i=0;i<50 && beforeEdit!==__mdnote.S.doc.structure.snapshot;i++)await pause()
          return beforeEdit===__mdnote.S.doc.structure.snapshot
          """) as? Bool == true)
        check("被引用的知识点不能直接删除", await js("""
          document.querySelector('[data-k="A1-01"] > .hd .m-more').click()
          const items=[...document.querySelectorAll('.menu button')]
          items.find(x=>x.textContent.startsWith('删除'))?.click()
          const blocked=document.querySelector('.m-save')?.disabled && document.querySelector('.m-refs')?.innerText.includes('Q-e1')
          document.querySelector('.m-cancel')?.click()
          return blocked && beforeEdit===__mdnote.S.doc.structure.snapshot
          """) as? Bool == true)
        check("收录整卡，解答继承，方法独立", await js("""
          const $=s=>document.querySelector(s), state=__mdnote.S
          $('#bar .edb').click()
          $('#collect-toggle')?.click()
          $('[data-brush=skip]')?.click()
          $('[data-k="A1-01"] > .hd .collect-badge')?.click()
          for(let i=0;i<50 && !state.doc.collect?.totals.skip;i++)await new Promise(r=>setTimeout(r,60))
          const cards=state.doc.collect.cards
          return cards['A1-01e1/解答'].effective==='skip' &&
            cards[state.doc.structure.by_id['A1-m1']].effective==='none'
          """) as? Bool == true)
        check("只收公式，保留父卡与原块号", await js("""
          const $=s=>document.querySelector(s), state=__mdnote.S
          $('[data-brush=must]').click()
          const t=[...document.querySelectorAll('[data-k="A1-01"] .tex')].find(x=>x.dataset.t==='s+d')
          const r=document.createRange()
          r.selectNodeContents(t);getSelection().removeAllRanges();getSelection().addRange(r)
          t.dispatchEvent(new MouseEvent('mouseup',{bubbles:true,clientX:r.getBoundingClientRect().left}))
          for(let i=0;i<30 && !$('#collect-pick');i++)await new Promise(r=>setTimeout(r,50))
          $('#collect-pick')?.click()
          for(let i=0;i<50 && !state.doc.collect.spans.length;i++)await new Promise(r=>setTimeout(r,60))
          $('[data-collect-filter=must]').click()
          return state.doc.collect.spans[0]?.quote==='$s+d$' && t.classList.contains('collect-hit') &&
            !!$('[data-k="A1-01"].collect-dim') && !$('.pt[data-k="A1-02"]').offsetHeight &&
            $('.block-count').innerText==='第 1 / 2 块' && $('.block-nav .next').disabled
          """) as? Bool == true)
        check("退出收录恢复原文与正常翻块", await js("""
          document.querySelector('#collect-toggle')?.click()
          return !document.querySelector('.collect-badge,.collect-out,.collect-dim') &&
            !document.querySelector('.block-nav .next').disabled && beforeEdit===__mdnote.S.doc.structure.snapshot
          """) as? Bool == true)
        check("新版阅读没有脚本错误", (await js("return __e") as? [String] ?? ["?"]).isEmpty)
    }
    func run() async {
        for _ in 0..<60 { await nap(150); if await js("await document.fonts.ready;const i=document.querySelector('figure.tikz img');return !!(i&&i.complete&&i.naturalWidth)") as? Bool == true { break } }
        await nap(400)
        check("页面打开了", await js("return document.querySelectorAll('#doc .katex').length") as? Int ?? 0 > 10)
        for (r, a, z, n, want) in [("[data-k=\"L-02\"] .mb", "∧", "∧", 0, "\\land"), ("[data-k=\"L-02\"] .mb", "¬", "¬", 1, "\\neg"), ("[data-k=\"L-01\"] table", "∃", "P", 0, "\\exists x\\,\\neg P"), ("[data-k=\"L-02\"] .bd", "先把", "最外面", 0, "先把 ¬ 写在最外面"), ("[data-k=\"L-02\"] .bd", "步骤", "谓词", 0, "步骤：先翻量词，再拆蕴含，最后检查 ¬ 是不是**贴着谓词"), ("[data-k=\"L-02\"] blockquote", "比例", "c", 0, "比例形式：$P(x)=\\frac{a+b}{c}$"), ("[data-k=\"L-02\"] li", "第一步", "x", 0, "第一步 $\\neg\\forall x$")] {
            let s = await select(r, a, z, n); await note("批注：" + s); let g = await quote()
            check("选「\(s)」落在 \(want)", g == want + "|批注：" + s, g)
        }
        let h = (await js("return [...document.querySelectorAll('#bands i')].map(e=>Math.round(e.getBoundingClientRect().height*10)/10)") as? [Double] ?? []), low = h.min() ?? 0
        check("底色高低一致（只有分数行更高）", h.count >= 8 && h.filter { $0 != low }.count <= 1, h)
        check("一条批注一条线", await js("return document.querySelectorAll('#wires path').length") as? Int == 7)
        _ = await js("document.activeElement.blur();getSelection().removeAllRanges()"); _ = await select("[data-k=\"L-01\"] .bd", "用这张表", "用这张表")
        check("没点输入框时也允许粘贴（Safari 的 beforepaste）", await js("return !document.body.dispatchEvent(new Event('beforepaste',{bubbles:true,cancelable:true}))") as? Bool == true)
        _ = await js("const c=document.createElement('canvas');c.width=300;c.height=80;c.getContext('2d').fillRect(0,0,300,80);const f=await new Promise(r=>c.toBlob(r));const d=new DataTransfer();d.items.add(new File([f],'image.png',{type:'image/png'}));document.body.dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}));await new Promise(r=>setTimeout(r,700))")
        check("选中字后贴图：开一条带图的批注", (await js("return document.activeElement.value||''") as? String ?? "").contains("images/IMG-"), await js("return document.activeElement.value||document.activeElement.tagName"))
        await press(".card button", "保存"); await nap(300)
        await press("[data-k=\"L-02\"] .exh"); check("例题展开", await js("return !document.querySelector('.exb').hidden") as? Bool == true); await press("[data-k=\"L-02\"] .exh")
        // 按标签看：留下哪些行和例题的规矩在 render.js 里，页面和导出共用
        await press("#live .seg button", "必抄")
        let kept = await js("return [...document.querySelectorAll('[data-k=\"L-01\"] tr[data-lab]')].map(e=>e.offsetHeight>0).join()+'|'+[...document.querySelectorAll('.exs')].every(e=>!e.offsetHeight)") as? String
        check("按标签看：表格行和例题（规矩在 render.js）", kept == "true,true,false|true", kept)
        await press("#live .seg button", "全部")
        await press("[data-k=\"L-03\"] .chip"); await press(".menu button", "必抄"); check("改标签", await js("return document.querySelector('[data-k=\"L-03\"] .chip').textContent") as? String == "必抄")
        await press("[data-k=\"L-03\"] .chip"); await press(".menu button", "可删")
        // 数标签、过标签：按钮和目录上有数；那一条只在开着时管 1、3、空格、左右和 Esc，打字、组字、按着 ⌘ 时不管；一次只定一条，能撤销。按键是页面里合成的，不经过系统
        let nums = await js("return [...document.querySelectorAll('#live .seg button')].map(b=>b.dataset.n+(getComputedStyle(b,'::after').content==='none'?'?':'')).join()+'|'+[...document.querySelectorAll('#toc button')].filter(b=>b.dataset.n).map(b=>b.textContent+b.dataset.n+(b.title.includes('必抄 1 · 待定 1 · 可删 1')?'':'?')).join()") as? String
        check("按钮和目录上有数", nums == "4,2,1,1|LLogic1", nums)
        let keyJS = "const key=(k,o={},at=document.body)=>{const e=new KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true,...o});if(o.code229)Object.defineProperty(e,'keyCode',{get:()=>229});at.dispatchEvent(e);return e.defaultPrevented},lab=async()=>(await (await fetch('/api/doc?f='+__mdnote.S.id)).json()).doc.parts.find(p=>p.key==='L-02').label,wait=ms=>new Promise(r=>setTimeout(r,ms)),rv=()=>{const e=document.querySelector('#rv'),c=document.querySelector('.rvc');return (e.hidden?'关':'开')+'|'+(e.hidden?'':(e.querySelector('.rvp')||{}).textContent||'')+'|'+(c?c.dataset.k:'')};"
        let shut = await js(keyJS + "const a=[key('1'),key('3'),key(' '),key('ArrowRight'),key('Escape')].join();await wait(250);return a+'|'+await lab()+'|'+rv()") as? String
        check("过标签关着：这几个键不拦、不定", shut == "false,false,false,false,false|待定|关||", shut)
        await press("#live button", "过标签"); await nap(350)
        let open = await js(keyJS + "const r=document.querySelector('.rvc').getBoundingClientRect();return rv()+'|'+(r.top>40&&r.top<document.querySelector('#rv').getBoundingClientRect().top)") as? String
        check("过标签：出来一条，现在这条框起来、在眼前", open == "开|待定 1 条 · 第 1 条|L-02|true", open)
        let inert = await js(keyJS + "const i=document.querySelector('#bar input');i.focus();const a=[key('1',{isComposing:true}),key('3',{code229:true}),key('1',{metaKey:true}),key('3',{ctrlKey:true}),key('1',{altKey:true}),key('1',{},i),key(' ',{},i)];i.blur();a.push(key('1',{repeat:true}));await wait(300);return a.join()+'|'+await lab()+'|'+rv()") as? String
        check("组字、按着 ⌘ ⌃ ⌥、在输入框里、按住连发：都不定", inert == "false,false,false,false,false,false,false,true|待定|开|待定 1 条 · 第 1 条|L-02", inert)
        let skip = await js(keyJS + "const a=[key(' '),key('ArrowLeft')].join();await wait(150);return a+'|'+await lab()+'|'+rv()+'|'+document.querySelector('#toast').innerText.includes('没有待定的了')") as? String
        check("空格和左右键被这一条用掉，页面不跟着滚；什么都不改", skip == "true,true|待定|开|待定 1 条 · 第 1 条|L-02|true", skip)
        let one = await js(keyJS + "const a=key('1');await wait(500);return a+'|'+await lab()+'|'+rv()+'|'+document.querySelector('#toast').innerText.includes('撤销')") as? String
        check("按 1：这一条定成必抄，能撤销", one == "true|必抄|开|没有待定的条目了||true", one)
        let back = await js(keyJS + "const a=key('ArrowLeft');await wait(300);const b=document.querySelector('#rv .l-0');return a+'|'+await lab()+'|'+rv()+'|'+(b?b.getAttribute('aria-pressed'):'')") as? String
        check("定完以后按 ←：回到刚定的那一条，上面写着它已经是必抄", back == "true|必抄|开|待定 0 条 · 这一条已经是「必抄」|L-02|true", back)
        await press("#toast button", "撤销"); await nap(450)
        let undone = await js(keyJS + "return await lab()+'|'+rv()") as? String
        check("撤销：标签回去，回到那一条", undone == "待定|开|待定 1 条 · 第 1 条|L-02", undone)
        let esc = await js(keyJS + "key('Escape');await wait(200);const a=key('1');await wait(250);return rv()+'|'+a+'|'+await lab()+'|'+document.querySelectorAll('.rvc').length") as? String
        check("Esc 关掉；关掉以后 1 又不管用了", esc == "关|||false|待定|0", esc)
        // 「查过」和快捷标签：点一下记一次，数字出来以后标题那一行和表格的行都不变高、字不挪动；撤销；只点标签也能存一条批注，卡片上还能再添再去
        let geo = "const R=e=>{const r=e.getBoundingClientRect();return [r.left,r.top+scrollY,r.width,r.height].map(x=>Math.round(x*10)/10).join()},hd=document.querySelector('[data-k=\"L-03\"] > .hd'),t=document.querySelector('[data-k=\"L-01\"] table');return [hd,hd.querySelector('h3'),hd.querySelector('.chip'),hd.querySelector('.lk'),hd.querySelector('.tools'),...t.rows,...t.rows[1].cells].map(R).join('|')"
        let lk = "const e=document.querySelector('[data-k=\"L-03\"] > .hd > .lk');return e.textContent+'|'+e.classList.contains('has')+'|'+getComputedStyle(e).opacity"
        check("每个条目和表格里能单独带标签的行都有「查过」", await js("return [...document.querySelectorAll('.pt > .hd > .lk')].map(e=>e.closest('.pt').dataset.k).join()+'|'+document.querySelectorAll('[data-k=\"L-01\"] td.lc > .chip + .lk').length+'|'+document.querySelectorAll('[data-k=\"L-01\"] th .lk').length") as? String == "L-01,L-02,L-03,P-01|3|0")
        let g0 = await js(geo) as? String
        await press("[data-k=\"L-03\"] > .hd > .lk"); var s = await js(lk) as? String
        check("点「查过」记一次", s == "查过 1|true|1", s)
        check("提示里有撤销", (await js("return document.querySelector('#toast [data-lk]')?.innerText||''") as? String ?? "").contains("记下了：L-03 查过一次"))
        _ = await js("document.querySelector('[data-k=\"L-01\"] table').scrollIntoView({block:'center'})"); await nap(150)
        await press("[data-k=\"L-01\"] tbody tr:nth-child(2) .lc .lk")
        check("表格里的一行单独记", await js("const d=__mdnote.S.doc.looks.find(l=>l.row);return document.querySelector('[data-k=\"L-01\"] tbody tr:nth-child(2) .lk').textContent+'|'+(d&&d.unit+d.row+d.n)") as? String == "查过 1|L-01否定 ∃1")
        let g1 = await js(geo) as? String
        check("数字出来以后，标题那一行和表格的行都没有变高，字没有挪动", g0 != nil && g0 == g1, [g0, g1])
        await press("#toast [data-lk] button", "撤销"); await nap(200)
        check("撤销：表格那一行的不算了，条目的还在", await js("return document.querySelector('[data-k=\"L-01\"] tbody tr:nth-child(2) .lk').textContent+'|'+document.querySelector('[data-k=\"L-03\"] > .hd > .lk').textContent+'|'+__mdnote.S.doc.looks.length") as? String == "查过|查过 1|1")
        let fit = await js("return JSON.stringify([...document.querySelectorAll('.lk')].map(e=>{const c=e.cloneNode();c.textContent='查过 999';c.classList.add('has');e.before(c);const w=[c.getBoundingClientRect().width,e.getBoundingClientRect().width];c.remove();return w}).filter(w=>Math.abs(w[0]-w[1])>.01))") as? String
        check("留的位置放得下「查过 999」：数字到了三位也不会把它撑宽", fit == "[]", fit)
        // ⌘Z 撤的是最近做的那一件事：前面改过标签（有得撤销），刚点的「查过」的提示还在，⌘Z 去掉的是这一次「查过」，不去动标签。按键是页面里合成的，不经过系统
        _ = await js("document.querySelector('[data-k=\"L-02\"] > .hd').scrollIntoView({block:'center'})"); await nap(150)
        await press("[data-k=\"L-02\"] > .hd > .lk")
        let z = await js("const u=__mdnote.S.doc.undo_id,lab=document.querySelector('[data-k=\"L-03\"] .chip').textContent,was=document.querySelector('[data-k=\"L-02\"] > .hd > .lk').textContent;document.body.dispatchEvent(new KeyboardEvent('keydown',{key:'z',code:'KeyZ',metaKey:true,bubbles:true,cancelable:true}));await new Promise(r=>setTimeout(r,600));return (u?'有得撤销':'没有')+'|'+was+'|'+document.querySelector('[data-k=\"L-02\"] > .hd > .lk').textContent+'|'+(document.querySelector('[data-k=\"L-03\"] .chip').textContent===lab)+'|'+(__mdnote.S.doc.undo_id===u)") as? String
        check("⌘Z 去掉刚点的那一次「查过」，更早改的标签不动", z == "有得撤销|查过 1|查过|true|true", z)
        _ = await js("document.querySelector('[data-k=\"L-03\"] > .hd').scrollIntoView({block:'center'})"); await nap(150)
        await press("[data-k=\"L-03\"] > .hd .tools button", "批注"); await press(".card.new .tg", "缺一步")
        check("整卡批注连到右侧边缘，不划标题", await js(#"""
          const line=document.querySelector('#wires path.on')
          const edge=document.querySelector('[data-k="L-03"]').getBoundingClientRect()
          const a=line.getPointAtLength(0).matrixTransform(line.getScreenCTM())
          return Math.abs(a.x-edge.right)<1 && a.y>edge.top && a.y<edge.bottom &&
            !document.querySelector('#bands i.on')
          """#) as? Bool == true)
        check("新批注里的快捷标签点得上，光标回到打字框", await js("return [...document.querySelectorAll('.card.new .tg')].map(e=>e.textContent+e.getAttribute('aria-pressed')).join()+'|'+document.activeElement.tagName") as? String == "找不到false,看不懂false,缺一步true|TEXTAREA")
        await press(".card.new button", "保存"); await nap(250)
        await press(".card.com.on .tg", "看不懂"); await nap(250)
        let tags = await js("const c=(await (await fetch('/api/doc?f='+__mdnote.S.id)).json()).doc.comments.at(-1);return c.unit+'|'+c.text+'|'+c.tags.join()+'|'+[...document.querySelectorAll('.card.com.on .tg[aria-pressed=true]')].map(e=>e.textContent).join()") as? String
        check("只点标签也存成一条批注，卡片上还能再添", tags == "L-03||看不懂,缺一步|看不懂,缺一步", tags)
        // 导出：小表单点得动，导出以后页面说一声；「在访达里显示」在演练模式下只应一声（tests/webkit.sh 设了 MDNOTE_OPEN_DRYRUN）
        await press("#bar button", "更多"); await press(".menu button", "导出…")
        check("导出的小表单出来了", await js("const m=document.querySelector('.menu.form');return !!m&&m.querySelectorAll('.seg').length===3&&m.querySelectorAll('input[type=checkbox]').length===3&&m.textContent.includes('批注不在里面')&&[...m.querySelectorAll('.seg')][2].textContent==='一栏两栏三栏四栏'") as? Bool == true)
        await press(".menu.form .seg button", "必抄"); await press(".menu.form label", "把我做的标记画成底色")
        let form = await js("return [...document.querySelectorAll('.menu.form .seg button.on')].map(e=>e.textContent).join()+document.querySelectorAll('.menu.form input:checked').length") as? String
        check("导出的表单里点得动", form == "必抄,收着,一栏2", form)
        await press(".menu.form button", "导出")
        for _ in 0..<60 { await nap(200); if (await js("return document.querySelector('#toast').innerText") as? String ?? "").contains("已导出") { break } }
        let said = await js("return document.querySelector('#toast').innerText") as? String ?? ""
        check("页面说导出了", said.contains("已导出：Test_CheatSheet-"), said)
        await press("#toast button", "在访达里显示"); await nap(400)
        check("在访达里显示不报错", !((await js("return document.querySelector('#toast').innerText") as? String ?? "").contains("只能")))
        check("只肯显示导出文件夹里的文件", await js("const t=document.querySelector('meta[name=mdnote-token]').content,p=async n=>(await (await fetch('/api/export/reveal',{method:'POST',headers:{'Content-Type':'application/json','X-Mdnote-Token':t},body:JSON.stringify({name:n})})).json());const j=await (await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json','X-Mdnote-Token':t},body:JSON.stringify({f:__mdnote.S.id})})).json();const a=await p(j.name),b=await p('../token');return a.ok===true&&a.dry===true&&b.ok===false") as? Bool == true)
        check("打印用的样式在", await js("const r=[...document.styleSheets].flatMap(s=>[...s.cssRules]).filter(r=>r.media&&r.media.mediaText==='print').map(r=>r.cssText).join(' ');return /\\.in\\[hidden\\][^}]*display:\\s*block\\s*!important/.test(r)&&/#page[^}]*display:\\s*block/.test(r)&&/break-inside:\\s*avoid/.test(r)&&/body\\s*\\{[^}]*min-height:\\s*0/.test(r)&&/katex-display\\s*>\\s*\\.katex\\s*\\{[^}]*white-space:\\s*normal/.test(r)") as? Bool == true)
        check("没有报错", (await js("return __e") as? [String] ?? ["?"]).isEmpty, await js("return __e"))
        let app = NSApp as! Still
        check("没有打扰人：进程没到过最前面，从头到尾只有那一个透明的窗口，它也没有成为当前窗口", app.came == 0 && app.stray.isEmpty && w.alphaValue <= 0.01 && !w.isKeyWindow && !w.isMainWindow,
              "到最前面 \(app.came) 次（另有 \(app.asked) 次想去，没有照办），冒出来的窗口 \(app.stray)")
        _ = await js("scrollTo(0,0)"); await nap(900)
        if let i = try? await v.takeSnapshot(configuration: nil), let t = i.tiffRepresentation, let r = NSBitmapImageRep(data: t) { try? r.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: shot)) }
        if CommandLine.arguments.count > 3 { await reader(CommandLine.arguments[3]) }
        print("Safari 引擎：\(ok) 项通过，\(bad) 项不对"); exit(bad == 0 ? 0 : 1)
    }
    func webView(_ v: WKWebView, didFinish n: WKNavigation!) { Task { @MainActor in await run() } }
}
// 「不许到最前面」这一档（.prohibited）：最前面的程序退出、隐藏或者关掉最后一个窗口时，系统会挑下一个有窗口的程序顶上去。
// 以前这里用的是「不上 Dock」那一档（.accessory），那一档系统照样会挑中：2026-12-26 有一次就这样到了最前面四秒，键盘跟着过来了。
let a = Still.shared as! Still; a.setActivationPolicy(.prohibited)
/// 万一还是被推到了最前面：把位置交给本来该轮到的程序（屏幕上最靠前的那个别人的普通窗口的主人；一个都没有就交给访达），并算不对。
func passOn() {
    let me = ProcessInfo.processInfo.processIdentifier
    let list = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] ?? []
    var next: NSRunningApplication? = nil
    for x in list {
        guard (x[kCGWindowLayer as String] as? Int) == 0, let pid = x[kCGWindowOwnerPID as String] as? pid_t, pid != me,
              (x[kCGWindowAlpha as String] as? Double ?? 1) > 0.05,
              let r = NSRunningApplication(processIdentifier: pid), r.activationPolicy == .regular, !r.isHidden else { continue }
        next = r; break
    }
    guard let to = next ?? NSRunningApplication.runningApplications(withBundleIdentifier: "com.apple.finder").first else { a.deactivate(); return }
    a.yieldActivation(to: to); to.activate(from: .current, options: [])
}
// 拖选一长段字时，系统会在旁边摆出「写作工具」的小图标：一个不透明、点得到的小窗口，在这个进程名下。
// 网页视图的「不要写作工具」设置拦不住它（试过），所以让系统「过一会儿摆出图标」那一步什么都不做。
// 用的是系统没有公开的类；哪天它改了名字，这里就不起作用，最后「没有打扰人」那一项会如实报出来。
dlopen("/System/Library/PrivateFrameworks/WritingToolsUI.framework/WritingToolsUI", RTLD_LAZY)
if let c: AnyClass = NSClassFromString("WTWritingTools"), let m = class_getInstanceMethod(c, NSSelectorFromString("scheduleShowAffordanceForSelectionRect:ofView:forDelegate:")) {
    let nothing: @convention(block) (AnyObject, NSRect, AnyObject?, AnyObject?) -> Void = { _, _, _, _ in }
    method_setImplementation(m, imp_implementationWithBlock(nothing))
}
NotificationCenter.default.addObserver(forName: NSApplication.didBecomeActiveNotification, object: nil, queue: nil) { _ in a.came += 1; passOn() }      // 万一到了最前面：马上让给本来该轮到的程序，并算不对
NotificationCenter.default.addObserver(forName: NSWindow.didUpdateNotification, object: nil, queue: nil) { n in      // 万一冒出别的窗口：马上弄成透明的，并算不对
    guard let x = n.object as? NSWindow, !(x is Pane), x.isVisible, x.alphaValue > 0.011 else { return }
    a.stray.append("\(type(of: x))"); x.alphaValue = 0; x.ignoresMouseEvents = true
}
let t = T(); t.v.load(URLRequest(url: URL(string: CommandLine.arguments[1])!))
DispatchQueue.main.asyncAfter(deadline: .now() + 60) { print("超时"); exit(2) }
a.run()
