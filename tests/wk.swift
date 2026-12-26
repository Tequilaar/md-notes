// 在 Safari 的引擎（WKWebView）里用真的鼠标、键盘事件走一遍。用法：wk <网址> <截图.png>
import AppKit
import WebKit
final class T: NSObject, WKNavigationDelegate {
    let w = NSWindow(contentRect: NSRect(x: -3000, y: 0, width: 1240, height: 900), styleMask: [.titled], backing: .buffered, defer: false)
    let v: WKWebView; var ok = 0, bad = 0; let shot = CommandLine.arguments[2]
    override init() {
        let c = WKWebViewConfiguration(); c.websiteDataStore = .nonPersistent()
        c.userContentController.addUserScript(WKUserScript(source: "window.__e=[];addEventListener('error',e=>__e.push(e.message+' '+e.lineno));addEventListener('unhandledrejection',e=>__e.push(String(e.reason&&e.reason.msg||e.reason)));", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        v = WKWebView(frame: NSRect(x: 0, y: 0, width: 1240, height: 900), configuration: c); super.init()
        w.contentView = v; w.alphaValue = 0.01; w.ignoresMouseEvents = true; w.orderFrontRegardless(); v.navigationDelegate = self   // 测试窗口看不见、点不到、不抢最前面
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
        await press("[data-k=\"L-03\"] .chip"); await press(".menu button", "必抄"); check("改标签", await js("return document.querySelector('[data-k=\"L-03\"] .chip').textContent") as? String == "必抄")
        await press("[data-k=\"L-03\"] .chip"); await press(".menu button", "可删")
        check("没有报错", (await js("return __e") as? [String] ?? ["?"]).isEmpty, await js("return __e"))
        _ = await js("scrollTo(0,0)"); await nap(900)
        if let i = try? await v.takeSnapshot(configuration: nil), let t = i.tiffRepresentation, let r = NSBitmapImageRep(data: t) { try? r.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: shot)) }
        print("Safari 引擎：\(ok) 项通过，\(bad) 项不对"); exit(bad == 0 ? 0 : 1)
    }
    func webView(_ v: WKWebView, didFinish n: WKNavigation!) { Task { @MainActor in await run() } }
}
let a = NSApplication.shared; a.setActivationPolicy(.accessory)
let t = T(); t.v.load(URLRequest(url: URL(string: CommandLine.arguments[1])!))
DispatchQueue.main.asyncAfter(deadline: .now() + 60) { print("超时"); exit(2) }
a.run()
