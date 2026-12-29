# 改这个工具的代码之前

这一份给要**改代码**的人和 AI（Claude、Codex 都适用）。只是**用**这个工具去读批注、提建议的 AI，看 [给AI的说明_MD批注.md](给AI的说明_MD批注.md)。
为什么这样做记在 [DECISIONS.md](DECISIONS.md)，要做和不做的记在 [BACKLOG.md](BACKLOG.md)，每版改了什么记在 [CHANGELOG.md](CHANGELOG.md)。

## 东西在哪里

| 什么 | 在哪里 | 谁能动 |
|---|---|---|
| 源码 | 这个文件夹（git 仓库） | 在这里改、在这里测 |
| 装好的那一份 | `~/.local/lib/md-notes/`、`~/.local/bin/mdnote`、`/Applications/MD 批注.app` | 只通过 `./install.sh` |
| 用户的记录 | `~/.local/share/md-notes/`，和每个 MD 旁边的 `X.批注.jsonl`、`images/` | 只通过工具自己 |

版本号只写在 `mdnote_core.VERSION` 一处。Dock 里的应用有它自己的版本（`CFBundleShortVersionString`），只有 `app/` 变了才改。
最低 Python 3.9（macOS 自带的那个），只用标准库。

## 绝不拿真文件做测试

- 测试和试验只用临时文件夹里自编的内容，每次都设临时的 `MDNOTE_DATA` 和 `MDNOTE_PORT`。漏设 `MDNOTE_DATA` 时，源码文件夹里的这一份会拒绝运行（它不然就会去写用户真正的记录）；不要用 `MDNOTE_LIVE=1` 绕过去，那是留给用户自己的。拷到别处、没有 `.git` 的一份没有这道保护，更要自己设好。
- 不碰装好的那一份、8802 端口上的服务、用户的记录文件夹和用户的任何文档。对 8802 只能发 `GET /api/ping`。
- `install.sh` 的演练必须同时给临时的 `MDNOTE_PREFIX` 和 `MDNOTE_APPDIR`。测试构建的应用用 `MDNOTE_BUNDLE_ID=local.md-notes.test` 和 `MDNOTE_APP_NAME="MD 批注 Test"`，不对 `local.md-notes` 发任何指令。
- 只停自己启动的进程，按进程号停。做完把自己的服务、浏览器、测试应用都收掉。

## 六条保证（这就是「核心」）

「核心」不是一个新的库，是对用户数据的六条保证。不能为了让一个功能好做而放松其中任何一条。
动了「谁负责」那一栏里的函数，要另一个人（或另一个 AI）独立审一遍，并做发布清单里的真文件检查。

| # | 保证 | 谁负责 | 钉住它的测试 |
|---|---|---|---|
| 1 | 来回不变：切开再拼回去，和文件一个字节不差；打开不会改文件 | `core.split`、`joined`、`Doc.read` | Split.test_roundtrip_and_keys、test_no_change_on_open、Misc.test_crlf_and_bom_kept |
| 2 | 正文不丢：每次替换前留一版，写入是原子的，别的程序同时写会被发现 | `Doc.write`、`_put`、`keep_version` | Parallel 整组、Misc.test_versions_kept、test_xattr_survives_save |
| 3 | 批注记录只追加：旧行不重写，坏行留着并报告，读不了就报错，本机第二份能补回来 | `Doc.append`、`events`、`mirror` | Log.test_torn_last_line、test_unreadable_log_is_an_error、test_lost_log_can_come_back |
| 4 | 批注的位置不乱跳，批注不丢：不做模糊匹配，旧的段名照样认 | `core.split`、`locate`、`ops.place`、`ops.follow` | Anchors 整组、Mark.test_mark_follows_text、Deep.test_names_from_1_1 |
| 5 | 先同意再改。AI 新增、修改、删除和标签都须审批。受保护文件的外部新增先看差异再认可。读取不合入、不推进认可版 | `core.reconcile`、`Doc.strict`、`mdnote_document`、`mdnote_proposals`、`ops.suggest`、`decide`、`pending`、`unlinked` | Approval、Review.test_ai_cannot_set_labels_or_touch_plain_md、tests/test_approvals.py、tests/test_moved.py |
| 6 | 只在本机：只听 127.0.0.1，检查 Host、Origin 和口令 | `mdnote_server` | Server.test_guards、test_images_only_if_referenced |

跟着来的几条规矩：

- 批注文件里新的记录种类、新的字段只能是「多出来的」。1.2 与 1.3 的代码要读得了新代码写下的东西，退回上一版才安全。加了新记录的功能，要用 `tests/oldreader.py` 测两个旧版。旧版读取会写正文，必须用隔离副本。
- 规则写在 Python 里（core、ops）。页面要用到推出来的结论，优先让服务算好放进数据里。同一条规则不要有第三份；非要有两份，就加测试把两份钉在一起（见 `tests/test_contract.py`）。页面怎么摆的规矩（按标签看时留下什么、谁放在谁下面、目录）只在 `static/render.js` 里有一份，页面和导出共用，见 DECISIONS。
- 引用方向：`mdnote_core` 只用标准库；拆出的模块按 `tests/test_contract.py` 的 `LAYER` 自底向上引用，`mdnote_ops` 协调操作，`mdnote_export` 引用 core、ops、markup、output、tikz，markup 和 output 只依赖 core 及标准库；服务和命令行引用它们；页面只说 HTTP；应用只通过本机 HTTP 和 `mdnote` 命令和工具打交道。
- 给用户看的字用平常的中文：短句、常用词，不用箭头和缩写。
- shell 脚本里，变量后面紧跟着中文时写成 `${名字}`，不写 `$名字`：系统自带的 bash 会把中文的一部分当成变量名，中途停下（有测试）。

## 维护上限

- 二轮开发先读 [工程约定](ENGINEERING.md) 和 [阶段计划](ROADMAP.md)。每个模块只有一个明确职责、一个对外入口和对应测试。评审意见与已通过的验收分开记录。

- `tests/test_structure.py` 按物理行数检查。产品超过 500 行复核职责，最多 800 行。测试最多 1000 行。M5 已清空历史超限名单，禁止靠改名、压行和删测试绕过检查。
- `static/app.js` 统一登记和清理页面监听。先确认失败用例，再修行为，最后单独检验模块搬移。搬移测试类要在 `tests/test_structure.py` 的 `MOVED` 保留原名对应关系。浏览器从 `tests/e2e.mjs` 启动，按场景名和分组验收，缺少两个旧版标签时不能作为发布证据。
- 单独跑 `node tests/latency.mjs` 测无焦点窗口的通知、取回、页面变化和两帧耗时。另报从命令启动到两帧的耗时，后备检查错开写入时点。仍只用临时资料。

## 怎么测

```bash
tests/run.sh                 # 全部：底层、服务、约定、安装演练、渲染、无头 Chrome 十六组。同时跑，一分多钟
NO_BROWSER=1 tests/run.sh    # 没有 Chrome 时：只跑不用浏览器的
tests/webkit.sh              # Safari 的引擎。动了页面就要跑
tests/app.sh                 # 应用窗口。动了 app/ 或 mdnote open 就要跑。不到一分钟
node tests/e2e.mjs 3         # 某一组没过，先单独再跑一次这一组
```

要有 Python 3.9 或更新、Node.js 22 或更新、Google Chrome，`tests/webkit.sh` 和 `tests/app.sh` 还要 `swiftc`。在哪个文件夹里运行都行。

安装演练默认照中文终端来跑（`LANG=zh_CN.UTF-8`）。动了 `install.sh`，再在没有 `LANG` 时跑一遍：`MDNOTE_TEST_LANG= python3 -m unittest tests.test_install`。

## 测试要安静

用户在用这台电脑的时候，测试也可能在跑。测试、构建和试验都不许：让任何程序到最前面；摆出看得见或点得到的窗口；读写系统的剪贴板（存下来再放回去也不行）；在屏幕上打开浏览器、访达、面板、提示框；通过系统发按键和鼠标；用操作整个屏幕的工具去点页面。

- 应用的新代码要往屏幕上摆东西时，从 `app/Desk.swift` 走，测试才能把它换成只记下来。
- 动了 `app/`、`tests/app.sh`、`tests/app.swift`、`tests/wk.swift`，用 `tests/quiet.swift` 核对一遍，最后一行是「结果：安静」才算过。
- 有十三项非要窗口在最前面或用剪贴板才测得了，在 `MDNOTE_TEST_FRONT=1` 后面，平时不跑。AI 不许自己设这个开关；用户同意以后由人跑。

细则、核对的命令和那十三项的由来，见 [tests/QUIET.md](tests/QUIET.md)。

## 发布清单

1. `tests/run.sh`、`tests/webkit.sh` 和 `tests/app.sh` 全过。用户同意以后，由人跑一次 `MDNOTE_TEST_FRONT=1 tests/app.sh`（见「测试要安静」）。
2. 真文件检查，只在**拷贝**上做：把 `files.json` 里登记的每个文档连同批注文件拷到临时文件夹，用临时的 `MDNOTE_DATA`，逐个确认：切开再拼回去和原文一样；页面的数据（`ops.view`）出得来；`mdnote check` 通过；旧版本和新版本对同一份拷贝给出的段和批注位置一样。
3. `CHANGELOG.md` 写好这一版，含固定的两行（格式和命令变没变、能不能直接退回）；「未发布」清空。
4. `mdnote_core.VERSION` 和 CHANGELOG 最上面一版一致（有测试）。
5. 提交、打标签，然后 `./install.sh`。
6. `./install.sh status` 和 `GET /api/ping` 报的是新版本。页面「更多」里也是。
7. 知道怎么退：`./install.sh rollback`（只退工具，`/Applications` 里的应用不跟着退）。

## 什么叫做完

装上了；`/api/ping` 里看得到新版本；CHANGELOG 写了；这次改动牵涉到的文档在同一次提交里改了；用户自己用过一次。少一样都不算做完，要在交接里写明还差什么。

## 两个 AI 一起做的时候

- 一件事只有一个负责的，另一个只审不改。负责的是谁，写在 BACKLOG 的那一条后面。
- 状态记在仓库的文件里（BACKLOG、CHANGELOG、DECISIONS），不记在某一个 AI 的记忆里。
- 只有一方提交。另一方把改动留在工作区或者交补丁。

## 冻结

用户可以在考试前宣布「冻结」。冻结期间只修问题：不加功能，不改页面的样子，不动六条保证的负责函数。

## 这是公开仓库

进仓库的任何文件里都不写：真实姓名、邮箱、个人文件夹的路径（`~/…` 这样通用的写法可以）、课程名、学校名、考试的名字和日期、用户文档里的内容。测试用的内容自己编。提交之前自己看一遍改动；往公开仓库推送之前先问用户。

## 故意不引入的

自动构建服务（CI）、提交钩子、问题跟踪和看板、插件系统、新的第三方依赖、打包 Python 的外壳（Electron、Tauri 一类）。理由见 DECISIONS.md。想引入其中任何一样，先问用户。
