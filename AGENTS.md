# Bangumi Side B

`MyKr-YSteinsK/bangumi-side-b` 是本地优先的日本动画季度档案。命令行入口为 `bgmb`。日常体验以最新 iOS 上的 iPhone 14 Pro 为先。

## 从仓库续做

1. 在仓库根核对分支、工作树、上游、实际远端和已有改动。先读[项目说明](docs/项目源文件/PROJECT_BRIEF.md)和[当前状态](docs/项目源文件/CURRENT_STATE.md)。按需查[长期决定](docs/项目源文件/DECISIONS.md)与[运行手册](docs/项目源文件/RUNBOOK.md)。
2. 依 D-027 在 Codex 内顺序推进。先找未完成的任务和最后一次验证。小修直接处理。较大任务按[模板](docs/项目源文件/PROJECT_INSTRUCTIONS.md#issue-模板)查重、续号，先发布 GitHub Issue，回读核实完整正文和实际链接后实施。原 Issue 是唯一正式 Plan。发布或读取受阻时保留现场，暂停依赖该正文的实施。自拟 Plan 不扩大用户授权。
3. 方向依[体验升级路线](docs/项目源文件/体验升级路线.md)。验收以自动化为准，取消人工测试阶段，保留事实人工裁决。界面变更在隔离站点用 Chromium 和 WebKit 验证，写清模拟条件和未测项。常用检查、[中断接续](docs/项目源文件/RUNBOOK.md#任务恢复与交接)和[历史证据](docs/archive/README.md)按任务取用。
4. 写回发生变化的资料。交付后在原 Issue 记录结果、证据和缺口，再制定下一轮。

## 数据和本机文件

- 收录日本 Anime（`type == 2`）的 TV 与剧场版。TV 分首播与续播，剧场版只有首播。作品详情、确定性规则和用户显式裁决共同决定归属、媒体、来源、标签及排除状态。公开作品图片限已校验封面。
- 真实 Bangumi 访问须有用户本次明确授权，包括 `bgmb sync`、导入未知作品的 `bgmb assign` 和间接访问。Issue 的 `Live Bangumi sync: AUTHORIZED` 只能转述这项授权。
- SQLite 只接受 `bangumi-side-b-archive` schema 2。未知或更高版本立即停止并保留原库。离线 build 只使用本机事实、封面、受控配置和静态源资源生成正式 `dist/site`。serve 仅读这棵树。sync 成功提交事实与封面后可增量构建。失败或中断必须保住上一个可用站点。
- 保护数据库、封面、人工决定、备份、恢复材料、正式站点、prepared state 和本机 `gh-pages`。原始数据、媒体、报告、缓存、生成站点、凭据及私有路径留在 Git 之外。临时输出隔离，按[清理规则](docs/项目源文件/RUNBOOK.md#清理临时文件)处理。`docs/delete/` 仅存放已确定废弃而无法直接清除的本机材料。

## 源码和发布

- 源码沿当前分支交付。授权范围内有 tracked 变更时，先完成获准的 live 验证、review、audit 与必要回归，再提交本轮改动，普通推送一次到配置的上游，核对实际远端 HEAD。推送失败时保留本地提交并报告。无 tracked 改动无需提交或推送。
- 本地与远端须一致，同一 SHA 的 Linux、Windows、Chromium CI 全绿才算交付。失败先定位、修复并复验，未通过不结案。禁止强推、改写历史、擅改远端或重置本机发布分支。
- Pages 独立授权。先检查源码推送的部署副作用。`release prepare` 可只读访问 Git 远端、离线构建和校验候选。`release publish` 只向官方 origin 的 `gh-pages` 普通推送绑定该候选的 release commit，期间禁止 sync 或 build。见[发布说明](docs/publish.md)。
