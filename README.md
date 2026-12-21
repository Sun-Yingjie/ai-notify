# ai-notify

[![checks](https://github.com/Sun-Yingjie/ai-notify/actions/workflows/checks.yml/badge.svg)](https://github.com/Sun-Yingjie/ai-notify/actions/workflows/checks.yml)

**让 AI 和脚本把任务结果发到同一个飞书群。** 每台设备配置一个签名机器人，同一设备上的多个 AI 和对话共用 `ai-notify` 命令。机器人名称表示设备，消息标题区分状态、任务和来源。

> **工作站**<br>
> 【完成 · 回归测试 · Codex】36 项通过，无失败。
>
> **笔记本**<br>
> 【待处理 · 数据清洗 · AI】发现两份同名输入，请确认保留哪一份。

发送时直接调用飞书，无需中转服务器或常驻服务。适用于能执行本地命令的 AI、终端和自动化脚本。工具只在调用时发送，不监听对话。

## 交给另一台设备上的 AI

复制以下内容即可。机密只在新设备本地录入。

> 请从 https://github.com/Sun-Yingjie/ai-notify 安装 v1.0.1。先阅读 INSTALL.md，安装命令和适用的技能，完成离线预览。若尚未配置，等我在本机终端输入新机器人的凭据。不要索取或输出 Webhook 和密钥。未经我同意不要发测试消息。

## 快速开始

需要 Python 3.10 或更高版本、[uv](https://docs.astral.sh/uv/)、Git 和可连接飞书的网络。以下命令安装固定版本并预览一条消息，全程不读取机器人凭据。

```sh
uv tool install "git+https://github.com/Sun-Yingjie/ai-notify.git@v1.0.1"
ai-notify --preview -t 回归测试 -a Codex -s done "36 项通过。"
```

在飞书桌面端进入目标群的 **设置 → 群机器人 → 添加机器人 → 自定义机器人**。用设备名命名，启用签名校验。已有专属机器人的设备可以直接复用。参见[飞书自定义机器人指南](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)。

打开新设备的本机终端，运行以下命令，按提示分别粘贴 Webhook 和签名密钥。两项均隐藏输入。检查通过仅代表凭据可读取且格式正确。

```sh
ai-notify --setup
ai-notify --check
```

下面这条命令会**实际向对应的群发送一条消息**。

```sh
ai-notify -a Codex -t 回归测试 -s done "36 项通过，无失败。"
```

完整的[设备接入步骤](INSTALL.md)包括配套 [Codex 技能](skill/ai-notify/SKILL.md)、无桌面服务器、升级和停用方法。

## 命令接口

最简形式为 `ai-notify "任务已完成"`。同一台设备上的任务不需要注册。

| 参数 | 用途 |
| --- | --- |
| 正文 | 必填。使用 `-` 从管道读取 UTF-8 正文 |
| `-t` / `--task` | 对话或任务简称 |
| `-a` / `--agent` | AI 或脚本名称 |
| `-s` / `--status` | `info` 通知（默认）、`done` 完成、`action` 待处理、`error` 异常 |
| `--preview` | 本地预览，不读取凭据，不发请求 |
| `--check` | 检查本机凭据，不联网 |
| `--setup` | 首次配置。更换机器人时加 `--replace` |

程序里用参数列表和标准输入传递动态文本，避免把用户输入拼进 shell。以下函数会实际发送消息。

```python
import subprocess

def notify(task, summary):
    subprocess.run(
        ["ai-notify", "-t", task, "-s", "done", "-"],
        input=summary.encode("utf-8"),
        check=True,
    )
```

成功发送返回 `{"ok":true,"code":0}`，表示飞书接受了请求。手机是否弹出横幅取决于飞书及系统设置。退出码 2 表示输入或配置错误，3 表示请求被拒绝，4 表示结果未确定。网络超时后请先核实群内记录，程序不会自动重发。

## 隐私和边界

- 仅向已授权的目标群发送用户指定的摘要。正文含标题最多 2,000 字符。不要发送凭据、私有代码、对话全文或原始日志。内置过滤仅覆盖少数明显标记。
- 为每台设备使用独立机器人。默认使用当前系统用户的凭据库。同一用户下运行的程序共享信任边界，只向可信任务开放执行能力。
- 本工具不提供后台队列和离线补发。高频任务请在调用前合并摘要。
- 测试仅使用模拟凭据和模拟 HTTP 响应。开发者可在仓库根目录运行 `python -IB -m unittest discover -s tests -v`。自动化检查不等同于真实设备的凭据库和手机推送联调。
