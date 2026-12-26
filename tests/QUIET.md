# 测试要安静

这一份是 [AGENTS.md](../AGENTS.md) 里「测试要安静」的细则。

用户在用这台电脑的时候，测试也可能在跑。所以测试、构建和试验都不许：

- 让任何程序到最前面，或者让任何窗口成为当前窗口。测试里不调用 `NSApp.activate`、`makeKeyAndOrderFront`；`open` 一律带 `-g`。
- 摆出看得见或者点得到的窗口。非要在屏幕上的测试窗口（WebKit 要窗口在屏幕上才排版）：不透明度不超过 0.01，`ignoresMouseEvents = true`，排在所有窗口后面；测试进程不上 Dock，并且用系统不许到最前面的那一档（`.prohibited`）。只用「不上 Dock」那一档（`.accessory`）不够：最前面的程序退出、隐藏或者关掉最后一个窗口时，系统会挑下一个有窗口的程序顶上去，那一档照样会被挑中。
- 读、写系统的剪贴板，存下来再放回去也不行。页面上的「复制」按钮会写剪贴板，测试里不要点。
- 在屏幕上打开浏览器、访达、选文件和打印的面板、提示框、「关于」。应用里这几件事都从 `app/Desk.swift` 走，测试把它们换成只记下来，再核对记下来的东西。
- 通过系统发按键和鼠标（CGEvent、osascript、System Events），移动指针，发出声音。
- 用操作整个屏幕或浏览器窗口的工具（AI 的「操作电脑」一类）来点页面。

应用的新代码要往屏幕上摆东西时，从 `Desk` 走，不要直接调用系统的接口；不然测试时它就真的摆出来了。

系统自带的几个菜单动作（隐藏、隐藏其他、全部显示、最小化、缩放、全屏、前置全部窗口）不经过 `Desk`。测试用的那一份应用在 `tests/app.swift` 里把它们拦住了：谁叫都不照办，只记一笔。新加这一类菜单项时，也要在那里拦住。

页面上「在 Finder 里显示」和「打开别的 MD 文件…」是服务去做的。测试时服务一律在演练模式（`MDNOTE_OPEN_DRYRUN=1`、`MDNOTE_PICK_FAKE=`），它只应一声，不打开访达、不弹选文件的面板。`tests/app.sh` 和 `tests/webkit.sh` 已经设好；测试用的应用发现没设，就不肯启动（退出码 64）。自己另外启动服务来试的时候，也要带上这两个。

`tests/app.sh` 和 `tests/webkit.sh` 平时就是这样安静地跑的。动了 `app/`、`tests/app.sh`、`tests/app.swift`、`tests/wk.swift`，要核对一遍有没有做到：

```bash
swiftc -O -o app/build.noindex/quiet tests/quiet.swift
app/build.noindex/quiet tests/app.sh
app/build.noindex/quiet tests/webkit.sh
```

它一边跑测试，一边每 0.1 秒看一次最前面的程序和屏幕上的窗口。最后一行是「结果：安静」才算过。屏幕锁着时测试也能跑，但那时最前面的一直是登录窗口；要核对「没有到最前面」这一项，得在屏幕没锁的时候跑一次。

有十三项非要窗口真的在最前面、或者真的要用剪贴板才测得了，清单和原因在 `tests/app.swift` 的 `needFront`。它们平时不跑，`tests/app.sh` 只报有几项没测。要跑：

```bash
MDNOTE_TEST_FRONT=1 tests/app.sh
```

这时测试的窗口会出现在屏幕上并拿走键盘一分钟左右，剪贴板会被借用，用完原样放回。只在用户同意、并且这一分钟不碰键盘和鼠标的时候，由人来跑。AI 不许自己设这个开关。发布前跑一次。

选中一长段字时，系统可能在旁边摆出「写作工具」的小图标，那是一个不透明的小窗口。两个测试程序里都把这一步关掉了，用的是系统没有公开的类（见 `tests/wk.swift` 末尾和 `tests/app.swift` 的 `noWritingTools`）。系统改了以后它如果又冒出来，测试里「没有打扰人」那一项和 `tests/quiet.swift` 都会报出来。
