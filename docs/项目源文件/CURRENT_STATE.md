# 现在从哪里继续

2026-12-20 核对。当前以 **iPhone 14 Pro 上快速找片、顺畅阅读和可靠离线** 为目标。较大任务在 [GitHub Issue](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues) 依次推进，先核实未结项。[Plan-110](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/38) 整理维护入口与历史证据，应用版本不变。是否已经交付，按原 Issue 的最终回执、实际远端和同提交 CI 判断。

## 用户看到哪个版本

| 对象 | 本次核对 | 复查方法 |
| --- | --- | --- |
| 应用源码 | **0.12.10**。上次可见变化为 [Plan-109](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/37#issuecomment-7873146043)，手机在长片单回滑和页末可直接回到顶部。 | `bgmb --version`、[更新日志](../../CHANGELOG.md)、[该提交 CI](https://github.com/MyKr-YSteinsK/bangumi-side-b/actions/runs/50528185400) |
| 本机正式站点 | 设置页为 **0.11.15**，上次生成于两季同步后。1,204 个文件，完整校验有效，无 prepared release。运行 `bgmb serve` 会看到这个版本。 | `bgmb status`、`bgmb doctor --local` 及 `dist/site/settings/index.html` |
| 远端发布分支 | [批次 2026.10.16.1](https://github.com/MyKr-YSteinsK/bangumi-side-b/commit/d413753495992b4202290ddddd09a9153dfd209a) 指向 [源码 0.9.0](https://github.com/MyKr-YSteinsK/bangumi-side-b/blob/87c712cfeb91/src/bgm_side_b/_version.py)。[线上入口](https://mykr-ysteinsk.github.io/bangumi-side-b/)和设置页均返回 200，在线目录最新为 2026-07。未测客户端缓存或主屏幕安装。 | `git ls-remote origin refs/heads/gh-pages` 和[发布说明](../publish.md) |

检查新版界面使用隔离样本。源码、已有正式站点和 Pages 各自维护，源码推送不会刷新后两项。遇到不一致先复核[构建和发布边界](RUNBOOK.md#命令与副作用)。

## 最近一次本机数据

[Plan-98 R1](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues/26#issuecomment-7865195356) 在授权内完成 2026 年夏、秋两季复核和重同步。本机现有 591 部作品、582 张封面，2025 年 1 月至 2026 年 10 月连续 8 个季度可用。这里只记录上次核验的环境。仅检出源码不会得到这批数据。

| 季度 | TV 首播 | TV 续播 | 剧场版 | 总条目 | 缺图 / 季度待裁决 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2026-07 | 69 | 16 | 10 | 95 | 0 / 0 |
| 2026-10 | 66 | 12 | 10 | 88 | 0 / 0 |

两季共 183 条播出记录，涉及 171 部作品。上次逐一核对了 376 个离线资源引用。复查排除名单后，自动项 494 个，人工排除 2 个。新增 7 部只豁免评分人数，保留原有 1 部，其余规则照常执行。批准范围见 [D-023](DECISIONS.md)。

- 全局仍有 **`666478`《少女与战车 lovelove大作战！》TV 版** 待裁决。按用户决定保留，暂不判定日本性或季度。
- 七月同步曾因 `616453` 正片接口 404 中断。该次按[跨季补证记录](RUNBOOK.md#复查评分人数与跨季证据)核对官方归档后完成。常规命令没有自动回退，再遇到须重新取证。
- 上次授权已用完。再次访问真实 Bangumi、修改人工裁决、准备正式交付或发布时，按[根约定](../../AGENTS.md)核实本次范围。

## 下一步与风险

按用户要求在 Plan-110 收口。手机搜索为待选方向，未开始改版。18 组触摸模拟中，搜索条件重复占行使结果下移 58px。后续若恢复开发，先读[对照与保留行为](体验升级路线.md#下一项候选)，再按实际任务发布并回读 Issue。

Plan-109 完整本地验收覆盖 478 项非浏览器和 969 项浏览器用例。Windows Chromium、WebKit 的触摸、安全区和字号模拟仍有边界。未测真实 iOS Safari、系统键盘、VoiceOver 和已安装的 PWA。开发验收不等待人工测试。

恢复命令与故障处理查[运行手册](RUNBOOK.md)，历史实验与版本对照查[分阶段索引](../archive/README.md#分阶段回查)。
