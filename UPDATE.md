# Alloy 版本升级工具

`update-alloy.py` 用于检查 [grafana/alloy](https://github.com/grafana/alloy) 的最新稳定版本，并自动更新 `Dockerfile`。基于 uv 单文件脚本（PEP 723），纯 Python 标准库，无需安装依赖，Python 版本锁定为 3.13。

## 环境要求

- [uv](https://docs.astral.sh/uv/)
- [gh](https://cli.github.com/)（可选，已认证时优先使用，避免 GitHub API 匿名限流）

## 使用方法

```bash
uv run update-alloy.py                    # 检查并更新 Dockerfile
uv run update-alloy.py --check            # 仅检查是否有新版本
uv run update-alloy.py --dry-run          # 只打印 diff，不修改文件
uv run update-alloy.py --version 1.23.0   # 指定目标版本（默认最新稳定版）
uv run update-alloy.py --agree            # 确认兼容性后更新 b 变更
uv run update-alloy.py --force            # 评估重大变更后强制更新 a 变更
uv run update-alloy.py --commit           # 更新后按仓库惯例创建 commit
uv run update-alloy.py --commit --push    # 提交并推送，触发 CI 自动构建镜像
```

脚本也可直接执行：`./update-alloy.py`（shebang 已内置 `uv run --python 3.13`）。

## 版本变更分级

以版本号 `a.b.c` 为例，按最高变更级别决定是否需要确认参数：

| 级别 | 含义 | 行为 | 所需参数 |
|---|---|---|---|
| `a` 大版本 | 重大/不兼容变更 | 提示风险与 release 链接后报错退出 | `--force` |
| `b` 中版本 | 功能变更 | 提示兼容性检查与 release 链接后报错退出 | `--agree`（`--force` 亦可） |
| `c` 补丁 | 问题修复 | 提示变更前后版本，自动更新 | 无 |

- 拦截时退出码为 `2`，并给出对应版本的 release notes 链接供评估。
- `--dry-run` 与 `--check` 为只读操作，不受分级限制；`--dry-run` 不能与 `--commit` / `--push` 同时使用。
- `--version` 指定低于当前版本时直接报错退出，不支持降级。
- 推荐流程：收到拦截提示 → `--dry-run` 预览 diff、阅读 release notes → 加 `--force` / `--agree` 执行更新。

## 退出码

| 退出码 | 含义 |
|---|---|
| `0` | 已是最新版本，或更新成功 |
| `1` | `--check` 模式下发现新版本；或运行错误 |
| `2` | 版本变更被分级门禁拦截，需 `--force` / `--agree` |

## 更新内容

工具只修改 `Dockerfile`，与仓库历史升级惯例一致：

| 项目 | 更新规则 | 版本来源 |
|---|---|---|
| `ARG VERSION=`（两处） | 始终更新为目标版本 | grafana/alloy 最新稳定 release |
| `FROM golang:X.Y` | 跟随上游 `go.mod` 的 `go` 指令 | 目标 tag 的 `go.mod` |
| `FROM node:N` | 跟随 Node.js 最新 LTS 大版本 | nodejs.org/dist/index.json |
| `FROM alpine:X.Y` | **不自动更新**，需手动升级 | — |

最新版本获取顺序：`gh api` → GitHub API → `git ls-remote --tags`（自动回退）。`go.mod` 或 Node LTS 信息获取失败时仅告警，保持对应版本不变。

## 提交与推送

- 默认只修改文件并打印 diff，不提交、不推送。
- `--commit` 按仓库惯例提交：标题 `Update`，正文 `- 升级至 vX.Y.Z`，仅暂存 `Dockerfile`。
- `--push` 必须配合 `--commit`；推送到 `main` 后 CI 自动构建多架构镜像并推送至 ghcr.io。

## 定时检查示例

```bash
# crontab: 每天 9 点检查，发现补丁更新则自动提交推送
0 9 * * * cd /path/to/docker-alloy && uv run update-alloy.py --commit --push
```

> 注意：大版本/中版本变更会被门禁拦截（退出码 2），不会自动提交，需人工评估后手动执行。