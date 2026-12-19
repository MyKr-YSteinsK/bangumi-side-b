# Bangumi Side B 运行手册

命令默认在仓库根目录执行。已落地的保护边界见根 [AGENTS.md](../../AGENTS.md)，当前 SQLite、候选和分支观察见 [CURRENT_STATE.md](CURRENT_STATE.md)。

## 源码与开发环境

- Python 最低 3.11，依赖与开发工具范围以 `pyproject.toml` 为准。Windows 接手时已用既有 `.venv/Scripts/python.exe`，版本 3.14.6，SQLite 3.50.4，httpx 0.28.1，Pillow 11.3.0。CI 使用 Python 3.11。Node 可用于校验原生 JavaScript 语法，构建和运行不依赖 Node。
- 新检出先核对官方 origin、分支和工作树。已有可用 `.venv` 可直接使用。需要新环境时运行以下命令；Windows 可以直接调用解释器，Linux/macOS 用 `.venv/bin/python`。

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -m bgm_side_b --version
.venv/Scripts/python.exe -m bgm_side_b --help
```

- 应用版本由 `src/bgm_side_b/_version.py` 和 `pyproject.toml` 共同确定。`CHANGELOG.md` 参与构建 Settings 更新记录。纯内部重构和交接文档整理无需例行改版本。本机源码版本调整后，可以用 `python -m pip install --no-deps -e .` 刷新已有开发环境的包元数据。
- 可选择测试所需浏览器。已用 `python -m playwright install --list` 核对本机 Chromium、WebKit 存在。新环境安装使用 `python -m playwright install chromium webkit`，Linux 系统依赖按 CI 工作流处理。

## 数据和输出位置

| 位置 | 用途 |
| --- | --- |
| `workspace/data/bangumi-side-b.sqlite3` | 本机事实，`bangumi-side-b-archive` schema 2。数据库和备份留在本机。 |
| `workspace/covers/<ID>.webp` | 已校验的作品封面。缺失或损坏按现行验证处理。 |
| `config/bangumi.toml` | 同步、过滤、人工排除与自动排除设置。自动排除的刷新以授权和真实证据为准。 |
| `config/quarter-overrides.toml`、`config/japanese-overrides.toml` | 用户明确确认的季度和日本性裁决，职责独立。 |
| `config/source-rules.toml`、`config/allowed-tags.toml` | 精确的来源映射和标签白名单。 |
| `dist/site`、`workspace/build-state.json` | 正式生成树和增量构建状态。保留上次可用输出，以及恢复所需的 staging/backup。 |
| `workspace/reports`、`workspace/state/prepared-release.json` | 本地运行报告与候选绑定。真实发布报告可用于追溯。 |
| `docs/delete/` | 本机隔离的待清理材料。Git 忽略此目录。 |

跨机器恢复时，在没有进程写入的条件下从受控备份恢复 SQLite 和对应的已验证封面，保留原机备份。仓库源码无法还原真实归档数据。恢复后用 `bgmb audit` 和 `bgmb status` 核查，需要时再离线 `bgmb build --all`。未知 schema 应停止、保护原库并查明来源。

## 命令与副作用

| 命令 | 意义 |
| --- | --- |
| `bgmb --version`、`bgmb --help` | 检查应用身份和实际参数。 |
| `bgmb audit`、`bgmb review [YEAR MONTH]` | 只读检查本机 facts、可发布季度或 REVIEW。audit 通过表示聚合检查通过，单个目标季度的 facts/covers 与 REVIEW 仍可从其结果和状态单独核对。 |
| `bgmb status`、`bgmb doctor --local` | 检查本地 SQLite、站点和 prepared 状态。status 快速检查 build state 与部分文件，doctor 做更完整的本地验证。无 `--local` 的 doctor 也查询 Git 远端。 |
| `bgmb build --all` / `bgmb build YEAR MONTH` | 离线生成或更新 `dist/site`、build state 和本地报告。 |
| `bgmb serve --port 8000` | 预览已有站点 `http://127.0.0.1:8000/bangumi-side-b/`。 |
| `bgmb sync YEAR MONTH [--refresh-existing]` | 需要本次 live 授权。成功提交事实与封面后可能自动构建受影响范围。不完整状态须保留旧可用产物。 |
| `bgmb assign`、`bgmb classify` | 按人工决定进行变更；未知作品的 `assign` 导入可能联网，须先取得 live 授权。 |
| `bgmb release prepare` | 审计、离线收敛 build、校验实际树、dry-run 并写准备状态，期间会只读访问 Git 远端。 |
| `bgmb release publish` | 另行授权的发布。绑定当前源码、实际候选树、`origin/main` 与准备时的 `gh-pages`，通过一次普通 push 发布。 |

发布操作及命令例子见 [用户指南](../USER_GUIDE.md) 和 [发布说明](../publish.md)。应用版本与 Pages 批次的关系见 [版本说明](../releases.md)。项目源码 SHA 只能追溯 tracked 输入；要证明某个站点的内容，核验候选文件树和发布记录。

### 复查评分人数与跨季证据

获授权后先保全 SQLite、封面、配置、站点和构建状态。分别统计原自动排除、新增、恢复和人工排除。用 canonical detail 找出值得复核的项目，再看作品官网和排期。评分人数少只说明参与人数，不能由此断定作品质量。新增豁免只认用户确认的 ID，保持 `archive_config.py` 的批准集合与 `config/bangumi.toml` 一致。让同步事务重新计算自动排除，逐一核对报告、季度归属、封面与离线清单。

区间命令从新到旧处理。旧季首播回填会改变下季续播，必要时按旧到新单季复验。2026-12-19 复核七月时，上一季的 `616453` 正片接口返回 404。缺少证据时保留失败，不能把 404 当作没有续播。该次只在此 ID 和此错误上采用 [Bangumi 官方归档](https://github.com/bangumi/Archive) 的 `dump-2026-12-15.210342Z.zip` 正片记录。校验归档成员 CRC、提取文件摘要、本机身份、类型、集数与连续集序，12 集从 4 月 5 日逐周至 6 月 21 日。正常写锁、恢复、同步事务和判定逻辑照常执行。其他错误仍须中止。此为单次补证，常规命令没有自动回退。再次遇到 404 时先重新核实来源和完整性，不复用历史日期推定新事实。

## 写命令冲突与中断恢复

- `sync`（含自动 build）、`assign`、`classify`、`build`、`release prepare` 和 `release publish` 在整个命令期间独占 workspace 写锁。收到 `workspace writer busy` 时，等当前写命令结束再重试。进程退出或被终止时内核释放锁。保留 `workspace/writer.lock`，删除活跃锁文件可能让两个写者进入不同的锁。
- Windows 虚拟环境的启动器与实际持锁的 Python 进程可能有不同的 PID。故障注入时，启动器退出后仍可能短暂收到写锁拒绝。Plan-102 R1 在隔离工程中连续 24 次观察到这个窗口，最长约 34ms。仅测试工具在终止子进程后限时探测实际锁，拿不到就失败。生产 CLI 继续在锁不可用时立即拒绝，禁止跳过锁或删除恢复资料。参见 [Python 虚拟环境启动器](https://docs.python.org/3/library/venv.html)与 [Windows 文件锁的释放时机](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-lockfileex)。
- 若 status 显示事实 `recovery pending`，可先用离线 `bgmb build --all`。写者在读取配置前按 SQLite 提交标记恢复对应 TOML、封面和事实。封面阶段中断时检查受影响季度的 facts/covers 状态，在具备 live 授权后重跑原区间。此前已完整的季度按原有范围跳过规则处理。
- 若站点显示 `recovery pending`，关闭占用输出文件的程序，再运行 `bgmb build --all`。待恢复清单位于 `workspace/build-staging/recovery-*`，事实写集位于数据库旁的 `*.undo-*`。保留这两类目录、原库与现有站点。旧版未带清单的残余备份需人工比对。预览按请求读取磁盘文件，在构建中途可见不同代际；正式候选须通过完整校验。
- 遇到 `recovery conflict`，先另存用户修改与整个受影响写集。对照清单内的路径、原始证据和目标摘要，由维护者确定该文件应保留的版本。恢复到记录能识别的字节后重跑命令，再通过正常裁决命令重放另存的决定。不要通过删除证据或强制发布来处理冲突。

## 离线协议 v2 升级

1. 从 0.10.0 开始，CSS、应用脚本和 PWA 脚本的实际路径带有内容摘要。先保留同一代的 `dist/site` 与 `workspace/build-state.json` 备份。数据库、封面、人工配置与发布分支继续按原边界保护。
2. 用完整的本机资料运行 `bgmb build --all`，再用 `bgmb doctor --local` 检查。有已记录的受阻季度且只剩旧协议或损坏文件时，构建会指出季度和出错资源。可恢复经过验证的 v2 站点与对应 build state，或等本机事实完成后再构建。保留故障现场及备份。
3. 准备正式候选时重新运行 `bgmb release prepare`，为新源码和站点建立绑定。回退到旧源码时使用同一代的旧站点与状态副本。生产发布仍按独立授权。
4. 访问新版 Settings 时保持联网，确认应用刷新，然后重新下载需要的季度。旧 `bsb-*-v1` 缓存由用户决定是否清理。v2 的中断续传继续复用当前代已经验证过的字节。

若完整检查发现同长度损坏而增量构建仍写入 0 项，优先还原经过验证的同代站点和 build state。只有全部本机事实与封面准备妥当、写锁空闲、且没有待恢复写集时，才可把 `dist/site` 与 `workspace/build-state.json` 成对移到备份位置，再离线构建并运行 `bgmb doctor --local`。重建失败时可成对还原，保留原诊断证据。

## 任务恢复与交接

1. 在目标仓库根核对工作区、当前分支、用户改动和配置的上游，必要时查询真实远端。读根 [AGENTS.md](../../AGENTS.md) 指向的项目说明与当前状态，按任务补读长期决定、运行手册和专项约定。使用各自版本的历史证据，动态环境和运行状态由 Codex 实查。
2. 由 Codex 查阅[体验升级路线](体验升级路线.md)、当前状态和已开及已关闭的 Issue。按来源、Plan 编号和修订查重并核对依赖。优先恢复未完成任务。小修可直接处理。
3. 较大任务按[模板](PROJECT_INSTRUCTIONS.md)先发布 GitHub Issue，再回读完整正文，核对链接和授权后开始实施。发布结果不明先查询实际状态。无法核实则暂停对应实施。自拟 Plan 不得扩大用户授权。

界面开发使用隔离数据及 Chromium、WebKit 自动验证，按影响覆盖桌面、窄屏、触摸、键盘、减弱动效、异常状态和离线行为。取消人工测试阶段。记录使用的模拟条件和未测环境，不将自动化结果写成真机结果。数据 REVIEW 继续由用户裁决。

## 验证与接续

手机体验优先用 Chromium 和 WebKit 模拟 393×852、852×393，触摸、DPR 3。安全区按上右下左分别注入 59/0/34/0 和 0/59/21/59 CSS px，再缩短视口观察浏览器工具栏占用空间时的布局。此为测试输入。补测无安全区、普通桌面、减弱动态效果及放大字号，不能把这些结果写成实机数据。筛选回归见 `tests/test_filter_layout_browser.py`，包括横屏、旋转、搜索、末项触摸和双向 Tab。

转屏位置回归见 `tests/test_phone_rotation_browser.py`。记录转动前后的播出键、原节点、可见结果数和相对视口的偏移。检查首卡时用视口内的坐标发送触摸，先确认打开详情时 `scrollY` 仍为 0。Playwright 的 `Locator.tap()` 可能在触摸前主动滚动，曾将年度首卡从 348px 移到 0px。另在启用动画时记录视图变化中的 `innerWidth`、文档宽度和页面底部距离，不能只在动画结束后取样。

手机菜单回归见 `tests/test_mobile_menu_browser.py`。在回环站点做完整下载、取消移除、确认移除和断网恢复。跨页通知另用隔离缓存样本，故意打乱季度和进度的所属关系，再把旧读取延后到新状态之后。检查剩余动作和键盘焦点。触发通知时，关注仍能使用的按钮是不是原节点。切换到移除操作时，焦点应留在状态文字上。

转屏测试还要检查菜单保持打开时的变化。模拟安全区由页面的 resize 处理器更新，最好在打开后才绑定定位观察，关闭时及时注销。单独改 100% → 112% → 125% 字号能暴露另一类问题，触发器仍是 44px，面板已变宽。观察面板本身，延后一帧再调整受高度约束的浮层，避免在同一轮尺寸观察中反复更改高度。WebKit 会跳过没有明确键盘顺序的链接，菜单链接声明 `tabindex="0"`，不使用正数。

季度选择回归见 `tests/test_quarter_chooser_browser.py`。既测 8 个季度，也用缺季的多年目录检查首项、当前项和末项。检查真正的点击位置，不能只看按钮是否有尺寸。WebKit 轻点按钮时会先把焦点移到有 `tabindex="-1"` 的父级 `main`，此时若立即隐藏面板，关闭键可能收不到点击，重复点标题也会重新打开。点外部由 `pointerdown` 处理，焦点进入另一个控件时再判断是否离开。桌面定位和移动尺寸观察分开，复测从手机切到桌面且改变字号时是否产生 `ResizeObserver` 循环警告。另在 WebKit 回放 1440×900 切到 480×295 且字号加倍。即使文字最终没有换行，网格也可能按窄列的折行高度保留空白。对固定的短季节名和月份用单行，列数交给容器选择。

长片单回顶回归见 `tests/test_browse_return_browser.py`。从档案第二页带搜索词开始，滚到中段，再向回滑，检查收放与触摸中心。直接连点两次同一屏幕坐标，既要防止第二下打开刚露出的作品，也要验证正文焦点和下一个 Tab。WebKit 反向 Tab 可能自动滚到上方卡片。Chromium 触摸滚动时，上一张卡片仍可能显示键盘焦点框。分别验证键盘移焦和切回触摸。检查横屏只改变高度、页尾翻页、详情返回和空结果。

详情手势回归见 `tests/test_phone_gesture_browser.py`。先让档案卡片完成入场，再在实际 `pointerdown` 记录卡片和列表位置，避免把测试框架的滚动或入场的 8px 位移算成返回偏差。两种引擎用受控指针验证起点、方向、回位、被打断后继续拖动与历史。测回位位置时暂停动画并指定 `currentTime`，另查结束后回到原位。不能用一次固定延迟取样证明动画中断或流畅。Windows WebKit 可能在两次刷新之间走完整段动画。

对点击与缩放另用 Chromium 触摸输入。直接分派 DOM 事件不会产生浏览器补发的点击。测试连续右划时给出中间坐标和固定间隔的事件时间戳，等到最后一次移动再读位置。直接等待触摸指令返回曾读到前一个 40px 的位置，漏掉已发往浏览器的 44px 终点。另观察到触点从 3px 一步跳至 52px 后，普通按钮和详情箭头的下一次轻点都只收到按下与抬起，没有点击。保留原生判定，不在抬起时合成点击。验证缩放要读取 `visualViewport.scale` 的实际变化，再核对应用手势是否暂停。

纯文档变更直接检查 UTF-8、路径和锚点、适用版本、Issue 入口及 `git diff --check`，按影响演练接手。提交前核对变更清单，以实际改动决定定向回归。产品、数据、构建、PWA 或发布受影响时继续执行相应验收。按 D-015、D-016、D-027 核对正常源码交付触发的 CI。

```powershell
python -m ruff check --no-cache .
python -m pytest -m "not browser" -q
python -m pytest -m release_smoke -q
```

- 重验同步职责变更可先运行 `python -m pytest tests/test_admission.py tests/test_archive_sync.py tests/test_sync_replay.py tests/test_write_recovery.py -q`。其中 `test_cli_sync_replay` 在临时根目录走真实 CLI、SQLite 和构建，用合成 API 提供输入。跨版本对照可让两份源码各调用一次同一测试模块的 `replay(root, monkeypatch)`，分别给空目录，保持 fixture、静态资源、配置和更新日志字节一致，再逐步比较返回的映射。
- 构建变更优先跑 `tests/test_site_builder.py`、`tests/test_build_fingerprint.py`、`tests/test_incremental_writer.py` 和 `tests/test_sync_build_integration.py`。比较全量与增量时，固定版本、更新日志、静态字节、Pillow/libwebp、合成 SQLite 和封面。需要保留季度的两次实验应从相同的上次可用树与 build state 开始。中断与实际候选绑定另见 `tests/test_write_recovery.py`、`tests/test_unified_release.py` 和 `tests/test_release_workflow.py`。
- 公共资源身份变更另跑 `python -m pytest tests/test_retained_resources.py tests/test_versioned_assets_browser.py -q`。该组在隔离目录生成三代站点，浏览器测试使用本机 Chromium 与 WebKit。
- Archive 路由与异步选择回归入口为 `python -m pytest tests/test_archive_routing_browser.py -q`。它从合成 SQLite 生成 v2 站点，覆盖两种浏览器和重叠请求。交互用例在 `tests/test_unified_site_browser.py`，其中 `-k "scope or pagination or shared_url or draft or standalone or keyboard_focus or ime_commit"` 可定位共享路由、移动操作和焦点。改动影响应用主脚本时，用 `python -m pytest tests/test_pwa_browser.py -q` 核对完整 PWA 组。
- 海报对话框在原生 `close` 事件中移除。测试按 Esc 或点遮罩后要等待节点脱离 DOM 再清点，直接读数量可能仍为 1。点海报本身应保持打开。
- `tests/test_detail_cover_browser.py` 在列表缩略图成功后仅拦截版本化原图。先挂起请求，依次返回 404、无法解码的图片和禁止缓存的可用原图，验证手动重试次数、焦点、正文位置以及放大时复用同一图片。再检查快速返回、切换作品、旧请求晚到和历史返回。配合 `tests/test_unified_site_browser.py -k "preview or lightbox"` 和完整 PWA 回归。
- `tests/test_filter_layout_browser.py` 用长标签、长列表、模拟安全区和真实焦点验证筛选。分别测量开头、中间、末尾，检查选项区与操作区的矩形以及中心命中。覆盖横屏 667×320、852×393 和正反向键盘遍历。配合 `tests/test_mobile_webkit_browser.py -k filter` 验证前进后退时的草稿处置。
- `tests/test_empty_results_browser.py` 覆盖长条件与实际命中、修改搜索、清除后的焦点和后退、媒介没有记录。同步跑 `tests/test_unified_site_browser.py -k "ime_commit or shared_url"`，保持输入法组词期间已有条件和列表稳定。两个引擎都可能把横排 flex 子元素的可见文本读成两行，按钮改版时同时核对文本与移除符号位置。
- `tests/test_pagination_browser.py` 在两个引擎上检查实际页码命中、断行、焦点、返回、视图和搜索。数字用“第 N 页”定位，方向按钮用“上一页”“下一页”。长分页选取 229 条模拟播出记录，默认 20 条一页，最后一页 9 条。手机季度连续浏览应隐藏分页。
- `tests/test_browse_layout_browser.py` 核对首卡位置和标题、资料、评分、徽标的实际布局。跨年样本用目录回放，季度看首播日期，档案同时看所属季节。按 `scrollWidth` 与 `scrollHeight` 检查截断时也要数首屏完整作品，避免换行使列表过疏。
- 用 `python -m pytest tests/test_browse_layout_browser.py -k enlarged -q` 检查大字号。固定视口后调整 CSS 根字号，同时检查页面总宽、按钮中心命中、长标题和评分、输入内容、范围和排序菜单末项。菜单打开期间再改字号，核对选中项、锚点与关闭后的焦点。对照默认字号首卡位置时要使用同一批数据和同一滚动起点。模拟结果不代表系统文字大小、双指缩放或真机表现。
- 外观、首屏和编辑回归用 `python -m pytest tests/test_appearance_browser.py tests/test_browse_layout_browser.py tests/test_browse_edits_browser.py tests/test_mobile_webkit_browser.py -q`。在 Windows 并行跑回环服务时，使用共享的 `_server` 分配独占端口。若构建出的 CSS 与浏览器读到的样式不符，先核对响应和端口所属进程。复用地址可能让不同测试服务共用同一端口。
- `tests/test_detail_return_browser.py` 覆盖季度与档案的返回提示。检查原节点和播出记录键、可见焦点、点击位置、动画与清理，包含一部作品首播和续播相邻的样本。配合 `tests/test_unified_site_browser.py -k standalone_detail_edge_drag` 核对独立应用手势，`tests/test_archive_routing_browser.py` 检查迟到响应。手势模拟不代替真机结果。
- 工作区焦点和慢响应入场用 `python -m pytest tests/test_mobile_focus_browser.py tests/test_quarter_arrival_browser.py -q`。检查桌面与手机之间来回切换、焦点与历史、无对应记录的滚动、七月 JSON 放行前后逐帧透明度、节点身份和入场次数。时间敏感用例以实际信号或浏览器帧为界。Windows CI 曾因后台心跳启动超过 30ms 而误报，`tests/test_progress.py` 改用实际写入事件和有界等待，并核对线程结束。
- 首页与档案故障用 `python -m pytest tests/test_entry_recovery_browser.py tests/test_pwa_browser.py::test_verified_local_scope_after_online_index_failure -q`。旧版可复现等待时无入口、损坏索引触发脚本错误、手机无法重试。检查同一 URL、请求次数、实际命中、前进后退和响应晚到。拦截请求时区分浏览器发出请求与测试拿到拦截句柄。Chromium 对空体 503 的 `response.finished()` 曾长时间不返回，改以有界等待确认页面确实接收状态或读完 JSON 后再核对当前选择。WebKit 可能在离开首页时取消原请求，以最终导航验证用户选择。
- 慢注册回归应先确认测试服务器收到 `sw-v2.js` 请求，再测 5.2 秒后的注册状态或发起首次入队。服务器至少延迟 7 秒，且需等测试放行。仅用固定延迟时，采样晚开始 2.6 秒即可读到 ready，误判注册过程。遇到设置页短时限失败，保留原日志和时限，独立复测，检查目录与本机数据到达顺序。
- 用 `python -m pytest tests/test_settings_appearance_browser.py -q` 检查菜单进入设置、外观切换和迟到目录。以设备的 CSS 宽度与 `visualViewport.width` 两者中较小的值复核各按钮边缘，配合真实坐标点按和文字矩形检查。布局溢出时 Chromium 可能把 `innerWidth` 一起撑宽，单比较 `scrollWidth` 会漏报。测设置锚点时同时记录标题在目录返回前后的位置。用户已滚走或通过历史恢复阅读时，不能再定位到标题。
- 设置页初次出现范围控件时，离线能力仍可能处于注册中。单独测进度时可暂扣目录响应，待注册及启动队列写入完成后放行，确认下载按钮可用再操作。跟踪原按钮节点、焦点、选项展开状态和存储估算次数。冷启动另测目录先到的次序，在 `bsb:pwa-state` 事件中对照 capability、queue.json、controller-change 和实际启用状态。
- 用 `python -m pytest tests/test_settings_recovery_browser.py tests/test_pwa_browser.py -k "settings or pause_resume_and_network_recovery" -q` 复查设置页。先让目录返回并展开范围，之后允许注册但暂扣季度读取，再发应用提示。下载按钮应在季度读取结束前启用，原范围菜单仍保持展开。反向测试先下载一个季度，再扣住目录响应，打开本机菜单后放行。重连场景中让任务在新的目录返回前完成。测本机失败的重试时，在按钮点击的捕获阶段才解除故障，避免后台通知提前完成恢复。
- 用 `python -m pytest tests/test_update_notice_browser.py -q` 在双引擎注入更新信号，检查延迟、遮挡、命中、焦点与失败恢复。真实等待中的应用和已验证季度切换另跑 `tests/test_pwa_browser.py`。核对提示状态读取各节的 hidden 属性，操作前先打开页头入口。
- WebKit 从设置快速重载或切页若报 `Context is stopped`，记录 `pageerror` 的名称和离页时尚未结束的 Cache 操作。Plan-100 复现 `Cache API operation failed` 时，空闲下载队列在 `pagehide` 前约 1ms 被写回。先跑 `python -m pytest tests/test_pwa_browser.py -k "registration_failure_with_unwritable or persisted_queue_waits"`，分别检查空队列零写入与未完成任务保全。不能靠忽略页面错误通过验收。
- 用 `python -m pytest tests/test_batch_selector_browser.py -q` 检查批量范围。单独以大字号进入，再连续转向，分别量按钮文字行数、边界和中心命中。暂扣一次绘制，送回扩充的目录并在旧计数上点击，须先核对范围且队列为空。移动 WebKit 不支持 Playwright 的鼠标滚轮。用触摸后滚动验证迟到的失败提示不夺回阅读位置。
- 用 `python -m pytest tests/test_offline_library_browser.py -q` 检查已保存季度的菜单、原生链接、联网恢复、取消和移除。先暂扣一张封面，取消生效后放行，验证未完成包。另一次在最终保存中请求取消，放行保存后才能等到队列取消，已落盘的季度仍可用。Windows WebKit 模拟断网时，点击、回车和直接导航都可能返回浏览器内部错误。先在断网模拟中调用 `readActiveQuarterData` 核验，再关闭回环 HTTP 服务、退出模拟断网，点链接验证来源不可达时的原生导航。只在重开作品成功后计入离线导航通过。
- 用 `python -m pytest tests/test_settings_tasks_browser.py -q` 检查 48 季目录、较早的已下载季度、焦点、两季进度与失败详情。WebKit 中跨导航预写队列与启动恢复可能互相覆盖，显示层用一致的缓存读取样本。实际缓存读写由完整 PWA 组和独立回环下载验证。设置页还包含更新日志的小标题，定位主标题时同时限定一级和完整名称。
- 季度弱网用 `python -m pytest tests/test_quarter_recovery_browser.py tests/test_quarter_arrival_browser.py -q`。扣住版本化 JSON 请求，再执行查询、改变窗口、切视图、打开作品或由直链进入。分别回放 503、损坏 JSON、错误季度、增减记录和重复标识。核对重试次数、选中项、返回焦点与再次到达的视图。改变检索样本的记录编号时，使用 `_route_quarter_rows` 同步生成静态行和 JSON，避免把故障样本当作正常分页数据。
- 详情阅读的独立入口为 `python -m pytest tests/test_detail_reading_browser.py tests/test_mobile_focus_browser.py tests/test_appearance_browser.py -q`。长标题、连续字符串、标签与别名在 360、393、430、768、1440 宽度检查。每次验证返回栏可见、海报能移出、面板无横向溢出。档案先返回 503 再由测试放行回环请求，对照重试成功与等待中退出两条路径，核实选择、历史与详情缓存。
- 详情返回的定向入口使用 `python -m pytest tests/test_archive_routing_browser.py tests/test_unified_site_browser.py -k "detail_return or closes_pending_detail or desktop_return or detail_failure_stays_same_origin or standalone_detail_edge" -q`。回环服务按实际请求放行季度响应和 503，验证等待、迟到响应、焦点、URL 与一次返回。standalone 模拟覆盖等待、失败、成功和 Quarter 的手势取消与确认。
- 对照应用脚本时，用同一个隔离样本固定事实、封面、配置、版本和更新日志，依次构建旧脚本、增量新脚本和同输入的干净全量。逐文件比较内容摘要与路径，核对季度 `data_revision`、资源 `revision`、无写入重跑的 mtime 与受阻季度旧脚本引用。
- 默认 CI 跑 Python 3.11 的 Linux/Windows 非浏览器测试与 Linux Chromium release smoke。手动 Deep regression 才会跑完整 Chromium 和 WebKit 集。源码与工作流位于 `.github/workflows/`。回归依赖 fixtures、loopback HTTP 和临时 Git 仓库。需要避免 Windows 历史临时目录权限问题时，给 pytest 的 `--basetemp` 指定 `workspace/tmp/` 下本次未使用的目录。
- 事实变更跑候选发现、规则、REVIEW、事务和增量构建用例。重点检查重复执行、失败中断和目标/全局影响。本地构建或 PWA 改动查候选文件树、离线资源闭包、完整包替换及老数据/应用组合。真机、真实弱网、真实 Bangumi 与生产 Pages 按任务授权分别验收。
- 在 [当前状态](CURRENT_STATE.md) 写回本轮 Issue、验证、未测项、依赖与下一步。确认源码分支、配置上游和部署副作用，只暂存本轮改动，按根约定提交和普通推送。核对实际远端 HEAD 和同一 SHA 的 Linux、Windows、Chromium CI。失败时先定位原因、修复并复验，遵守已有推送权限，不重复盲推。
- 三项 CI 全绿后在原 Issue 写回结果、提交和 CI 链接，结案后按实测结果制定下一轮 Plan，顺序推进。中断时按远端与最新回执恢复，避免重复提交、推送或新开同一任务。

### 重测 Archive 浏览性能

在项目根目录运行。将对照版本从 `git archive <commit>` 解包到 `workspace/tmp/`，取其中的 `static/js/app.js`。只测当前源码时可省略 `--baseline-script`。输出目录每次用新名称。

```powershell
python -m tests.bench_browse --output workspace/tmp/browse-online --baseline-script workspace/tmp/browse-baseline/static/js/app.js --engine chromium --samples 5
python -m tests.bench_browse --output workspace/tmp/browse-local --baseline-script workspace/tmp/browse-baseline/static/js/app.js --engine chromium --engine webkit --offline-only --samples 5
```

脚本从同一批合成 SQLite 事实、封面和当前构建输入分别生成并校验 v2 站点。所有请求走 loopback。线上模式使用全新浏览器上下文并阻止 worker，另测新浏览器进程及同上下文二次导航。基线与新版交替采样。按需要用 `--scenario` 选子场景，`--engine webkit` 对照另一引擎。两条命令可依次运行，测量期间避免同时运行其他浏览器和构建任务。

开启新样本先核对选中范围和首批真实播出记录。读 `measurements.json` 的壳、可用结果、首个可见已载封面、用户操作时间、资源和应用工作计数。`ready.frame` 是真实非空结果、`aria-busy=false`、可操作搜索及画面更新机会的观测。封面在短视口或压力样本中可能没有时间样本，应单列可观察次数。`readJson` 包含响应体读取和解码。各数据路径的 Resource Timing 单独判断串并行和实际字节。离线模式先下载两个季度，在已打开页面断开网络后切换到仅本机，记录校验耗时、覆盖和无远程补齐。真实设备和生产网络会有不同结果。

## 专项文档与代码入口

- 领域证据与裁决由 [日本范围规则](../country-filter.md)、[API 字段记录](../api-field-notes.md) 及 `discovery.py`、`admission.py`、`sync_candidate.py`、`rules.py`、`sync.py`、`adjudication.py` 维护。
- 数据读写在 `database.py`、`repository.py`、`media.py`。生成链路见 [静态构建](../static-build.md) 与 `src/bgm_side_b/build/`。
- [视觉系统](../visual-system.md) 对应 `static/css/site.css` 和 `static/js/app.js`。[PWA 合同](../pwa.md) 对应 `static/js/pwa.js` 和 `static/pwa/sw.js`。发布编排和候选校验在 `src/bgm_side_b/release/`。
