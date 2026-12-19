# 从这里接手 Bangumi Side B

开发、评审和验收都在 Codex 完成。仓库维护现状，GitHub Issue 保存正式任务和交付回执。换对话不需要同步附件，也不依赖之前的聊天记录。

## 先认清手里的版本

在仓库根从 [AGENTS.md](../../AGENTS.md) 开始，具体操作查[运行手册](RUNBOOK.md)。读[项目说明](PROJECT_BRIEF.md)确认产品边界，再对照[当前状态](CURRENT_STATE.md)区分源码、本机生成站点和 Pages。

| 手头环境 | 先做什么 | 能确定什么 |
| --- | --- | --- |
| 只有源码 | 按[开发环境](RUNBOOK.md#源码与开发环境)核对版本、安装依赖，跑隔离样本 | 源码能否工作。没有本机资料时，历史季度数只代表原先的观察。 |
| 已有维护环境 | 保留工作树和本机资料，先用 `bgmb status`，再按需用 `bgmb doctor --local`、`bgmb review` | 实际数据、站点、待裁决和候选状态。预览已有输出用 `bgmb serve`。 |

## 找到接下来要做的事

1. 从[现有 Issue](https://github.com/MyKr-YSteinsK/bangumi-side-b/issues)查完整正文、修订和回执。对照当前提交、上游、同一提交的 CI 以及未提交文件。有未完成任务按[恢复步骤](RUNBOOK.md#任务恢复与交接)继续同一 Plan。
2. 较大任务按[Issue 模板](PROJECT_INSTRUCTIONS.md)先发布并回读。用户已授权的方向看[体验升级路线](体验升级路线.md)，准入、保留行为和已取消方向看[长期决定](DECISIONS.md)。事实裁决、真实 Bangumi 访问与 Pages 发布分别确认权限。
3. 追查旧版本、失败对照或工程取舍时，查[历史摘要](../archive/README.md)和[技术审查](升级路线与技术审查.md)。当时的权限与环境只适用于当时的任务。
