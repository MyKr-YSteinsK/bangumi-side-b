# Bangumi Side B 历史摘要

2026-11-23 接手时，旧的过程记录归并到这里，有效项目资料集中到 [项目源文件](../项目源文件/00-START_HERE.md)。本页记录已发生的工作及其证据边界。应用版本记录见 [CHANGELOG.md](../../CHANGELOG.md)。

## 主要演进

| 阶段 | 保留结论 |
| --- | --- |
| 早期单季度原型 | 从 `2026-04` TV 的同步与审计起步。旧 reset、单季度操作和 split Local/Pages 结构已退役。 |
| 事实、构建与统一发布 | 事实库转为严格可验证的 SQLite schema。作品与季度 appearance 分开。统一生成 `dist/site`，引入校验过的 prepared 发布与季度级 PWA 下载。 |
| Plan-39 与迁移接续 | 用户反馈 iPhone/iPad Safari 与 standalone 检查未发现问题。设备及系统版本未提供，该次验收无合适的应用更新候选。迁移审计起点为 `4c458a7`，接收基线为 `7e7c767`。 |
| Plan-42/44/45/47（2026-08） | 分次完成有界事实验证，涵盖自然季度和 TV 边界、合拍/冲突、日本性人工裁决、可重新评估的自动排除，以及特殊场所剧场版过滤。Plan-45 记录 369 个旧自动排除 ID 的正典审阅和藤本树分篇身份。Plan-47 的 2025-01 刷新将旧自动项收敛为能解释的硬拒绝，事务完成后通过 review、audit 和受控增量 build。 |
| Plan-49–54、56–60、68–69（2026-10） | 局部改进搜索、分页/连续浏览、首屏信息密度、预览封面、菜单开合、移动筛选与 Back/Forward 还原。Plan-68/69 将加载耗时、主线程动效和 reduced-motion 结果分别验证。Plan-58 的整合审查纠正了操作文档，相关修改由 Plan-59 落地。 |
| Plan-55、61–64（2026-10） | 明确应用更新与季度新鲜度信号。局部模拟弱网证实旧网络等待成本。采用 verified active quarter 优先显示的有界行为，保留显式在线切换、per-client pin 与旧完整包。 |
| Plan-65–67（2026-10） | Archive 扩展至只读已验证活动包的本机跨季检索，支持分享已应用查询和 occurrence。同步摘要细化阶段耗时，保留作品与出现条目两种口径。 |
| Plan-70（2026-10） | 保留 Root 网络优先选择。合成弱网中多一次顺序 index 请求，冷/暖中位差约 350–631 ms。历史暖测未证明 HTTP cache 命中。旧 runtime index 与新 shell 可并存，离线仅进入已验证目标或走现有回退。结论 `KEEP_CURRENT`。 |
| Plan-71（2026-10） | 应用版本推进到 `0.9.0`。修订移动浏览历史回归假设，以 URL、`occ`、用户可见恢复结果为准。WebKit Archive 曾在导航/点击阶段超时，历史定向复测有通过记录。当前可核对的 Pages 批次见 [当前状态](../项目源文件/CURRENT_STATE.md)。 |
| Plan-72（2026-10） | 授权的 2026-10 尝试报告为 facts/covers incomplete。后续 Rev2 明确 `501729` 的低评分豁免，已在 `b6c21de` 进入源码。两季重同步的最终结果见下方 Plan-98 R1。 |
| 孵化接入（2026-11） | 保留生产维护阶段和 D-001 至 D-023。随后按 D-025 明确工程范围，按 D-027 在 Codex 内接续。 |

2026-10 的整体 A–F 体验研究涵盖渲染、首屏与图片、状态、本机数据、私人工作区和维护效率。获准落地的是独立、有限的 Plan。工程取舍与取消范围见[技术审查](../项目源文件/升级路线与技术审查.md)。历史性能数字源自指定 fixture 和模拟条件，适用于方案对照。生产网络、真实设备和应用跨版本需要自己的验收。

## 分阶段回查

从 [Plan-110](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/38) 起，当前状态只保留续做需要的事实。下列实验均按当时版本理解。2026-12-20 核对了 Plan-73 至 109，36 项有源码提交的任务均能对应到 main 上最终提交的成功 CI。Plan-81 是范围变化后停止的预检。编号相同的早期尝试可能失败，按最终提交核实。

### 事实、构建和浏览基础

| 任务 | 关键结果 | 实验与 CI |
| --- | --- | --- |
| [Plan-73](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/1) | 进程中断后按提交标记恢复事实，写命令在同一把锁内运行。 | [对照](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md#plan-73-本机恢复) · [4fbda78 的 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45384633459) |
| [Plan-74](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/2) | 把单项判断和写入分开。固定输入回放九步，核对事实、报告与站点。 | [对照](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md#plan-74-同步准入与季度写入) · [50f1db6 的 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45388939308) |
| [Plan-75](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/3) | 验证全量、增量和损坏的离线清单。 | [对照](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md#plan-75-站点产物与校验) · [7fa9183 的 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45425505081) |
| [Plan-76](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/4) | 保留季度引用同代资源，v2 需要按新协议重建并重新下载。 | [对照](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md#plan-76-r1-保留季度与公共资源) · [fda1c14 的 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45461589781) |
| [Plan-77](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/5) | 已应用的查询、URL、历史恢复与请求归属分别验证。 | [对照](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md#plan-77-浏览状态与异步加载) · [5eb8cc1 的 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45532974270) |
| [Plan-78](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/6) | 档案按页创建卡片，按需准备筛选选项。 | [对照](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md#plan-78-浏览性能与界面对照) · [2e3a59f 的 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45551567397) |
| [Plan-79](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/7) | 慢响应和失败时都能回到列表或分享链接中的范围。 | [对照](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md#plan-79-详情等待与失败时返回结果) · [6547256 的 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45574120702) |

### 开发方式与手机体验

| 阶段 | 可以回查的内容 |
| --- | --- |
| [Plan-80](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/8#issuecomment-7873164163) | 当时的双端接手和同版文件清单。[首轮 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45614317002) 失败，修复后的 [37cb01f](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/45624015727) 通过。旧流程已退役。 |
| [Plan-81](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/9#issuecomment-7643182072) 和 [Plan-82](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/10#issuecomment-7643429624) | 旧版与 v2 隔离预检完成。取消人工测试阶段，未完成的真机验收没有记为通过。此后规划、自动验证和交付都在 Codex 内完成。 |
| [Plan-83 至 97](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md?plain=1#L130-L233) | 浅深色、移动面板、首页与季度故障、离线设置、更新提示、分页、返回、筛选与封面预览。[改版前后的观察](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/体验升级路线.md#改版复测) |
| [Plan-98 R1](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/26#issuecomment-7865195356) | [七月与十月的准入复核](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md?plain=1#L105-L129)、低评分人数豁免、跨季补证与短横屏筛选。原始证据留在本机。 |
| [Plan-99 至 103](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md?plain=1#L53-L104) | 竖屏首屏、转向位置、长片名、详情空间与手势取消。[手机基线](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/体验升级路线.md#手机优先的下一阶段) · [手势试验](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/体验升级路线.md#轻点阅读与右划) |
| [Plan-104 至 109](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/CURRENT_STATE.md?plain=1#L3-L52) | 选季、菜单、外观、离线任务、批量范围与[长列表回顶](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件/体验升级路线.md#从长片单回到浏览工具)。最终 [0.12.10 回执](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/37#issuecomment-7873146043)。 |

### 找回完整资料

[阶段快照](https://github.com/MyKr-YSteinsK/bangumi-side-b/tree/be56122550602494c0d85e7336d994062f3b4fd1/docs/项目源文件) 保留整理前的每轮观察、原始测量条件和运行手册。查早期浏览器差异、故障注入或型号限制时，先核对当时的前提。完整 Git 历史也可以在本机直接查。

```powershell
git show be56122:docs/项目源文件/CURRENT_STATE.md
git show be56122:docs/项目源文件/体验升级路线.md
git show be56122:docs/项目源文件/RUNBOOK.md
```

## 查早期正文

下列文件从源码基线 `b6c21de22be97e3c731452fa470668ed4be9c56d` 取回。旧 Plan 正文、私有运行报告和外来上下文导出沿用各自的授权存放位置。

| 旧路径 | 现行承接 |
| --- | --- |
| `docs/project/CURRENT_STATE.md`、`DECISIONS.md`、`PROJECT_BRIEF.md`、`DOC_OWNERSHIP.md` | 本页、当前状态、长期决定、项目说明和运行手册。旧版本保留历史取证细节。 |
| `docs/migration.md`、`docs/development.md`、`docs/使用手册.md` | 运行手册和 [用户指南](../USER_GUIDE.md)，沿用仍适用的恢复与验收方法。 |
| `docs/archive/project-requirements-baseline.md`、`subject-sync.md`、`data-reset.md` | 旧阶段需求与做法。涉及数据操作按根 AGENTS 与现行 CLI 处理。 |
| `docs/repository-metadata.md` | GitHub About 的历史准备文档，仓库设置以实际 GitHub 状态为准。 |

例如从仓库根目录读旧的详细状态：

```powershell
git show b6c21de:docs/project/CURRENT_STATE.md
```

历史备份、原始运行证据和复现依赖按原权限保留。临时副本按[清理规则](../项目源文件/RUNBOOK.md#清理临时文件)处理。
