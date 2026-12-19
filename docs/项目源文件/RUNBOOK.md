# 维护与故障恢复

从仓库根执行。查 [快速接手](00-START_HERE.md) · [验证入口](#验证与接续) · [数据位置](#数据和输出位置) · [中断恢复](#写命令冲突与中断恢复) · [资料分工](#资料写回)。

## 任务恢复与交接

先读根 [AGENTS.md](../../AGENTS.md)、[项目说明](PROJECT_BRIEF.md)和[当前状态](CURRENT_STATE.md)。确认项目是 `MyKr-YSteinsK/bangumi-side-b`。保留用户的工作树、暂存区和本机资料。

```powershell
git rev-parse --show-toplevel
git status --short --branch
git branch -vv
git rev-parse HEAD
git rev-parse --abbrev-ref --symbolic-full-name '@{u}'
git log -3 --oneline
```

只有源码快照时可以读文档、检查版本和跑隔离测试。缺少 Git、上游或本机数据的事实留待核实。需要远端时，核对 origin 的读取与推送目标、当前 Git 作者和 GitHub 身份，确认输出不含凭据。以下命令适用于当前 `main` 与 `origin/main`。

```powershell
git ls-remote origin refs/heads/main refs/heads/gh-pages
gh issue list --state all --limit 10
gh run list --branch main --event push --commit (git rev-parse HEAD)
```

恢复指定任务时，用 GitHub 读取完整正文与评论。命令行可用 `gh issue view 38 --comments` 查讨论，另用 `gh issue view 38 --json title,body,state,url` 核对原文，编号换成实际 Issue。

| 看到的情况 | 接着做什么 |
| --- | --- |
| 任务已立项，改动还在本机 | 核对最后有效修订、用户追加指示、未提交差异、上次成功检查及失败现场。只重跑必要步骤。 |
| 已提交，推送结果未知 | 查实际远端 SHA 和提交关系。远端已包含提交时直接查对应运行。缺失时保留提交，查清失败原因和剩余推送权限。 |
| 远端已更新，CI 仍在跑或未通过 | 对照目标 SHA、分支和 push 事件查 Linux、Windows、Chromium CI。未完成就继续跟踪。失败先看首个错误和日志，在同样条件下复现，再按授权修复及复验。 |
| 旧 Issue 未关闭，后续已有新任务 | 用当时的提交、实际 CI 和后续决定复核。证据齐全才能补记历史回执。范围取消时写明已做部分和未验项。 |
| 最近任务确已交付 | 根据用户最新目标和[体验路线](体验升级路线.md)选下一轮。查开放及已关闭的同名、同编号和修订。较大任务按[模板](PROJECT_INSTRUCTIONS.md)先发布 GitHub Issue，回读全文与链接再实施。 |

同一 Issue 记录目标、变化、验证中断位置和回执。在多轮任务中，先收完当前任务的必要验收，再定下一项。操作权限见[长期决定](DECISIONS.md)，新指示优先。接口访问与发布另核对本次授权。

## 源码与开发环境

最低 Python 3.11。[依赖声明](../../pyproject.toml)区分运行依赖与开发工具，CI 使用 Python 3.11。已有可用环境直接复用。新环境在仓库根执行以下命令。Windows 可直接用虚拟环境解释器，Linux/macOS 换成 `.venv/bin/python`。

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -e ".[dev]"
.venv/Scripts/python.exe -m pip check
.venv/Scripts/python.exe -m bgm_side_b --version
.venv/Scripts/python.exe -m bgm_side_b --help
.venv/Scripts/python.exe -m pytest -q tests/test_active_requirements.py
```

下文 `python` 和 `bgmb` 指同一环境。浏览器回归前用 `python -m playwright install --list` 查已安装的引擎，缺少时用 `python -m playwright install chromium webkit`。Linux 系统依赖见[深度回归](../../.github/workflows/deep-regression.yml)。Node 可检查脚本语法，构建和运行不依赖 Node。

应用版本见 [版本源](../../src/bgm_side_b/_version.py)。源码升版后用 `python -m pip install --no-deps -e .` 刷新本机元数据。用 `bgmb --version` 与 `python -m pip show bgm-side-b` 对照两个版本。

## 验证与接续

先复现要改变的行为。用同一组输入验证修复与原有行为，再覆盖相关失败、恢复和相邻操作。使用合成资料、回环服务和临时 Git 远端。保留上一轮有区分力的失败样本与日志。取消人工测试阶段，事实裁决仍由用户确认。

### 选择回归

[默认 CI](../../.github/workflows/ci.yml) 在 Linux 与 Windows 跑非浏览器测试，另跑 Linux Chromium 发布冒烟。手动触发的深度工作流运行整个测试集。以下为本机对应入口，按实际风险选择。文档改动核对编码、路径、锚点和版本，实际从入口演练，命令或产品行为变化追加相应回归。

```powershell
git diff --check
python -m ruff check --no-cache .
python -m pytest -q tests/test_active_requirements.py tests/test_cli.py tests/test_version.py
python -m pytest -q -m "not browser"
python -m pytest -q -m release_smoke
```

下表的路径均从仓库根使用。例子为 `python -m pytest -q tests/test_browse_edits_browser.py tests/test_empty_results_browser.py`。所有组用 `python -m pytest tests -q`。分组跑时按用例 ID 对照 `python -m pytest --collect-only -q` 去重，区分未覆盖、跳过、失败和复验。

| 改动 | 优先运行 | 要观察的结果 |
| --- | --- | --- |
| 准入与季度写入 | `tests/test_admission.py`、`tests/test_archive_sync.py`、`tests/test_sync_replay.py`、`tests/test_write_recovery.py` | 对照准入理由、调用、REVIEW、配置、事实和站点。跨版本用相同配置和合成数据，分别在空目录调用 `replay(root, monkeypatch)`。 |
| 构建与恢复 | `tests/test_site_builder.py`、`tests/test_build_fingerprint.py`、`tests/test_incremental_writer.py`、`tests/test_sync_build_integration.py` | 固定版本、更新日志、静态字节、Pillow/libwebp、SQLite 和封面，核对全量与增量。保留季度从同代旧树和 build state 开始。 |
| 候选和发布 | `tests/test_site_candidate.py`、`tests/test_unified_release.py`、`tests/test_release_workflow.py`、`tests/test_published_release_browser.py` | 只在隔离远端验证候选、真实文件树与目标绑定及中途变更。 |
| 资源版本和离线 | `tests/test_retained_resources.py`、`tests/test_versioned_assets_browser.py`、`tests/test_pwa_browser.py` | 覆盖保留季度、跨代引用、断网、下载中断、配额、损坏回退、更新与显式移除。应用主脚本变更也跑完整 PWA 组。 |
| 浏览与路由 | `tests/test_archive_routing_browser.py`、`tests/test_browse_edits_browser.py`、`tests/test_empty_results_browser.py`、`tests/test_pagination_browser.py` | 共享链接、输入法、粘贴、档案页码、历史前进后退、过期请求和失败重试。跨页路径另见 `tests/test_unified_site_browser.py`。 |
| 尺寸与操作 | `tests/test_browse_layout_browser.py`、`tests/test_phone_rotation_browser.py`、`tests/test_browse_return_browser.py`、`tests/test_filter_layout_browser.py` | 看真实命中点。检查大字、转向、草稿、键盘移焦与连续触摸。回顶后连点原位置不得打开海报。 |
| 导航和详情 | `tests/test_mobile_menu_browser.py`、`tests/test_quarter_chooser_browser.py`、`tests/test_detail_return_browser.py`、`tests/test_phone_detail_browser.py`、`tests/test_phone_gesture_browser.py` | 首帧与稳定后都测，涵盖读图失败、滚动、点按与右划、键盘、回到原卡以及重新打开。 |
| 下载与设置 | `tests/test_batch_selector_browser.py`、`tests/test_offline_library_browser.py`、`tests/test_settings_tasks_browser.py`、`tests/test_settings_recovery_browser.py`、`tests/test_update_notice_browser.py` | 核对所选季度与入队结果、断网等待与重试、更新提示、重载焦点和错误恢复。 |

### 手机界面

使用隔离站点的 Chromium 与 WebKit。对照竖屏 393×852、横屏 852×393、短横屏 852×325，触摸与 DPR 3。按上、右、下、左模拟 59/0/34/0 与 0/59/21/59 CSS px 的安全区。边界另测窄屏、桌面、100% 至 200% 字号。区分视口变化、页面字号、系统动态字体和屏幕缩放。

同时比较浅深色、键盘和减弱动态效果。检查触摸中心与边缘、内容遮挡、占位高度、URL、历史长度、滚动锚点和焦点。失败注入先确认测试请求到达回环服务，再验证等待、重试和恢复。记录浏览器环境与未覆盖项。设备模拟不能证明实体 iPhone、Safari、VoiceOver 或主屏幕安装已通过。旧回放的浏览器差异见[历史运行手册](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/RUNBOOK.md#验证与接续)。

### 重测 Archive 浏览性能

在项目根目录运行。将对照版本从 `git archive <commit>` 解包到 `workspace/tmp/`，取其中的 `static/js/app.js`。只测当前源码时可省略 `--baseline-script`。输出目录每次用新名称。

```powershell
python -m tests.bench_browse --output workspace/tmp/browse-online --baseline-script workspace/tmp/browse-baseline/static/js/app.js --engine chromium --samples 5
python -m tests.bench_browse --output workspace/tmp/browse-local --baseline-script workspace/tmp/browse-baseline/static/js/app.js --engine chromium --engine webkit --offline-only --samples 5
```

脚本从同一批合成 SQLite 事实、封面和当前构建输入分别生成并校验 v2 站点。所有请求走 loopback。线上模式使用全新浏览器上下文并阻止 worker，另测新浏览器进程及同上下文二次导航。基线与新版交替采样。按需要用 `--scenario` 选子场景，`--engine webkit` 对照另一引擎。两条命令可依次运行，测量期间避免同时运行其他浏览器和构建任务。

开启新样本先核对选中范围和首批真实播出记录。读 `measurements.json` 的壳、可用结果、首个可见已载封面、用户操作时间、资源和应用工作计数。`ready.frame` 是真实非空结果、`aria-busy=false`、可操作搜索及画面更新机会的观测。封面在短视口或压力样本中可能没有时间样本，应单列可观察次数。`readJson` 包含响应体读取和解码。各数据路径的 Resource Timing 单独判断串并行和实际字节。离线模式先下载两个季度，在已打开页面断开网络后切换到仅本机，记录校验耗时、覆盖和无远程补齐。真实设备和生产网络会有不同结果。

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
| `docs/delete/` | 已确认废弃但暂时无法安全清除的本机材料。Git 忽略此目录。 |

跨机器恢复时，在没有进程写入的条件下从受控备份恢复 SQLite 和对应的已验证封面，保留原机备份。仓库源码无法还原真实归档数据。恢复后用 `bgmb audit` 和 `bgmb status` 核查，需要时再离线 `bgmb build --all`。未知或更高版本应停止、保护原库并查明来源。

## 命令与副作用

| 命令 | 意义 |
| --- | --- |
| `bgmb --version`、`bgmb --help` | 检查应用身份和实际参数。 |
| `bgmb audit`、`bgmb review [YEAR MONTH]` | 只读检查本机事实、可发布季度或 REVIEW。audit 通过表示聚合检查通过，单个目标季度的 facts/covers 与 REVIEW 仍可从其结果和状态单独核对。 |
| `bgmb status`、`bgmb doctor --local` | 检查本地 SQLite、站点和 prepared 状态。status 快速检查 build state 与部分文件，doctor 做更完整的本地验证。无 `--local` 的 doctor 也查询 Git 远端。 |
| `bgmb build --all` / `bgmb build YEAR MONTH` | 离线生成或更新 `dist/site`、build state 和本地报告。 |
| `bgmb serve --port 8000` | 预览已有站点 `http://127.0.0.1:8000/bangumi-side-b/`。 |
| `bgmb sync YEAR MONTH [--refresh-existing]` | 需要本次 live 授权。成功提交事实与封面后可能自动构建受影响范围。不完整状态须保留旧可用产物。 |
| `bgmb assign`、`bgmb classify` | 按人工决定进行变更。未知作品的 `assign` 导入可能联网，须先取得 live 授权。 |
| `bgmb release prepare` | 审计、离线收敛 build、校验实际树、dry-run 并写准备状态，期间会只读访问 Git 远端。 |
| `bgmb release publish` | 另行授权的发布。绑定当前源码、实际候选树、`origin/main` 与准备时的 `gh-pages`，通过一次普通 push 发布。 |

发布操作及命令例子见 [用户指南](../USER_GUIDE.md) 和 [发布说明](../publish.md)。应用版本与 Pages 批次的关系见 [版本说明](../releases.md)。项目源码 SHA 只能追溯 tracked 输入。要证明某个站点的内容，核验候选文件树和发布记录。

### 复查评分人数与跨季证据

获授权后先保全 SQLite、封面、配置、站点和构建状态。分别统计原自动排除、新增、恢复和人工排除。用 canonical detail 找出值得复核的项目，再看作品官网和排期。评分人数少只说明参与人数，不能由此断定作品质量。新增豁免只认用户确认的 ID，保持 `archive_config.py` 的批准集合与 `config/bangumi.toml` 一致。让同步事务重新计算自动排除，逐一核对报告、季度归属、封面与离线清单。

区间命令从新到旧处理。旧季首播回填会改变下季续播，必要时按旧到新单季复验。2026-12-19 复核七月时，上一季的 `616453` 正片接口返回 404。缺少证据时保留失败，不能把 404 当作没有续播。该次只在此 ID 和此错误上采用 [Bangumi 官方归档](https://github.com/bangumi/Archive) 的 `dump-2026-12-15.210342Z.zip` 正片记录。校验归档成员 CRC、提取文件摘要、本机身份、类型、集数与连续集序，12 集从 4 月 5 日逐周至 6 月 21 日。正常写锁、恢复、同步事务和判定逻辑照常执行。其他错误仍须中止。此为单次补证，常规命令没有自动回退。再次遇到 404 时先重新核实来源和完整性，不复用历史日期推定新事实。

## 写命令冲突与中断恢复

- `sync`（含自动 build）、`assign`、`classify`、`build`、`release prepare` 和 `release publish` 在整个命令期间独占 workspace 写锁。收到 `workspace writer busy` 时，等当前写命令结束再重试。进程退出或被终止时内核释放锁。保留 `workspace/writer.lock`，删除活跃锁文件可能让两个写者进入不同的锁。
- Windows 虚拟环境的启动器与实际持锁的 Python 进程可能有不同的 PID。故障注入时，启动器退出后仍可能短暂收到写锁拒绝。Plan-102 R1 在隔离工程中连续 24 次观察到这个窗口，最长约 34ms。仅测试工具在终止子进程后限时探测实际锁，拿不到就失败。生产 CLI 继续在锁不可用时立即拒绝，禁止跳过锁或删除恢复资料。参见 [Python 虚拟环境启动器](https://docs.python.org/3/library/venv.html)与 [Windows 文件锁的释放时机](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-lockfileex)。
- 若 status 显示事实 `recovery pending`，可先用离线 `bgmb build --all`。写者在读取配置前按 SQLite 提交标记恢复对应 TOML、封面和事实。封面阶段中断时检查受影响季度的 facts/covers 状态，在具备 live 授权后重跑原区间。此前已完整的季度按原有范围跳过规则处理。
- 若站点显示 `recovery pending`，关闭占用输出文件的程序，再运行 `bgmb build --all`。待恢复清单位于 `workspace/build-staging/recovery-*`，事实写集位于数据库旁的 `*.undo-*`。保留这两类目录、原库与现有站点。旧版未带清单的残余备份需人工比对。预览按请求读取磁盘文件，在构建中途可见不同代际。正式候选须通过完整校验。
- 遇到 `recovery conflict`，先另存用户修改与整个受影响写集。对照清单内的路径、原始证据和目标摘要，由维护者确定该文件应保留的版本。恢复到记录能识别的字节后重跑命令，再通过正常裁决命令重放另存的决定。不要通过删除证据或强制发布来处理冲突。

## 离线协议 v2 升级

1. 从 0.10.0 开始，CSS、应用脚本和 PWA 脚本的实际路径带有内容摘要。先保留同一代的 `dist/site` 与 `workspace/build-state.json` 备份。数据库、封面、人工配置与发布分支继续按原边界保护。
2. 用完整的本机资料运行 `bgmb build --all`，再用 `bgmb doctor --local` 检查。有已记录的受阻季度且只剩旧协议或损坏文件时，构建会指出季度和出错资源。可恢复经过验证的 v2 站点与对应 build state，或等本机事实完成后再构建。保留故障现场及备份。
3. 准备正式候选时重新运行 `bgmb release prepare`，为新源码和站点建立绑定。回退到旧源码时使用同一代的旧站点与状态副本。生产发布仍按独立授权。
4. 访问新版 Settings 时保持联网，确认应用刷新，然后重新下载需要的季度。旧 `bsb-*-v1` 缓存由用户决定是否清理。v2 的中断续传继续复用当前代已经验证过的字节。

若完整检查发现同长度损坏而增量构建仍写入 0 项，优先还原经过验证的同代站点和 build state。只有全部本机事实与封面准备妥当、写锁空闲、且没有待恢复写集时，才可把 `dist/site` 与 `workspace/build-state.json` 成对移到备份位置，再离线构建并运行 `bgmb doctor --local`。重建失败时可成对还原，保留原诊断证据。

## 清理临时文件

- 测试在 `workspace/tmp/` 下选新的独立目录。pytest 会清空已有的 `--basetemp`，每次都用未占用的新路径。报告放 `workspace/reports/`，记录输入版本、命令、浏览器、观察结果和重试条件。
- 确认进程结束、日志完整、路径和来源明确，才直接清除无用的可重建副本。先检查忽略规则、仓库边界、链接和占用。清理后核对保留项。已确认废弃又无法安全清除的材料移入 `docs/delete/`，保留原目录结构供辨认。
- 保留原件、未知文件、有效环境、基线、复现依赖、备份和恢复写集。不要按时间或文件大小批量清空目录。测试副本里的锁文件与本机实际持锁路径分开核对。

## 资料写回

| 发生变化的内容 | 维护位置 |
| --- | --- |
| 当前可用版本、数据观察、仍待处理的风险 | [当前状态](CURRENT_STATE.md)用新观察替换旧观察。说明时点和环境，链接具体回执。 |
| 本次目标、验收修订、失败细节、最终 SHA 与 CI | 原 GitHub Issue。跨阶段保留的结论、历史定位和可重用证据见[历史摘要](../archive/README.md)。 |
| 产品范围、用户长期决定或可复用的方法 | [项目说明](PROJECT_BRIEF.md)、[长期决定](DECISIONS.md)、本手册或下方专项文档。方向与比较方法见[体验升级路线](体验升级路线.md)。 |
| 用户可见变化 | [用户指南](../USER_GUIDE.md)、[更新日志](../../CHANGELOG.md)和[版本源](../../src/bgm_side_b/_version.py)。更新日志会进入设置页。纯内部重构和资料整理通常保留应用版本。 |

交付前核对本次改动清单、保护对象和推送副作用。按 [AGENTS.md](../../AGENTS.md) 普通推送后检查实际远端和 CI。在原 Issue 写回结果并读回核实。如没有跟踪变更，记录核验结果即可。

## 专项文档与代码入口

- 领域证据与裁决由 [日本范围规则](../country-filter.md)、[API 字段记录](../api-field-notes.md) 及 `discovery.py`、`admission.py`、`sync_candidate.py`、`rules.py`、`sync.py`、`adjudication.py` 维护。
- 数据读写在 `database.py`、`repository.py`、`media.py`。生成链路见 [静态构建](../static-build.md) 与 `src/bgm_side_b/build/`。
- [视觉系统](../visual-system.md) 对应 `static/css/site.css` 和 `static/js/app.js`。[PWA 合同](../pwa.md) 对应 `static/js/pwa.js` 和 `static/pwa/sw.js`。发布编排和候选校验在 `src/bgm_side_b/release/`。
