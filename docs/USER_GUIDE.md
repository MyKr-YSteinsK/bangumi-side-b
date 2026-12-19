# Bangumi Side B 用户指南

本指南面向项目所有者和日常使用者。所有命令均在仓库根目录运行。

## 安装与环境

Bangumi Side B 需要 Python 3.11 或更高版本。安装当前源码并确认 CLI：

```powershell
python -m pip install -e .
bgmb --version
bgmb --help
```

日常使用也可以用 pipx editable 安装：`pipx install --editable .`。这样直接使用 `bgmb`，
无需手动激活 `.venv`；项目命令仍应在项目根目录或其子目录执行。

本地事实、封面、报告和临时状态位于 `workspace/`，不会提交到 Git。唯一生成站点是
`dist/site/`。

## 日常数据同步

同步单个季度：

```powershell
bgmb sync 2026 7
```

同步一段季度范围，或显式刷新范围内已完成的季度：

```powershell
bgmb sync --from 2026 4 --to 2026 7
bgmb sync --from 2026 4 --to 2026 7 --refresh-existing
```

`sync` 会联网访问 Bangumi，获取可验证的事实和封面。事实成功提交后，它会自动触发受影响
范围的增量 build。局部失败或中断不会把未验证资料标记为完整。

### 准入决定与实际写入

下面按同步时遇到问题的顺序对照。回放用判断日 2026-07-20，先管理七月，再同步四月，因此可以同时观察四月首播与七月续播。表中的 ID 和日期来自合成案例。国家字段、评分阈值和边界证据的定义见[日本范围规则](country-filter.md)与 [API 字段记录](api-field-notes.md)。

| 输入和先后条件 | 决定与原因 | SQLite、配置、封面和报告的结果 |
| --- | --- | --- |
| 区间内季度已有完整 facts 和 covers | 默认跳过该季度自身刷新。单季度同步或区间显式 `--refresh-existing` 才重新处理已完整季度 | 两季都跳过的回放中，detail、下载和站点写入均为 0。较早季度重新同步时，仍可能回填相邻的已管理季度。 |
| 候选出现在人工 `excluded_subject_ids` | 在请求 canonical detail 前计为人工命中。已有自动项只有在实际刷新中重新发现才获取新证据 | 同步开始时清理排除项已有事实和对应封面。人工项 110 没有 detail 请求，自动项 103、104 各请求一次。人工和自动列表分别计数。 |
| Browse 与 Search 发现同一 ID，或只有 Search 找到 | 合并来源后读 canonical detail。Browse 失败使季度未完成。Search 失败记录警告，可靠的 Browse 结果仍可提交 | Search-only 且媒体无法确定的 `SEARCH_ONLY_MEDIA_UNRESOLVED` 命中信息不足规则，按请求季度记录自动排除。其他无法形成 subject 快照的 finding 进入报告的 `external_reviews`。 |
| 类型不符、明确 WEB/OVA/OAD，或剧场版有精确特殊场所证据 | 优先得到 `not_anime`、`unsupported_media` 或 `non_theatrical_special_venue`。特殊场所门检查精确 Infobox 值 `其他=游乐设施电影` 或 `其他=プラネタリウム上映作品` | 本次不创建首播、REVIEW 或下载。候选的 Browse 分类和作品标题均不能覆盖这些门。旧自动项得到新的硬拒时，在季度事实提交时清理配置。 |
| 可靠日期、无季度覆盖且落在目标范围外，或发现日期与正典冲突 | 范围外的 `out_of_scope_quarter` 在判断日本性前返回。日期冲突进入 REVIEW。TV 若在开季前 1–7 天首播，已确认的 1–2 集短篇归自然季，明确目标季度标签与连续多周正片同时成立才移至目标季 | 旧自然季 premiere 保留。边界证据不足时，`TV_QUARTER_BOUNDARY` 归目标季 REVIEW，不能仅据边界不明自动排除。准备快照时复用边界判断已经取得的计划集数。 |
| 精确地区含日本、全为非日本、缺少证据，或两个独立来源相冲突 | 同一来源的日本合拍可通过。非日本硬拒为 `non_japanese`。缺失或冲突且仍影响结果时，保留对应 `JAPANESE_*` finding。显式日本性裁决参与此门，通过媒体与日本性门后才处理人工季度归属 | 日本性 REVIEW 可持久化为无季度记录。案例 106 在全局 REVIEW 可见，季度队列计数为 0，证据补齐后清除。非日本硬拒可清理旧日本性 REVIEW。两类人工裁决保存在各自 TOML。 |
| 日本 TV/剧场版、无阻断冲突，且首播至判断日超过 7 天、评分人数少于 30，或日本性仍未决但已满足低评分条件 | 前者为 `low_rating_count`，后者为 `outcome_dominated_low_rating`。后者报告原始日本性、issue、日期和评分。仅[已确认的 ID](项目源文件/DECISIONS.md)豁免这两个评分人数分支 | 命中自动排除时事务性清理作品事实、REVIEW、关联封面并更新自动列表。案例 105 保留未决证据，501729 凭其余事实正常收录。对豁免项仍检查人工排除、季度、媒体、日本性和信息不足规则。 |
| 信息不足型 finding，或已有自动项被重新发现 | 仅 `TV_QUARTER_DATE_UNRESOLVED`、`MOVIE_DATE_UNRESOLVED`、`SEARCH_ONLY_MEDIA_UNRESOLVED` 命中即时清理。原原因仍成立则保留自动项。可收录或需有效 REVIEW 则恢复。硬拒则清理旧自动状态 | 107 的信息不足排除无需等待评分或季度成熟。103 从自动列表恢复后写回事实，104 因法国证据仅计为 `auto_reconciled`。新增事件以独立事务成功为准。配置写入失败保留旧配置、事实和封面，报告 `auto_blacklist_persist`。 |
| 已有 premiere 的 TV 在后季再被发现，或新同步较早季度而后季已受管理 | 同一 ID 的自然首播受保护。续播使用结束日期或目标季度正片日期，证据冲突保留 REVIEW。剧场版仅有首播 | 101 保有四月 premiere，并为七月添加 `main_episode_airdate` continuing。续播增加 appearance，复用原 subject。回填失败会更新受影响季度的状态。 |
| canonical 超时、ID 不匹配、封面缺失或处理中断 | detail 或规范化错误阻止提交整季新事实，独立提交的自动排除仍有效。事实提交时先标记 covers 未完成，封面成功后再更新状态 | 回放的 `timeout` 和 `normalization` 都保留上次站点。封面失败保留已提交事实。取消时等待已启动任务退出。区间重试会处理未完整季度。 |

要触发一次自动项重评，刷新包含该作品的目标季度即可。自动项保存在 `config/bangumi.toml` 的 `auto_excluded_subject_ids` 中，写入时保留标题注释。报告的 `new_auto_by_reason` 按原因统计新增，`auto_restored` 列出恢复项，`auto_reconciled` 单列被硬拒取代的旧自动项。

- 逐条准入与优先级见[准入用例](../tests/test_admission.py)和[领域对照样本](../tests/fixtures/plan47_admission_controls.json)。[生命周期样本](../tests/fixtures/auto_exclusion_lifecycle.json)在[同步测试](../tests/test_archive_sync.py)中核对配置、事实、旧 REVIEW 和封面。
- [CLI 回放](../tests/test_sync_replay.py)串起上述作品和两个季度，检查请求、报告和构建。[写入中断测试](../tests/test_write_recovery.py)在自动排除 TOML 已替换、SQLite 尚未提交时终止写进程，检查下一写者恢复原始 TOML、事实和封面。

Browse/Search 只发现候选，正式 subject facts 会再通过 canonical detail 验证。`episode_count`
只表示作品计划正片总话数，优先使用 canonical detail 的 `eps`；Bangumi 的 `total_episodes`
只是当前数据库 episode row 数量，不等同于计划总话数。`0`、缺失、负数和无效文本都显示为未知，
只有精确 Infobox `话数` 的纯数字值或完整连续主线 registry 可以作为严格 fallback，不会从简介、
季度长度或已播章节估算。

同步报告中的来源和集数是 bounded aggregate。`source_counts` 统计已持久化季度事实，
`episode_count` 区分 known、unknown 与 legacy zero，`canonical_detail_requests` 记录本次正式
detail 请求数；不会把原始 API 响应写入报告。来源顺序是精确 Infobox、已验证 exact source tag，
再到能够明确区分类型的结构化 relation；当前 relations 不能区分小说与轻小说，因此保持来源未知。

同步报告另有顶层 `timing` 诊断对象，使用 monotonic 时钟记录毫秒数（四舍五入到整数毫秒，半入）。
`timing.scope.elapsed_ms` 从同步器开始处理起计到开始写报告之前，包含同步准备和季度处理；
`unattributed_elapsed_ms` 表示没有归入阶段的处理时间。每个 `timing.quarters[]` 有自己的季度
总耗时、最终已知事实/封面状态和分阶段结果。既有 `quarters[]` 仍表示各季度自身刷新结果；计时对象
还反映之后对目标季度产生影响的续播回填。季度总耗时包含该季度的状态检查；已完成季度还包含紧随其后的
续播回填。明确跳过的季度仍有自己的检查耗时，阶段状态为 `skipped`，未执行阶段的耗时为 `null`。
`scope.status` 可为 `completed`、`completed_with_skips`、`partial` 或 `interrupted`；季度及阶段状态
中，`quarters[].status` 可为 `completed`、`partial`、`skipped`、`interrupted` 或 `not_started`，
`stages.<name>.status` 可为 `completed`、`failed`、`interrupted`、`skipped` 或 `not_started`。
`main_sync_status` 保留该季度自身刷新是否被跳过；相邻季度回填失败或中断时，`status` 与事实/封面
状态反映回填后的已知结果，`backfill_status` 记录对该目标季度的影响。也就是说，跳过的是该季度
自身刷新，它仍可能被前一季度的续播回填处理。
中断或提前失败的报告只列出已取得的时间，不能把尚未运行的阶段当作 0 毫秒或完成。

阶段按现有流程边界定义：`discovery` 是 Browse/Search 候选发现与合并；`candidate_preparation`
是本地既有事实和 REVIEW 检查、既有 REVIEW 退役及对应的自动排除记录；`canonical_evaluation`
包含 canonical detail 请求、确定性裁决及候选整理；`continuing_reconciliation` 是当前目标季度的续播核对；
`fact_persistence` 是季度事实、
REVIEW、续播记录及受控自动排除配置的事务提交；`cover_processing` 包括旧封面清理和封面处理，
其耗时是并发任务的墙钟时间，不累加各线程用时；`result_finalization` 写入最终封面状态并读取
结果聚合；`continuing_backfill` 是对下一季度的既有回填，计在触发回填的较早季度下；
`incomplete_persistence` 记录失败或中断时将季度标为未完成的持久化操作。`completed` 仅用于
相应阶段确已运行并返回；季度若有未完成事实/封面、错误、警告或 REVIEW，会标为 `partial`。
续播回填若需要将目标季度标为未完成，其持久化时间包含在触发回填的 `continuing_backfill` 阶段内。

`timing.scope` 明确排除同步报告自身的序列化与后续 CLI 自动增量 build。控制台分别显示报告序列化
耗时和自动 build 调用区间耗时；后者从创建 build 进度 reporter 前开始，到 build 返回且 reporter
退出后结束，不含此前的配置/标签加载。自动 build 失败时仍保留“事实已提交、自动 build 失败”的独立结果。
报告不计算事实新增、移除或变化的精确差异，`timing.fact_delta.status` 固定为
`not_computed`。既有 `discovered` 是候选数，`accepted_tv` / `accepted_movie` 是本季度接受数，
`canonical_detail_requests` 是请求数；它们都不能单独解释为本次新增的唯一作品。范围摘要的计数
按季度累加，同一作品可能在不同季度重复出现。

## REVIEW 与人工裁决

查看全部或某季度尚未解决的 REVIEW：

```powershell
bgmb review
bgmb review 2026 4
```

REVIEW 表示确定性规则无法确认季度归属或日本范围等事实，不会由 AI 自动判断。由使用者查证后作出明确
决定：

```powershell
bgmb assign BGM_ID 2026 4
bgmb assign BGM_ID --unassigned
bgmb assign BGM_ID --clear

# 日本范围裁决
bgmb classify BGM_ID --japanese
bgmb classify BGM_ID --non-japanese
bgmb classify BGM_ID --clear
```

`YEAR MONTH` 明确指定首播季度；`--unassigned` 明确保持未分配；`--clear` 移除已有人工决定并
恢复自动规则处理。日本范围决定写入独立的 `config/japanese-overrides.toml`，不会覆盖季度、
媒体或继续播出事实；清除后若非日本裁决曾移除本地事实，需要再次 sync。对尚未在 SQLite 中
的 BGM ID 执行 assign 可能联网导入该作品，classify 则要求作品已经存在本地 SQLite。

处理 REVIEW 时保留人工裁决。

1. 用 `bgmb review` 读取现有待裁决项。需要重新同步时先取得真实 Bangumi 访问授权。
2. 可由 Codex 在本地梳理证据与冲突，操作者核实日本性、季度和范围事实。
3. 只按用户明确决定执行 `bgmb classify ...`、`bgmb assign ...` 或人工排除操作。导入未知作品仍须取得联网授权。
4. 重新运行 `bgmb review` 和 `bgmb audit`，并在提交前检查配置 diff。

Codex 的建议仅供参考，无法替代正式事实证据。开发流程取消人工测试后，REVIEW 的决定权仍归用户。

同步输出中的 `persisted REVIEW` 只指已经写入 SQLite 且带当前季度作用域的 REVIEW 行，
因此它与 `bgmb review YEAR QUARTER_MONTH` 和 `bgmb audit` 的待裁决季度保持一致。无季度作用域的
证据问题和 Search-only finding 会以独立的当前运行统计显示，不会伪装成季度队列。

## 离线 build

构建一个季度或全部受管季度：

```powershell
bgmb build 2026 7
bgmb build --all
```

`build` 完全离线，只读取 SQLite、已验证封面、配置和静态源文件，唯一输出为 `dist/site/`。
缺少事实、存在相关 REVIEW 或季度状态不完整时，该季度可能保留自己的 last-known-good 输出，
或在没有可用旧输出时被省略并报告 warning；系统不会补造资料。

## 本地浏览

```powershell
bgmb serve
bgmb serve --port 8000
bgmb serve --open
```

默认端口是 8000。服务地址为
`http://127.0.0.1:8000/bangumi-side-b/`，使用与 GitHub Pages 相同的项目子路径。
`serve` 成功绑定后会打印完整 URL 和 `Press Ctrl+C to stop.`，默认不会自动打开浏览器；只有
明确使用 `--open` 时才会调用系统默认浏览器。浏览器启动失败只显示 warning，服务仍继续。
`serve` 只提供已有 `dist/site`，不读 SQLite、不 build、不同步也不发布。

更新日志和当前程序版本直接写入 `settings/index.html`，离线也能查看。最新里程碑之后的补丁版本直接列出。已完成的 `major.minor.0` 版本按里程碑分组，默认收起，展开后列出该阶段的各次更新。新版本条目需要明确的 `YYYY-MM-DD` 日期。

打开“设置”，在外观下方就能看到“下载任务”。当前进度和未完成的季度分开显示。比如四月暂停在 80%，七月先前保存了 20%，两处会分别标出对应季度。无法确认已保存比例时只提示未完成。展开“查看错误详情”可核对出错的季度和原因。

“离线季度”默认展示最近五季，并保留较早的已保存或未完成季度。点列表开头的展开按钮可查看全部，按钮上会显示还能展开多少个季度。已保存的季度可以从“…”菜单打开，按 Esc 收起菜单。在线目录暂时不可用时点“重新加载”。断网后重新联网会自动刷新，等待网络的任务可以先恢复。

“批量下载”按当前目录提供季度。只保存在本机、已经移出目录的季度仍可管理，不会自动加入批量下载。下载进度变化时，已经打开的范围选择器和其他季度的菜单会留在原处。若本机资料暂时读不到，点对应区域的“重新读取”。浏览器估算存储空间失败时，可在“存储与应用”中点“重新估算”。

## 网站浏览

打开“设置”，手机上从菜单进入“离线与设置”。在顶部“外观”可选择**跟随系统、浅色或深色**。默认跟随系统。手动选择会立即生效，在同一浏览器允许存储时，刷新、跨页和重新打开已下载的新版季度也会保留。浏览器禁止存储时，仅在当前页面生效。已下载的旧版页面需更新相应季度才能使用新外观。

首页读取最新季度时，可以直接去“播出档案”或“离线与设置”。如果暂时无法读取索引，点击“重新加载”。遇到空档案时，首页会说明尚无可浏览的季度。

手机上点“2026 夏季”这样的季节标题，可以直接选季度。标题右侧的箭头切到上一季或下一季，灰色表示该方向没有其他公开季度。点左上角的 B 回到首页。屏幕较窄或字体较大时，站名会收成这个标志，给更新提示留出空间。

在“播出档案”选“年度”，点年份可切换。空间足够时，TV 和剧场版在搜索框旁边。跨年时，工具栏仍显示已生效的年份范围，便于和正在编辑的年份对照。

年度或跨年档案无法读取时，在范围栏下方点“重新加载”。从分享链接进入时，重试会保留原范围、搜索条件和播出记录。也可以直接切到“仅本机”查看已校验的季度。换了范围后，原来的响应不会覆盖新选择。

放大文字后，如果工具栏放不下，视图切换等按钮会移到下一行。屏幕很窄时，网格每行显示一部作品，列表把评分放在片名和资料下方。排序菜单会向空间充足的一侧展开，选项较多时可以在菜单内滚动。用键盘时，按 Enter 打开排序，方向键移动，Enter 选定，Esc 取消并回到排序按钮。

在播出档案的范围栏，用左右方向键移动焦点，Home 和 End 跳到两端。按 Enter 或空格确认切换。手机上打开筛选后，滑动中间区域查看选项。“显示 N 部”会预告应用后的结果数。竖屏时它在底部，较宽的手机横屏时在右上方。旋转手机会保留草稿。点它确认修改，点“取消”或返回则保留原条件。“清空”会同时移除搜索词和所有已选条件，在手机上也要确认才生效。

- 首页进入最新已构建季度。
- 季度页默认显示 TV；首播与续播共用一条连续列表，续播只显示“续播”标识，Movie 仍单独浏览。
- 搜索匹配标题、原名、结构化别名和 Bangumi Subject ID；支持来源与社区标签筛选。
- “搜索选项名称”只查找筛选项，不改变作品数量。没有找到时仍显示已勾选的项目。每个选项旁边的数字会随片名搜索和其他类别的条件更新。已选项带勾，可以再次点按取消。桌面右侧栏的修改即时生效。
- 排序提供评分和评分人数的升降序，结果可分页浏览；排序菜单是锚定触发按钮的独立浮层，不会把结果列表向下推。
- Quarter 与 Archive 的结果工具栏提供 Grid / List 视图切换。Grid 适合扫封面，List 保留小封面并以更高密度展示标题、原名、日期、来源和评分；选择会写入浏览器 localStorage，在刷新、切换季度和进入 Archive 后保持。
- 保存的 Grid / List 偏好会在页面首次绘制前恢复，因此切换季度时不会先闪现另一种布局。排序、筛选、媒体和视图切换只对当前可见作品结果使用有上限的局部位置连续动效；页面背景、header 和跨页面导航不参与截图式过渡，因此不会出现整屏黑闪。季度页的海报在首屏轻微移动一次，等资料返回时保持可见。档案在首次获取结果时逐张淡入，两者各自最多对 10 张卡片播放入场效果。启用系统的减弱动态效果后直接展示。
- 手机 Grid 的季度日期使用 `MM-DD`、Archive 日期使用 `YY-MM-DD`，元信息保持单行；List 和桌面视图继续显示完整日期。
- Archive 可按季度、年份或年份范围查看已生成资料。
- Archive 还提供“仅本机”范围，可跨季度搜索此设备中已下载并通过完整性校验的资料；入口显示覆盖季度、播出记录数与去重作品数。“更新可用”或“更新未完成”时继续使用通过校验的旧 active 版本，缺失、损坏、仅有未完成下载或只有运行时缓存的季度不会纳入结果。进入此范围不请求年度目录或网络详情，作品详情沿用本机已验证的季度快照；没有可用季度或浏览器不支持时会显示说明及 Settings 入口。`?local=1` 可打开此范围，但只标记范围，不会把本机离线资料分享给其他设备。
- Archive URL 可恢复已应用的查询条件。范围继续使用 `year=YYYY`、`from=YYYY&to=YYYY` 或 `local=1`；`q` 表示搜索词，`media=movie` 表示 Movie（默认 TV 省略），`sort` 可为 `score-asc`、`rating-count-desc` 或 `rating-count-asc`（默认评分从高到低省略），重复的 `source`、`tag` 和 `section` 分别表示来源、标签和 TV 首播/续播筛选。`page` 表示页码，`size` 可为 `10`、`20` 或 `50`；省略时采用本机页容量偏好（新设备默认为 `20`），显式选择的容量会保留在链接中。Grid / List 偏好仍保存在本机，不进入链接；目标范围或媒体中不存在的筛选值会被忽略。
- 搜索输入会更新当前历史项；已应用的筛选、范围、媒体、排序、翻页和每页数量变化可用浏览器前进/后退。手机筛选草稿在点击应用前不会进入 URL，Back 或关闭会取消草稿。新详情链接用 `occ=2026-07.premiere` 或 `occ=2026-07.continuing` 与 `#bgm-ID` 指向具体播出记录；旧 `#bgm-ID` 链接仍可打开当前范围内的兼容结果。刷新或在新浏览器上下文打开链接会恢复 URL 中的查询意图。
- URL 中的搜索词会出现在浏览器历史和复制/分享的链接里；分享前请确认愿意公开该文字。链接只携带查询意图，不保存个人查询，也不传输 LOCAL 离线包。
- 桌面端在列表右侧打开 detail / filter workspace；手机端选择作品或筛选时切换到不保留 context rail 的全宽单栏工作区，详情顶部使用紧凑返回箭头回到列表。
- URL 中的 `#bgm-ID` 可直达当前浏览范围内的作品详情，并支持浏览器前进/后退。

手机季度浏览以作品为首要内容：季度快速切换位于页面顶部，作品使用两列 2:3 封面卡片；季度页在手机上连续展示当前季度匹配结果，不显示桌面分页控件。主菜单使用 top-layer popover（旧浏览器 fallback 为 fixed 浮层），背景不透明、不会被搜索框或作品覆盖，点击外部区域或 Escape 关闭，并与排序、季度和筛选浮层互斥。筛选按钮打开底部 sheet，勾选只修改草稿，点击“显示 N 部”一次性应用，关闭或系统返回会取消草稿；排序菜单仍是一次点击立即生效。站点页脚统一显示 `Bangumi Side B · MyKr`，海报预览没有可见关闭按钮，点击遮罩或按 Escape 退出，点击海报本身不会关闭。

季度页显示“正在读取详情”时，已经可以用片名、别名或编号搜索，切换网格与列表，也可以先点开感兴趣的作品。读取失败时，在列表或详情点“重新加载”。等候期间返回列表，稍后不会再弹出刚才的作品。看得到卡片不代表该季度已下载，离线状态请在设置中查看。

没有找到作品时，点“修改搜索”会选中搜索框里的文字，保留已选的其他条件。点搜索框下方的某个条件可单独移除它。关键词过长时只在条件按钮中省略末尾放不下的文字，搜索框仍可编辑完整查询。需要从头查找时，点“清除全部”，保留范围、作品类型和排序。键盘清除全部后可以直接输入新关键词。

翻页时，实底页码标出当前位置。窄屏用左右箭头表示上、下一页，长列表可直接跳到首尾。用键盘在页码或箭头上按回车切页后，焦点落在新页的第一部作品，再按回车可打开详情。手机季度页仍可连续向下浏览。

档案卡片中的日期是首播日，旁边的“2026 夏季”等字样是这条播出记录所属的季度。同一部作品续播时，首播日可能在上一季或上一年。列表和网格里的主标题最多显示两行，点开作品可读完整片名。

从详情返回时，原卡片左侧会短暂亮起，帮你接着往下看。点开别的作品或更改搜索时，提示就会收起。键盘返回保留焦点框。开启系统的减少动态效果后，边线静止显示，约一秒后消失。

打开作品后，先看海报、片名、评分和播出资料，简介排在标签与别名前。滚动时只有小型返回栏留在顶部。续播作品可同时看到当前季度和首播季度。

从档案打开详情时，如果网络或季度资料暂时不可用，可以点击“重新加载”，也可以直接返回列表。重试只读取当前作品所属季度，不会多加一条历史记录。“仅本机”仍只读取本机已验证的资料，找不到同一条播出记录时会显示说明。

在手机上用键盘打开详情或筛选时，焦点会移到返回或取消按钮。用 Tab 和 Shift+Tab 可在当前面板内移动，按 Esc 返回。放大海报后首次按 Esc 只关闭预览。在宽窗口中，列表和右侧面板可以并行操作。

列表里能看到缩略图时，详情里的原图仍可能暂时打不开。等待时可以继续读简介。出现“封面未加载”时，点海报区域的“重新加载”可重试一次。显示“暂无封面”的作品没有可用的原图。成功后点海报放大，再次查看大图沿用已加载的图片。

手机详情是覆盖当前视口的全屏层，打开时会冻结背景文档和作品列表，短详情不会产生无效滚动，长详情只滚动自身。顶部返回、浏览器 history back 和主屏幕 PWA 的左缘右滑都关闭同一详情入口，并恢复列表原来的筛选、排序和滚动位置；standalone PWA 的应用手势依次经过 possible-drag、dragging、cancel 或 commit 状态，起始小距离、取消和提交都只移动完整的前景详情层，不重复触发 history。普通 Safari 优先使用浏览器原生 history 手势，standalone PWA 才启用应用内回弹手势。详情内的海报预览使用页面级半透明遮罩，点击遮罩或按 Escape 关闭，点击海报本身不会关闭，也不会请求额外远程资源。

页面不提供章节、角色、声优、收藏、账户或网页编辑功能。

## PWA 与手机离线

网站在线时可直接使用。支持安装的浏览器可通过设置页或浏览器菜单添加到主屏幕。应用默认只缓存必要的页面和访问过的资源。想完整离线浏览某一季，先下载对应季度。

- 可以下载单个季度，也可以按当前季度、指定年份、年份范围或全部季度批量下载。
- 任务支持暂停、继续和取消。取消后已保存的资料仍在。
- 首次下载中断时显示“下载未完成”，可稍后继续。若已有可用版本，发现新版时显示“有更新”，更新中断时显示“更新未完成”，旧版仍保留。
- 在“离线季度”中可以删除资料。移除前请核对确认提示，特别是同时有旧版和未完成更新的季度。
- “存储与应用”展示浏览器估算的空间用量和配额，支持时可申请持久存储。
- 出现更新时，点页头的“应用更新”“季度更新”或“2 项更新”查看说明。可以点关闭或按 Esc 继续阅读。
- “刷新应用”启用新版界面，保留已下载的季度。
- 已下载并验证的季度优先显示已保存的内容。在线检查确认有新版后，点“查看更新”才切换到在线内容。
  如果切换失败，仍可阅读旧版，可从页头重试。检查没有成功时不会误报有更新。
  要更新离线包，请在离线设置中单独更新该季度。

下载仅保证在页面保持打开时运行；关闭页面或操作系统终止应用后，不承诺后台继续下载。未完成
下载的季度在断网时不保证可用。

下载队列不会阻塞页面的其它操作，进度变化只更新当前任务和必要的季度状态；选择器、菜单和焦点不会因每个资源完成而重建。普通界面使用“未下载、下载中、已暂停、等待网络、下载未完成、已下载、有更新”等状态，暂停、继续、取消、重试和联网恢复均是明确操作；Service Worker 和 `INCOMPLETE` 等技术细节只在高级诊断中显示。

## 状态检查

```powershell
bgmb status
bgmb doctor --local
bgmb doctor
bgmb audit
```

- `status` 快速读取本地 SQLite、站点和 prepared state，不联网。
- `doctor --local` 执行更完整的本地环境与资料检查，不联网。
- `doctor` 会读取 `origin/main` 与远端 `gh-pages` 状态，但不访问 Bangumi API。
- `audit` 只读检查当前 SQLite 是否具备可发布的完整季度以及是否存在 REVIEW 阻塞；输出中的
  `数据库总作品` 是全库 unique subject 数，不是某个季度的条目数。每个可发布季度还会显示
  `TV首播`、`TV续播`、`剧场版` 与 `合计` appearance 组成，同一作品跨季度出现时会分别计入条目。

## 正式发布

```powershell
bgmb release prepare
git push origin main
bgmb release publish
```

`release prepare` 要求 main、干净工作树和当前 SQLite；它会执行资料审计、离线收敛 build、校验
`dist/site` 并将候选复制到临时 staging 做发布 dry-run。构建阶段可能更新正式 `dist/site`、
build state 和构建报告；dry-run report 与 prepared state 也属于本地派生状态，不提交 Git。
prepare 会只读访问 Git 远端，读取 `gh-pages` 身份和提交消息，因此整个命令并非完全离线；
其中的 build 步骤仍完全离线。prepare 不访问 Bangumi、不修改源码分支、不 sync、不 push，
也不发布 Pages。准备结果绑定 source commit、候选文件树和准备时的远端 `gh-pages`；
具体阶段与副作用见[发布说明](publish.md)。

先把同一 source commit 普通 push 到 `origin/main`，再运行 `release publish`。publish 不 build、
不 sync，只接受官方项目 origin；prepared state、HEAD、候选树、`origin/main` 或远端
`gh-pages` 任一变化都会拒绝发布。成功路径只做普通 `gh-pages` push，并精确确认远端 HEAD 是
本次 release commit；不 force、不自动重试。相同文件树不会创建只改变 metadata 的空版本。

## 常见问题

### 为什么某季度没有生成？

该季度可能尚未同步完整、封面或事实状态未完成、没有可发布 appearance，或被相关 REVIEW
阻止。运行 `bgmb audit`、`bgmb review YEAR MONTH` 和 `bgmb status` 查看原因。

### REVIEW 怎么办？

先人工查证，再用 `bgmb assign` 明确季度，或用 `bgmb classify` 明确日本范围。不要用标题、简介
或 AI 猜测。跨季度 Movie 搜索回看属于自动忽略，不应手工 assign。

### 自动排除如何重新评估？

`auto_excluded_subject_ids` 是可重评估的自动缓存，无需先人工删除对应 ID。只有在明确授权的
真实同步中主动刷新相关季度，且该 ID 再次出现在目标季度候选中，系统才会读取新的 canonical
evidence 并按现行确定性准入规则重评估；已完成季度的主动刷新使用 `--refresh-existing`。
候选没有再次出现，或日本性、媒体、季度及 REVIEW 等约束仍不满足时，不保证恢复收录。

人工 `excluded_subject_ids` 是持久的显式排除，不会因同步自动恢复，也不能通过删除自动缓存
绕过。不要把手动清空自动排除列表作为正常重评估步骤。

### 为什么 build 不联网？

这是正式边界：sync 获取并提交事实，build 只把本地已验证事实投影成可重建的静态站点。

### 为什么 PWA 不能保证后台下载？

当前实现不使用 Background Fetch。页面关闭或被系统终止后，浏览器可能停止任务；重新打开后可按
已验证进度继续。

### 为什么离线季度显示“更新未完成”？

新 manifest 的 staging 内容尚未全部下载或验证。旧 active 版本仍保留可用；联网后继续更新即可。

### 为什么 release publish 被拒绝？

常见原因是 prepared state 失效、工作树不干净、main 尚未同步到 origin、候选树变化、远端
`gh-pages` 已推进、origin 不是官方仓库，或候选与远端没有可发布变化。按提示重新检查，必要时
重新运行 `bgmb release prepare`。

### 为什么相同 tree 不能再次发布？

资料版本必须对应真实站点变化。系统不会为了推进 `YYYY.MM.DD.N` 而创建 `--allow-empty` 提交。
