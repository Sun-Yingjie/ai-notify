"""Offline tests. Never contact Feishu or the real OS vault."""

import base64
import hashlib
import hmac
import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_notify as api

HOOK = "https://open.feishu.cn/open-apis/bot/v2/hook/" + ("X" * 36)
SECRET = "offline-only-sign-key"


class Device(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.net = patch.object(api.urllib.request, "build_opener")
        self.opener = self.net.start().return_value
        self.key = patch.object(api, "vault")
        self.store = self.key.start().return_value
        self.store.get_password.return_value = json.dumps(
            {"hook": HOOK, "secret": SECRET}
        )
        self.res = self.opener.open.return_value.__enter__.return_value
        self.res.status = 200
        self.res.read.return_value = b'{"code":0}'

    def tearDown(self):
        for p in (self.key, self.net, self.env):
            p.stop()

    def cli(self, *args):
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = api.main(list(args))
        log = out.getvalue() + err.getvalue()
        self.assertNotIn(HOOK, log)
        self.assertNotIn(SECRET, log)
        return code, log

    def test_shared_destination(self):
        self.assertEqual(
            0, self.cli("-a", "Codex", "-t", "任务 A", "-s", "done", "结果一")[0]
        )
        self.assertEqual(
            0, self.cli("-t", "任务 B", "-a", "AI", "-s", "action", "结果二")[0]
        )
        r1, r2 = [call.args[0] for call in self.opener.open.call_args_list]
        self.assertEqual(HOOK, r1.full_url)
        self.assertEqual(r1.full_url, r2.full_url)
        self.assertIn(
            "【完成 · 任务 A · Codex】", json.loads(r1.data)["content"]["text"]
        )
        self.assertIn(
            "【待处理 · 任务 B · AI】", json.loads(r2.data)["content"]["text"]
        )

    def test_feishu_sign_and_body(self):
        t = 1742213484
        with patch.object(api.time, "time", return_value=t):
            rc, result = self.cli("测试")
        self.assertTrue(json.loads(result)["ok"])
        self.assertEqual(rc, 0)
        req = self.opener.open.call_args.args[0]
        self.assertEqual(req.get_method(), "POST")
        data = json.loads(req.data)
        self.assertEqual(data["msg_type"], "text")
        self.assertEqual(data["timestamp"], str(t))
        key = (str(t) + "\n" + SECRET).encode()
        self.assertEqual(
            base64.b64decode(data["sign"]), hmac.new(key, b"", hashlib.sha256).digest()
        )

    def test_bad_signature(self):
        self.res.read.return_value = b'{"code":19021}'
        self.assertEqual(3, self.cli("abc")[0])
        self.opener.open.assert_called_once()

    def test_timeout(self):
        self.opener.open.side_effect = TimeoutError(HOOK)
        self.assertEqual(4, self.cli("abc")[0])
        self.opener.open.assert_called_once()

    def test_limit(self):
        self.opener.open.side_effect = HTTPError(HOOK, 429, SECRET, {}, None)
        self.assertEqual(3, self.cli("abc")[0])
        self.opener.open.assert_called_once()

    def test_preview_and_input(self):
        stdin = Mock(
            **{"isatty.return_value": False}, buffer=io.BytesIO("首行\n次行".encode())
        )
        with patch.object(api.sys, "stdin", stdin):
            code, out = self.cli("--preview", "-")
        self.assertEqual(code, 0)
        self.assertIn("首行\n次行", out)
        self.store.get_password.assert_not_called()
        self.opener.open.assert_not_called()

    def test_check(self):
        self.assertEqual(0, self.cli("--check")[0])
        self.opener.open.assert_not_called()

    def test_device_not_set(self):
        self.store.get_password.return_value = None
        self.assertEqual(2, self.cli("通知")[0])
        self.opener.open.assert_not_called()

    def test_bad_hook(self):
        for url in (
            HOOK.replace("https", "http"),
            HOOK + "?evil",
            HOOK.replace(".cn/", ".cn.other/"),
            HOOK + "/extra",
        ):
            self.store.get_password.return_value = json.dumps(
                {"hook": url, "secret": SECRET}
            )
            self.assertEqual(2, self.cli("test")[0])
        self.opener.open.assert_not_called()

    def test_payload_guards(self):
        for text in ("", " ", HOOK, "文" * 2100, "-----BEGIN OPENSSH PRIVATE KEY-----"):
            self.assertEqual(2, self.cli(text)[0])
        self.opener.open.assert_not_called()

    def test_single_device_credential(self):
        self.assertEqual(2, self.cli("--setup")[0])
        self.store.set_password.assert_not_called()
        self.opener.open.assert_not_called()

    def test_do_not_fallback_to_other_device(self):
        os.environ["AI_NOTIFY_SECRET"] = SECRET
        self.assertEqual(2, self.cli("abc")[0])
        self.store.get_password.assert_not_called()
        self.opener.open.assert_not_called()

    def test_bad_reply(self):
        for reply in (b"{}", b'{"code":false}', b"error", b'{"code":null}'):
            self.res.read.return_value = reply
            self.assertEqual(4, self.cli("abc")[0])

    def test_setup_no_echo_no_send(self):
        self.store.get_password.side_effect = [
            None,
            json.dumps({"hook": HOOK, "secret": SECRET}),
        ]
        with (
            patch.object(api.sys.stdin, "isatty", return_value=True),
            patch.object(api.getpass, "getpass", side_effect=[HOOK, SECRET]),
        ):
            self.assertEqual(0, self.cli("--setup")[0])
        self.store.set_password.assert_called_once()
        self.opener.open.assert_not_called()

    def test_no_fallback_to_visible_input(self):
        import warnings

        def unsafe(prompt):
            warnings.warn("no TTY", api.getpass.GetPassWarning, stacklevel=2)
            return SECRET

        with (
            patch.object(api.sys.stdin, "isatty", return_value=True),
            patch.object(api.getpass, "getpass", side_effect=unsafe),
        ):
            self.assertEqual(2, self.cli("--setup", "--replace")[0])
        self.store.set_password.assert_not_called()
        self.opener.open.assert_not_called()

    def test_errors_do_not_echo_input(self):
        for args in [
            ("--hook", HOOK),
            ("--status", SECRET, "body"),
            ("--check", "正文"),
            ("--preview",),
            ("--setup-pipe",),
        ]:
            self.assertEqual(2, self.cli(*args)[0])
        self.opener.open.assert_not_called()

    def test_mentions_neutralized(self):
        body = api.render(
            '提醒 <AT user_id="all">全体</AT> 和 <at user_id="all">全体</at>'
        )
        self.assertNotIn("<at", body.lower())
        self.assertNotIn("</at", body.lower())

    def test_environment_and_redirect(self):
        os.environ.update(AI_NOTIFY_WEBHOOK=HOOK, AI_NOTIFY_SECRET=SECRET)
        self.opener.open.side_effect = HTTPError(HOOK, 302, "redirect", {}, None)
        self.assertEqual(4, self.cli("test")[0])
        self.opener.open.assert_called_once()
        self.store.get_password.assert_not_called()
        handler = api.urllib.request.build_opener.call_args.args[0]
        self.assertIsNone(handler.redirect_request(None, None, None, None, None, None))

    def test_no_echo_on_vault_error(self):
        self.store.get_password.side_effect = RuntimeError(SECRET)
        self.assertEqual(2, self.cli("--check")[0])
        self.opener.open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
