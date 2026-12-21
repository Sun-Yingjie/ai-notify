"""A one-shot, signed Feishu notification. No listener or per-chat state."""

import argparse
import base64
import getpass
import hmac
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import warnings
from http.client import HTTPException

SERVICE = "ai-notify.feishu"
ACCOUNT = "device"
ENDPOINT = r"https://open\.feishu\.cn/open-apis/bot/v2/hook/[A-Za-z0-9_-]{16,128}"
LABELS = {"info": "通知", "done": "完成", "action": "待处理", "error": "异常"}


class Problem(Exception):
    def __init__(self, message, code=2):
        super().__init__(message)
        self.code = code


def validate(hook, secret):
    if not re.fullmatch(ENDPOINT, hook) or not re.fullmatch(
        r"[A-Za-z0-9_+=./-]{12,160}", secret
    ):
        raise Problem("请核对飞书自定义机器人 Webhook 和签名密钥。")
    return hook, secret


def vault():
    # Never use a plaintext fallback or a third-party keyring plug-in.
    try:
        if sys.platform == "darwin":
            from keyring.backends.macOS import Keyring as Store
        elif sys.platform == "win32":
            from keyring.backends.Windows import WinVaultKeyring as Store
        else:
            from keyring.backends.SecretService import Keyring as Store
        return Store()
    except (ImportError, RuntimeError) as exc:
        raise Problem(
            "系统凭据库不可用。请检查桌面登录会话或用密钥管理器注入环境变量。"
        ) from exc


def credentials():
    hook, secret = os.getenv("AI_NOTIFY_WEBHOOK"), os.getenv("AI_NOTIFY_SECRET")
    if hook is not None or secret is not None:
        return (*validate(hook or "", secret or ""), "environment")
    value = vault().get_password(SERVICE, ACCOUNT)
    if not value:
        raise Problem("本机尚未配置。请在终端运行 ai-notify --setup。")
    data = json.loads(value)
    return (*validate(data["hook"], data["secret"]), "keyring")


def setup(replace):
    if "AI_NOTIFY_WEBHOOK" in os.environ or "AI_NOTIFY_SECRET" in os.environ:
        raise Problem("环境变量已设置，请先移除它们再配置凭据库。")
    db = vault()
    if db.get_password(SERVICE, ACCOUNT) and not replace:
        raise Problem("已有设备机器人。要更换时使用 --setup --replace。")
    if not sys.stdin.isatty():
        raise Problem("请在本机交互终端录入凭据。")
    # Fail closed if getpass would fall back to an echoing stream.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        hook, secret = validate(
            getpass.getpass("Webhook（隐藏输入） ").strip(),
            getpass.getpass("签名密钥（隐藏输入） ").strip(),
        )
    db.set_password(SERVICE, ACCOUNT, json.dumps({"hook": hook, "secret": secret}))
    if credentials()[:2] != (hook, secret):
        raise Problem("凭据写入后校验未通过。")
    print("已存入系统凭据库，未发送消息。")


def render(body, task="", agent="", status="info"):
    body = body.strip().replace("\r\n", "\n")
    if not body or "\x00" in body:
        raise Problem("请输入简短的通知内容。")
    tags = [LABELS[status], task.strip(), agent.strip()]
    if any(len(t) > 64 or not t.isprintable() for t in tags):
        raise Problem("任务与来源请各用不超过 64 个字符的单行文本。")
    text = "【" + " · ".join(filter(None, tags)) + "】" + body
    if re.search(
        r"(?i)open\.feishu\.cn/open-apis/bot/|-----BEGIN [\w ]*PRIVATE KEY-----", text
    ):
        raise Problem("内容包含凭据地址或私钥标记，已取消发送。")
    if len(text) > 2000:
        raise Problem("请将通知摘要缩短到 2,000 字符以内。")
    # Webhook text can interpret <at ...> mentions.
    return re.sub(r"<(?=/?at(?:\s|>))", "＜", text, flags=re.IGNORECASE)


def signed_body(text, secret, now):
    stamp = str(int(now))
    key = (stamp + "\n" + secret).encode("utf-8")
    signature = base64.b64encode(hmac.digest(key, b"", "sha256")).decode("ascii")
    payload = {
        "timestamp": stamp,
        "sign": signature,
        "msg_type": "text",
        "content": {"text": text},
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(raw) > 20000:
        raise Problem("消息超过飞书请求大小限制。")
    return raw


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def send(text):
    hook, secret, _ = credentials()
    req = urllib.request.Request(
        hook,
        data=signed_body(text, secret, time.time()),
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=10) as resp:
            if resp.status != 200:
                raise Problem(f"飞书 HTTP {resp.status}，请核对群消息。", 4)
            result = json.loads(resp.read(32768))
    except urllib.error.HTTPError as exc:
        exc.close()
        raise Problem(
            f"飞书 HTTP {exc.code}，请检查机器人设置或限流。",
            3 if 400 <= exc.code < 500 else 4,
        ) from None
    except (OSError, HTTPException, ValueError) as exc:
        raise Problem("未取得飞书回执，送达情况未知。请先核对群消息。", 4) from exc
    code = result.get("code") if isinstance(result, dict) else None
    if type(code) is not int:
        raise Problem("飞书回执格式未知，请核对群消息。", 4)
    if code != 0:
        raise Problem(
            f"飞书拒绝发送（code={code}）。请检查签名、设备时钟和机器人设置。", 3
        )
    print('{"ok":true,"code":0}')


class Parser(argparse.ArgumentParser):
    def error(self, message):
        # Malformed arguments can contain private text. Never echo them.
        raise Problem(
            "命令参数无效。请用 ai-notify --help 查看用法，凭据请通过 --setup 录入。"
        )


def cli(argv):
    p = Parser(
        allow_abbrev=False,
        prog="ai-notify",
        description="用这台设备的机器人发一条飞书通知。",
    )
    p.add_argument("text", nargs="?", help="正文，使用 - 从标准输入读取 UTF-8 文本")
    p.add_argument("--task", "-t", default="", help="简短的对话名或任务名")
    p.add_argument("--agent", "-a", default="", help="可选的 AI 或工具名")
    p.add_argument("--status", "-s", choices=LABELS, default="info")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument(
        "--preview", action="store_true", help="仅预览，不访问凭据或网络"
    )
    modes.add_argument("--check", action="store_true", help="检查本机配置，不发送消息")
    modes.add_argument("--setup", action="store_true", help="录入本机的设备机器人")
    p.add_argument("--replace", action="store_true", help="配合 --setup 更换本机凭据")
    args = p.parse_args(argv)
    if args.replace and not args.setup:
        raise Problem("更换凭据需配合 --setup。")
    if args.setup or args.check:
        if args.text is not None or args.agent or args.task or args.status != "info":
            raise Problem("配置和检查不能附带通知。")
        if args.check:
            print("本机凭据已配置（" + credentials()[2] + "），未发送消息。")
        else:
            setup(args.replace)
        return
    if args.text is None:
        if args.preview or args.task or args.agent or args.status != "info":
            raise Problem("缺少通知正文。")
        p.print_help()
        return
    body = args.text
    if body == "-":
        if sys.stdin.isatty():
            raise Problem("请用管道传入正文，或直接提供正文参数。")
        data = sys.stdin.buffer.read(10000)
        if len(data) >= 10000:
            raise Problem("输入过长，请只提供简短摘要。")
        body = data.decode("utf-8")
    msg = render(body, args.task, args.agent, args.status)
    if args.preview:
        print(msg)
    else:
        send(msg)


def main(argv=None):
    try:
        cli(argv)
        return 0
    except Problem as exc:
        print(str(exc), file=sys.stderr)
        return exc.code
    except getpass.GetPassWarning:
        print("无法隐藏输入，请改用本机交互终端。", file=sys.stderr)
        return 2
    except (KeyboardInterrupt, EOFError):
        print("已取消。", file=sys.stderr)
        return 130
    except Exception:  # noqa: BLE001 - backend exceptions can contain the full webhook
        print("无法完成操作，请检查本机凭据库和输入格式。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
