# 新设备接入与升级

同一个飞书群的多台可信设备可以共用一个自定义机器人。每台设备独立保存凭据和设备名，程序只在本机执行。将以下步骤交给 AI 时，凭据由设备所有者在自己的终端中输入。

## 1. 安装命令

需要 Git、Python 3.10+ 和 [uv](https://docs.astral.sh/uv/)。先用 `uv tool list` 和 `ai-notify --help` 检查是否已安装。若有同名命令，确认来源后再更新。以下命令从 GitHub 获取固定版本的命令与 Skill。

```sh
git clone --depth 1 --branch v1.1.0 https://github.com/Sun-Yingjie/ai-notify.git
cd ai-notify
uv tool install .
```

已使用 uv 安装本项目的设备将最后一步换成 `uv tool install --reinstall .`。只需要命令时也可直接安装远端版本。

```sh
uv tool install --reinstall "git+https://github.com/Sun-Yingjie/ai-notify.git@v1.1.0"
```

若找不到命令，请用 `uv tool dir --bin` 查看可执行文件目录，或运行 `uv tool update-shell` 后重开终端。

## 2. 核对设备名

先预览。未设置别名时，默认使用系统主机名第一个点之前的部分。若其中包含姓名、工号、内部资产信息等，请在发送前改成合适的别名。

```sh
ai-notify --preview -t 接入检查 -a Codex "工具已就绪"
```

改名只更新本机的显示名文件，可在首次配置之前或之后执行。以下例子使用“工作站”，实际接入时请给每台设备起一个易区分的名字。

```sh
ai-notify --set-device "工作站"
ai-notify --preview -t 接入检查 -a Codex "工具已就绪"
```

预期输出为 `【通知 · 工作站 · Codex · 接入检查】工具已就绪`。设备名用 1 至 64 个可打印字符，避免标题分隔符、链接和换行。名称会在群里公开显示。

## 3. 安装或更新 Skill

**Codex** 用户从仓库根目录复制 `skill/ai-notify`。以下命令仅在同名目录不存在时安装。若为升级，请先比较并备份本地修改，再用同一版本的 `SKILL.md` 和 `agents/openai.yaml` 更新对应文件。新开对话可加载更新后的技能。

在 macOS 或 Linux 上运行以下命令。

```sh
skills="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$skills"
if [ ! -e "$skills/ai-notify" ]; then cp -R skill/ai-notify "$skills/"; fi
```

在 Windows PowerShell 中运行以下命令。

```powershell
$root = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
$skills = Join-Path $root 'skills'
New-Item -ItemType Directory -Path $skills -Force | Out-Null
if (-not (Test-Path (Join-Path $skills 'ai-notify'))) {
    Copy-Item 'skill/ai-notify' -Destination $skills -Recurse
}
```

**其他 AI** 只要能执行本地命令，也可直接使用下面的任务指令。

> 在我指定的条件满足时，用 ai-notify 发送一条结果摘要。用 --task 标明任务，用 --agent 标明工具，用 --status 区分 done、action、error 或 info。命令会自动加上设备名。只发送授权的简短结果，不要附带原始日志、源码或凭据。若无法确认送达，报告情况并停止重试。

## 4. 接入同一机器人

1. 在本机执行 `ai-notify --check`。如果已配置目标机器人，可直接使用。检查不会联网，也无法从凭据判断群名。
2. 仅在还没有目标机器人时，由有权限的成员在飞书桌面端进入目标群，选择 **设置 → 群机器人 → 添加机器人 → 自定义机器人**，开启签名校验。建议使用中性的机器人名称。接入的每台设备无需登录飞书。
3. 由设备所有者通过可信渠道取得同一组 Webhook 和签名密钥，在新设备本地交互终端执行 `ai-notify --setup`。按提示依次输入两项隐藏凭据和群内显示的设备名。回车可沿用当前名称。不要把凭据放入聊天、命令参数、代码或 GitHub。
4. 再运行 `ai-notify --check` 和 `ai-notify --preview -a Codex -t 接入测试 "这是一条测试通知。"`。获得发送许可后，去掉 `--preview` 实际发送一次，检查目标群与标题中的设备名。

机器人凭据默认使用 macOS 登录钥匙串、Windows 凭据管理器或 Linux Secret Service。命令和后台任务应以可访问相应凭据库的用户运行。

无桌面凭据库的服务器可通过任务平台的密钥管理功能向发送进程成对注入 `AI_NOTIFY_WEBHOOK` 和 `AI_NOTIFY_SECRET`。它们优先于系统凭据库，只提供一个时会报错。请勿写入共享环境、脚本或 shell 历史。设备别名仍通过运行任务的系统用户执行 `--set-device` 设置。

## 5. 维护

- **从 v1.0.1 升级**　原有参数和凭据保留。标题顺序更新为状态、设备、AI、任务。使用 `--set-device` 设置本机名字即可。若要把其他设备切换到共享机器人，在那些设备上用 `--setup --replace` 录入共享凭据。
- **轮换密钥**　在飞书完成轮换，再在每台共用该机器人的设备执行 `ai-notify --setup --replace`。环境变量方式应更新相应密钥管理器。
- **停用单台设备**　先停用该设备上的发送任务，移除本机凭据库中服务名 `ai-notify.feishu`、账号名 `device` 对应的条目，或撤销任务注入的凭据。按需执行 `uv tool uninstall ai-notify-feishu-device` 并移除 Skill 和设备名文件。删除群机器人会影响所有共用设备。设备丢失或泄密时需要轮换共享密钥。

设备名文件只保存公开显示名。移除后会回到短主机名。

| 系统 | 文件位置 |
| --- | --- |
| macOS | `~/Library/Application Support/ai-notify/device.txt` |
| Windows | `%LOCALAPPDATA%\ai-notify\device.txt` |
| Linux | `~/.config/ai-notify/device.txt` |
