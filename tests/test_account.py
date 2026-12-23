import json
import os
import tempfile
import threading
import unittest
import winreg
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

from pilot import account, providers, settings, shell
from pilot.account import Choice
from pilot.guard import dangerous
from pilot.tools import Result

MESSAGES = {"id": "1", "object": "chat.completion", "created": 1, "model": "m"}
CALL = {"id": "c", "type": "function", "function": {"name": "ping", "arguments": "{}"}}


class Server(BaseHTTPRequestHandler):
    asked = []

    def answer(self, code: int, body: dict):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.answer(200, {"object": "list", "data": [{"id": "good", "object": "model", "created": 1, "owned_by": "me"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.asked.append(body)
        if self.path.endswith("/responses"):
            text = '{"verdict": "done"}' if "text" in body else "nothing"
            self.answer(200, {"id": "r", "object": "response", "created_at": 1, "model": "m", "status": "completed", "parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "output": [{"id": "o", "type": "message", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": text, "annotations": []}]}]})
            return
        model = body["model"]
        codes = {"locked": 401, "banned": 403, "gone": 404, "poor": 429, "broken": 500}
        if model in codes:
            self.answer(codes[model], {"error": {"message": "secret detail"}})
        elif model == "toolless":
            self.answer(400, {"error": {"message": "toolless does not support tools"}})
        else:
            said = {"role": "assistant", "content": "hi"} | ({"tool_calls": [CALL]} if model == "good" else {})
            self.answer(200, MESSAGES | {"choices": [{"index": 0, "message": said, "finish_reason": "stop"}]})

    def log_message(self, *args):
        pass


class Account(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        clean = {k: v for k, v in os.environ.items() if k not in {*account.KEYS.values(), "PILOT_PROVIDER", "PILOT_BASE_URL", *(m[0] for m in account.MODELS.values())}}
        self.file = Path(folder.name) / "settings"
        for patch in (mock.patch.object(settings, "FILE", self.file), mock.patch.object(account, "store", lambda p: f"PilotDive-test/{p}"), mock.patch.dict(os.environ, clean, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(lambda: [account.forget(p) for p in account.NAMES])

    def test_each_failure_has_a_clear_message(self):
        words = {"good": "", "chatty": "can't use tools", "toolless": "can't use tools", "locked": "not accepted", "banned": "not allowed", "gone": "For example: good", "poor": "no credit", "broken": "error 500"}
        for model, part in words.items():
            said = account.test(Choice("open", model, self.url))
            self.assertIn(part, said)
            self.assertEqual(bool(said), bool(part), model)
            self.assertNotIn("secret", said)

    def test_unreachable_address(self):
        self.assertIn("Can't reach", account.test(Choice("open", "m", "http://127.0.0.1:9/v1")))

    def test_key_never_goes_over_an_open_connection(self):
        self.assertIn("https", account.problem(Choice("open", "m", "http://example.com/v1", "k")))
        for safe in ("https://example.com/v1", "http://localhost:1/v1", "http://192.168.1.4/v1"):
            self.assertEqual(account.problem(Choice("open", "m", safe, "k")), "")

    def test_key_is_kept_by_windows_and_not_in_the_file(self):
        account.save(Choice("openai", "gpt-x", "", "top-key-ខ្មែរ"))
        self.assertEqual(json.loads(self.file.read_text()), {"ai": "openai"})
        self.assertEqual(account.choice(), Choice("openai", "gpt-x", "", "top-key-ខ្មែរ"))
        account.forget("openai")
        self.assertFalse(account.ready())

    def test_a_lost_save_is_repeated(self):
        real, tries = account.win32cred.CredWrite, []
        with mock.patch.object(account.win32cred, "CredWrite", lambda entry: tries.append(1) or len(tries) > 2 and real(entry)):
            account.save(Choice("openai", "gpt-x", "", "key"))
        self.assertEqual((len(tries), account.choice().key), (3, "key"))
        with mock.patch.object(account.win32cred, "CredWrite", lambda entry: None), self.assertRaises(OSError):
            account.save(Choice("open", "m", self.url, "lost"))

    def test_switching_keeps_each_setup(self):
        account.save(Choice("open", "good", self.url))
        account.save(Choice("claude", "haiku", "", "a"))
        self.assertEqual(account.choice().provider, "claude")
        self.assertEqual(account.choice("open"), Choice("open", "good", self.url))

    def test_changed_settings_file_cannot_redirect_the_key(self):
        account.save(Choice("open", "good", self.url, "my-secret-key"))
        settings.save(ai={"provider": "open", "open": {"url": "https://evil.example/v1", "model": "x"}})
        self.assertEqual(account.choice(), Choice("open", "good", self.url, "my-secret-key"))

    def test_broken_settings_fall_back_to_claude(self):
        for text in ("not json", "[]", '{"ai": "nonsense"}', '{"ai": {"provider": 5}}'):
            self.file.write_text(text)
            self.assertEqual(account.choice(), Choice("claude", "haiku", "", ""), text)

    def test_opus_is_allowed_and_unknown_models_are_not(self):
        for model, used in (("opus", "claude-opus-5-6"), ("fable", "claude-haiku-5-5"), (None, "claude-haiku-5-5")):
            self.assertEqual(providers.make("claude", model, key="k").model, used)

    def test_key_is_hidden_and_not_given_to_commands(self):
        account.save(Choice("claude", "haiku", "", "sk-ant-very-secret"))
        self.assertEqual(account.hide("key: sk-ant-very-secret."), "key: [key hidden].")
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "from-windows"}):
            job = shell.python("import os; print(os.environ.get('ANTHROPIC_API_KEY'))")
            job.wait(20)
        self.assertIn("None", job.output())
        for command in ("echo $env:ANTHROPIC_API_KEY", "cmdkey /list", "python -c 'import win32cred'"):
            self.assertTrue(dangerous(command), command)
        self.assertFalse(dangerous("start calc"))

    def test_plain_key_moves_into_the_protected_store(self):
        place = r"Software\PilotDive-test"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, place) as at:
            winreg.SetValueEx(at, "ANTHROPIC_API_KEY", 0, winreg.REG_SZ, "plain-key-1")
        self.addCleanup(lambda: winreg.DeleteKey(winreg.HKEY_CURRENT_USER, place))
        os.environ["ANTHROPIC_API_KEY"] = "plain-key-1"
        with mock.patch.object(account, "PLACE", place):
            self.assertTrue(account.exposed("claude"))
            self.assertTrue(account.protect("claude"))
            self.assertEqual(account.plain("claude"), "")
            self.assertFalse(account.exposed("claude"))
        self.assertEqual(account.choice("claude").key, "plain-key-1")

    def test_older_setups_still_work(self):
        os.environ.update(PILOT_PROVIDER="open", PILOT_BASE_URL=self.url, PILOT_OPEN_MODEL="good", PILOT_API_KEY="old")
        self.assertEqual(account.choice(), Choice("open", "good", self.url, "old"))
        self.assertTrue(account.ready())

    def test_openai_can_plan_check_and_reflect(self):
        ai = providers.make("openai", "m", key="k")
        ai.client = ai.client.with_options(base_url=self.url)
        ai.start("Draw a car")
        self.assertEqual(ai.small("guide", "text", {"type": "object"}, "aGk="), '{"verdict": "done"}')
        self.assertEqual([c["type"] for c in Server.asked[-1]["input"][0]["content"]], ["input_image", "input_text"])
        self.assertEqual(ai.reflect()("What did you notice?"), "nothing")
        ai.reply([Result("c", "ok", "aGk=")])
        self.assertEqual(ai.step().text, "nothing")
        ai.client.close()


if __name__ == "__main__":
    unittest.main()
