# 新设备接入

目标是让新设备上的 AI 和自动化任务共用一个命令，机器人只配置一次。以下步骤适用于人工安装和受委托的本地 AI。安装、离线预览和发送消息分别进行。

## 1. 安装并预览

先检查 `ai-notify --help` 是否已经可用。已有同名命令时核对来源，避免覆盖无关工具。安装需要 Git、Python 3.10+ 和 [uv](https://docs.astral.sh/uv/)。以下命令在新目录中执行。

```sh
git clone --depth 1 --branch v1.0.1 https://github.com/Sun-Yingjie/ai-notify.git
cd ai-notify
uv tool install .
ai-notify --preview --task 接入检查 --agent Codex --status info "工具已就绪"
```

预期输出为 `【通知 · 接入检查 · Codex】工具已就绪`。若命令找不到，用 `uv tool dir --bin` 查看命令所在目录。可以运行 `uv tool update-shell` 后重新打开终端。也可以用 `pipx install .` 替代 uv 安装。

## 2. 让新对话找到它

**Codex** 可将本仓库的 `skill/ai-notify` 复制到用户技能目录，再打开新对话。以下命令从仓库根目录执行，已有同名技能时会停止复制。

macOS / Linux：

```sh
skills="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skills"
if [ ! -e "$skills/ai-notify" ]; then cp -R skill/ai-notify "$skills/"; fi
```

Windows PowerShell：

```powershell
$root = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skills = Join-Path $root 'skills'
New-Item -ItemType Directory -Path $skills -Force | Out-Null
if (-not (Test-Path (Join-Path $skills 'ai-notify'))) {
    Copy-Item 'skill/ai-notify' -Destination $skills -Recurse
}
```

**其他 AI** 只要能执行本地命令，就可以使用以下任务指令，无需安装技能。

> 在我指定的条件满足时，用 ai-notify 发送一条结果摘要。用 --task 标明本次任务，用 --agent 标明工具，用 --status 区分 done、action、error 或 info。发送前确认结果，不要附带原始日志、源码、路径或凭据。若无法确认送达，报告情况并停止重试。

## 3. 由设备所有者配置飞书

1. 本机运行 `ai-notify --check`。若已配置，先确认现有机器人的归属，避免不必要的重新配置。检查本身不向飞书发请求。
2. 在飞书桌面端选定正确的企业身份及目标群，进入 **设置 → 群机器人 → 添加机器人 → 自定义机器人**。用设备名命名，开启签名校验，建议仅允许群主与添加者管理。
3. 在设备本地的交互终端运行 `ai-notify --setup`，依次输入 Webhook 和签名密钥。不要把它们发到 AI 聊天、命令参数、仓库、GitHub Issue 或群里。
4. 运行 `ai-notify --check`。只有获得群消息发送授权后才实际发送，例如 `ai-notify -t 接入测试 "这是设备通知测试。"`。核对群名、机器人名和手机通知。

默认支持 macOS 登录钥匙串、Windows 凭据管理器和 Linux Secret Service。命令与后台任务需要在有权访问该凭据库的用户环境中执行。

没有桌面凭据库时，可以用任务平台的密钥管理功能把 `AI_NOTIFY_WEBHOOK` 和 `AI_NOTIFY_SECRET` **成对**注入发送进程。这两个环境变量优先于系统凭据库，只有一个时会报错。避免写进共享环境、脚本或 shell 历史。无法访问飞书的隔离设备请保留原有网络策略。

## 4. 维护

- **换密钥**　在飞书里完成轮换，再执行 `ai-notify --setup --replace`。使用环境变量的任务在其密钥管理器中更新。
- **升级**　先核对 GitHub 发布标签。用 `uv tool install --reinstall "git+https://github.com/Sun-Yingjie/ai-notify.git@v1.0.1"` 安装指定版本，将示例中的标签替换为目标版本。更新技能前检查本地是否有自定义内容。
- **停用**　从群里移除该设备机器人，撤销任务注入的凭据，或从本地系统凭据库删除服务名 `ai-notify.feishu`、账号名 `device` 对应的项目。用 `uv tool uninstall ai-notify-feishu-device` 卸载命令，按需移除复制的技能。
