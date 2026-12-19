# Bangumi Side B

[打开在线资料库](https://mykr-ysteinsk.github.io/bangumi-side-b/) · [使用指南](docs/USER_GUIDE.md) · [从源码接手](docs/项目源文件/00-START_HERE.md)

Bangumi Side B 是一份本地优先的日本动画季度档案。按季度翻海报，按年份和播出范围找作品，打开详情后还能回到原来的位置。日常浏览以 iPhone 14 Pro 为先，支持跟随系统或固定浅色、深色外观。

本页介绍当前源码。在线站点按独立批次发布，已有部署和本机版本可从[版本对照](docs/项目源文件/CURRENT_STATE.md#用户看到哪个版本)核实。

## 能查到什么

- **季度** 区分 TV 首播、续播和剧场版首映。TV 同一作品可跨季出现。档案支持分页、检索、筛选和分享已应用的条件。WEB、OVA、OAD、人物和声优资料在现行范围外。
- **离线** 可直接在线浏览，runtime cache 保留部分访问过的资源。需要完整离线使用时，在设置中主动下载单个季度或一组季度。断网时会说明哪些属于未下载季度。[离线与更新](docs/pwa.md)
- **数据** 从 Bangumi 的 Browse 与 Search 发现候选，用作品详情和明确规则核验。日本性先看 public `meta_tags` 的精确地区证据，再按规则严格回退到结构化 Infobox。仍影响收录且无法判断的冲突进入 REVIEW。用户确认后用 `bgmb classify` 裁决日本性，用 `bgmb assign` 裁决季度。只展示经过校验的作品封面。[范围与证据规则](docs/country-filter.md)

## 本地使用

需要 Python 3.11 或更高版本。在仓库根安装到所选环境。

```powershell
python -m pip install -e .
bgmb --version
bgmb --help
```

只有源码时，可按[开发环境](docs/项目源文件/RUNBOOK.md#源码与开发环境)安装测试工具，使用隔离样本。真实 SQLite、封面和已生成站点保存在维护者本机。

已有资料库时用 `bgmb audit` 检查事实。要预览现有站点时执行以下命令，打开 [本机预览](http://127.0.0.1:8000/bangumi-side-b/)。

```powershell
bgmb status
bgmb serve --port 8000
```

需要更新本机站点且已核对输入和权限时，用 `bgmb build --all` 离线生成 `dist/site`。[构建与恢复](docs/static-build.md)

`bgmb sync` 会访问真实 Bangumi，须有本次明确授权。提交事实与封面后可触发增量构建。发布使用独立流程，`bgmb release prepare` 准备并验证候选，`bgmb release publish` 另行授权后发布到官方 `gh-pages`。[发布步骤](docs/publish.md)

## 维护

Codex 从根 [AGENTS.md](AGENTS.md) 恢复。先核对[当前状态](docs/项目源文件/CURRENT_STATE.md)，再按[体验升级路线](docs/项目源文件/体验升级路线.md)和实际 Issue 续做。较大任务先发布完整 Plan，验收后在同一 Issue 留下回执。应用变化看[更新日志](CHANGELOG.md)，实验和历史版本查[历史摘要](docs/archive/README.md)。

[MIT 许可证](LICENSE)覆盖本仓库源码。Bangumi 数据、封面等第三方内容遵循各自许可。
