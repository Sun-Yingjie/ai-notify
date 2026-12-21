"""Offline tests. Never contact Feishu or the real OS vault."""

import base64
import hashlib
import hmac
import io
import json
import os
import sys
import tempfile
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
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.device = Path(tmp.name) / "config" / "device.txt"
        path = patch.object(api, "device_path", return_value=self.device)
        host = patch.object(
            api.socket, "gethostname", return_value="Laptop.office.invalid"
        )
        for mocked in (path, host):
            mocked.start()
            self.addCleanup(mocked.stop)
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
            "【完成 · Laptop · Codex · 任务 A】", json.loads(r1.data)["content"]["text"]
        )
        self.assertIn(
            "【待处理 · Laptop · AI · 任务 B】", json.loads(r2.data)["content"]["text"]
        )

    def test_two_devices_same_bot(self):
        for name in ("工作站", "Test laptop"):
            with patch.object(
                api,
                "device_path",
                return_value=self.device.parent / name / "device.txt",
            ):
                self.assertEqual(self.cli("--set-device", name)[0], 0)
                self.assertEqual(
                    self.cli("-s", "done", "-a", "Codex", "-t", "测试", "成功")[0], 0
                )
        requests = [call.args[0] for call in self.opener.open.call_args_list]
        self.assertEqual([req.full_url for req in requests], [HOOK, HOOK])
        self.assertEqual(
            [json.loads(req.data)["content"]["text"] for req in requests],
            [
                "【完成 · 工作站 · Codex · 测试】成功",
                "【完成 · Test laptop · Codex · 测试】成功",
            ],
        )
        self.store.set_password.assert_not_called()

    def test_upgrade_existing_credentials_without_configuration(self):
        self.assertEqual(self.cli("--preview", "正文"), (0, "【通知 · Laptop】正文\n"))
        self.assertFalse(self.device.exists())
        self.assertIn("Laptop", self.cli("--check")[1])
        self.assertEqual(self.cli("正文")[0], 0)
        request = self.opener.open.call_args.args[0]
        self.assertEqual(
            json.loads(request.data)["content"]["text"], "【通知 · Laptop】正文"
        )
        self.store.set_password.assert_not_called()

    def test_persistent_label_is_independent_from_vault(self):
        self.assertEqual(self.cli("--set-device", " 设备 01 ")[0], 0)
        self.assertEqual(self.device.read_bytes(), "设备 01\n".encode())
        if os.name == "posix":
            self.assertEqual(self.device.stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            self.cli("--preview", "-a", "AI", "正文")[1],
            "【通知 · 设备 01 · AI】正文\n",
        )
        self.assertEqual(self.cli("--set-device", "New name")[0], 0)
        self.assertEqual(
            self.cli("--preview", "-t", "测试", "正文")[1],
            "【通知 · New name · 测试】正文\n",
        )
        self.store.get_password.assert_not_called()
        self.store.set_password.assert_not_called()
        self.opener.open.assert_not_called()

    def test_invalid_device_does_not_overwrite_or_send(self):
        api.save_device("Valid")
        for label in (
            "",
            "  ",
            "x\ny",
            "x\t",
            "x·y",
            "bad】",
            "<at>",
            "x" * 65,
            HOOK,
            "x\u202ey",
        ):
            self.assertEqual(self.cli("--set-device", label)[0], 2)
        self.assertEqual(api.device_name(), "Valid")
        self.store.get_password.assert_not_called()
        self.opener.open.assert_not_called()

    def test_exclusive_configuration(self):
        for option in (
            ["--setup"],
            ["--check"],
            ["--replace"],
            ["--preview"],
            ["-t", "t"],
            ["text"],
        ):
            self.assertEqual(self.cli("--set-device", "Device", *option)[0], 2)
        self.assertFalse(self.device.exists())
        self.store.get_password.assert_not_called()
        self.opener.open.assert_not_called()

    def test_corrupt_name_fails_closed(self):
        self.device.parent.mkdir()
        for data in (b"", b"bad\ninput", b"\xff", b"X" * 70, HOOK.encode()):
            self.device.write_bytes(data)
            self.assertEqual(self.cli("正文")[0], 2)
        self.opener.open.assert_not_called()
        self.store.get_password.assert_not_called()

    def test_environment_bot_still_uses_device(self):
        os.environ.update(AI_NOTIFY_WEBHOOK=HOOK, AI_NOTIFY_SECRET=SECRET)
        self.assertEqual(self.cli("--set-device", "Worker 1")[0], 0)
        self.assertEqual(self.cli("abc")[0], 0)
        request = self.opener.open.call_args.args[0]
        self.assertEqual(
            json.loads(request.data)["content"]["text"], "【通知 · Worker 1】abc"
        )
        self.store.get_password.assert_not_called()

    def test_device_counts_towards_message_limit(self):
        api.save_device("d" * 64)
        length = 2000 - len("【通知 · 】") - 64
        self.assertEqual(self.cli("--preview", "x" * length)[0], 0)
        self.assertEqual(self.cli("x" * (length + 1))[0], 2)
        self.opener.open.assert_not_called()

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
            patch("builtins.input", return_value=""),
        ):
            self.assertEqual(0, self.cli("--setup")[0])
        self.store.set_password.assert_called_once()
        self.assertEqual(api.device_name(), "Laptop")
        self.assertEqual(self.device.read_text(encoding="utf-8"), "Laptop\n")
        self.opener.open.assert_not_called()

    def test_custom_setup_and_rotation(self):
        self.store.get_password.side_effect = [
            None,
            *[json.dumps({"hook": HOOK, "secret": SECRET})] * 3,
        ]
        with (
            patch.object(api.sys.stdin, "isatty", return_value=True),
            patch.object(api.getpass, "getpass", side_effect=[HOOK, SECRET] * 2),
            patch("builtins.input", side_effect=["工作站", ""]),
        ):
            self.assertEqual(self.cli("--setup")[0], 0)
            self.assertEqual(self.cli("--setup", "--replace")[0], 0)
        self.assertEqual(api.device_name(), "工作站")
        self.assertEqual(self.store.set_password.call_count, 2)
        self.assertNotIn("工作站", self.store.set_password.call_args.args[2])
        self.opener.open.assert_not_called()

    def test_setup_rejects_secret_as_device(self):
        with (
            patch.object(api.sys.stdin, "isatty", return_value=True),
            patch.object(api.getpass, "getpass", side_effect=[HOOK, SECRET]),
            patch("builtins.input", return_value=SECRET),
        ):
            self.assertEqual(self.cli("--setup", "--replace")[0], 2)
        self.assertFalse(self.device.exists())
        self.store.set_password.assert_not_called()
        self.opener.open.assert_not_called()

    def test_failed_rotation_keeps_previous_name(self):
        api.save_device("Old")
        self.store.set_password.side_effect = RuntimeError(SECRET)
        with (
            patch.object(api.sys.stdin, "isatty", return_value=True),
            patch.object(api.getpass, "getpass", side_effect=[HOOK, SECRET]),
            patch("builtins.input", return_value="New"),
        ):
            self.assertEqual(self.cli("--setup", "--replace")[0], 2)
        self.assertEqual(api.device_name(), "Old")
        self.assertEqual(list(self.device.parent.iterdir()), [self.device])
        self.opener.open.assert_not_called()

    def test_never_forward_shared_credentials(self):
        for secret in (SECRET, HOOK.rsplit("/", 1)[-1]):
            api.save_device("Public")
            self.assertEqual(self.cli("oops " + secret)[0], 2)
            api.save_device(secret)
            self.assertEqual(self.cli("正文")[0], 2)
            self.assertEqual(self.cli("--check")[0], 2)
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
