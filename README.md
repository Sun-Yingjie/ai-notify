# ai-notify

[![checks](https://github.com/Sun-Yingjie/ai-notify/actions/workflows/checks.yml/badge.svg)](https://github.com/Sun-Yingjie/ai-notify/actions/workflows/checks.yml)

**多台设备、多个 AI 共用一个飞书群机器人。** 每台设备配置一次显示名。AI 和脚本沿用同一条命令，标题自动标明状态、设备、AI 和任务。

> 【完成 · 工作站 · Codex · 回归测试】36 项通过，无失败。
>
> 【待处理 · 笔记本 · Claude Code · 数据清洗】发现两份同名输入，请确认保留哪一份。
>
> 【失败 · 计算节点 · Python · 夜间构建】缺少依赖，已停止构建。

程序按需启动，直接向飞书发送一条签名消息后退出。无需中转服务器、常驻进程或本机登录飞书。附带 [Codex Skill](skill/ai-notify/SKILL.md)，其他能执行本机命令的 AI 也可使用。

## 交给新设备上的 AI

> 请按 https://github.com/Sun-Yingjie/ai-notify/blob/v1.1.0/INSTALL.md 安装 ai-notify v1.1.0 和适用的 Skill。先检查已有配置并离线预览，告诉我群里会看到的设备名。复用现有飞书群机器人。若缺少凭据，等我在本机终端中录入。不要索取或输出 Webhook 和密钥，未经我同意不要发送测试消息。

## 快速开始

需要 Python 3.10+、[uv](https://docs.astral.sh/uv/) 和 Git。安装后可以先给本机设置一个公开显示的名字。这些命令不会推送消息。

```sh
uv tool install "git+https://github.com/Sun-Yingjie/ai-notify.git@v1.1.0"
ai-notify --set-device "工作站"
ai-notify --preview -t 回归测试 -a Codex -s done "36 项通过。"
```

输出为 `【完成 · 工作站 · Codex · 回归测试】36 项通过。`。设备名会保留到后续调用中。未设置时默认取系统主机名的第一段，首次发送前请检查其是否适合在群内展示。

### 新设备

在目标飞书群中准备一个启用了签名校验的[自定义机器人](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)。同一群内的可信设备复用这一组 Webhook 和签名密钥，不必逐台创建机器人。分别在各设备的交互终端运行以下命令。

```sh
ai-notify --setup
ai-notify --check
```

按提示输入 Webhook 和签名密钥，两项均隐藏输入。随后填写群里显示的设备名，按回车保留提示中的默认值。凭据保存在当前用户的系统凭据库。设备名单独保存在本地。检查只验证凭据可读且格式正确。

### 从 v1.0.1 升级

原有命令参数和钥匙串凭据继续有效。下面的命令保留原有目标群，更新后只需设置设备名。配套 Skill 请按[接入和升级指南](INSTALL.md)同步更新。

```sh
uv tool install --reinstall "git+https://github.com/Sun-Yingjie/ai-notify.git@v1.1.0"
ai-notify --set-device "工作站"
ai-notify --check
```

若原来每台设备各有一个机器人，先选定共用的机器人。只在需要切换的设备上用 `ai-notify --setup --replace` 更换凭据。安装新版不会自动在设备间传输凭据。

## 发送通知

以下命令会**实际向绑定的群发送一条消息**。

```sh
ai-notify -s done -a Codex -t 回归测试 "36 项通过，无失败。"
```

最简形式为 `ai-notify "任务已完成"`，显示 `【通知 · 工作站】任务已完成`。省略的 AI 和任务字段不会留空位。

| 参数 | 用途 |
| --- | --- |
| 正文 | 用 `-` 从标准输入读取 UTF-8 正文 |
| `-t` / `--task` | 对话或任务简称 |
| `-a` / `--agent` | AI 或脚本名，无需包含设备名 |
| `-s` / `--status` | `info` 通知（默认）、`done` 完成、`action` 待处理、`error` 异常 |
| `--preview` | 查看完整标题和正文，不访问凭据或网络 |
| `--set-device NAME` | 仅更改本机显示名，不访问凭据或网络 |
| `--check` | 查看设备名并检查本机凭据，不联网 |
| `--setup` | 交互式配置机器人和设备名。更换凭据时加 `--replace` |

从程序发送时可以使用参数数组和标准输入，避免把任务文本拼进 shell。

```python
import subprocess

def notify(task, summary):
    subprocess.run(
        ["ai-notify", "-t", task, "-a", "Python", "-s", "done", "-"],
        input=summary.encode("utf-8"),
        check=True,
    )
```

成功返回 `{"ok":true,"code":0}` 表示飞书接受了请求，手机横幅仍取决于通知设置。退出码 2 表示输入或配置错误，3 表示请求被拒绝，4 表示结果未确定。遇到超时请先核实群内记录，程序不会自动重发。

## 隐私和边界

- **只在可信设备间共享凭据。** 持有凭据的设备可以使用任意显示名，不能依靠标题做身份认证。单台设备泄密时需要轮换共享凭据并更新所有使用它的设备。若需要单独撤销权限，可继续使用独立机器人。
- 每次调用只发一条摘要，标题和正文合计最多 2,000 字符。不要发送凭据、私有代码、对话全文或原始日志。内置过滤仅覆盖少数明显标记。
- 本工具不提供后台队列或离线补发。共享机器人也共享发送额度，高频任务请先合并摘要。
- 在仓库根目录执行 `python -IB -m unittest discover -s tests -v` 可运行离线测试。测试使用临时配置、模拟凭据及模拟 HTTP 响应。
