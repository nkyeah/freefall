"""Run with the embedded Windows Python. No visible window, screen capture or cloud service."""

import asyncio
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(sys.executable).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("preview", Path(__file__).with_name("preview.py"))
preview = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preview)


class OllamaStub(BaseHTTPRequestHandler):
    """Answer Ollama's capability request and mimic a streamed vision reply on an ephemeral port."""

    def log_message(self, *_):
        pass

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.received.append((self.path, self.headers.get("authorization"), payload))
        if self.path == "/api/show":
            mime, data = "application/json", json.dumps(self.server.meta)
        elif self.path == "/v1/chat/completions":
            reply = 'say "本地测试"\ndone "finished"\n'
            chunk = {"choices": [{"delta": {"content": reply}, "finish_reason": "stop"}]}
            mime, data = "text/event-stream", "data: " + json.dumps(chunk) + "\n\ndata: [DONE]\n\n"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.end_headers()
        self.wfile.write(data.encode())


@contextlib.contextmanager
def stub(meta):
    with ThreadingHTTPServer(("127.0.0.1", 0), OllamaStub) as server:
        server.meta, server.received = meta, []
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.object(preview, "OLLAMA", f"http://127.0.0.1:{server.server_port}"):
                yield server.received
        finally:
            server.shutdown()
            thread.join()


def simulate(task, model=""):
    request = {"task": task, "model": model, "scope": "fake", "approved": ["", model]}
    with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()) as capture:
        asyncio.run(preview.start(ROOT, request, work))
        return capture.getvalue()


class PreviewSmoke(unittest.TestCase):
    def test_demo_uses_client_plans(self):
        output = simulate(preview.DEMO)
        self.assertIn("mouse_down left", output)
        self.assertIn("unicode 19 chars", output)

    def test_windows_shortcuts_and_unicode(self):
        self.assertIn("key_down control", simulate("放大"))
        self.assertIn("unicode 10 chars", simulate("输入 你好，Windows"))
        self.assertIn("scroll 0 -9", simulate("向下滚动"))

    def test_bad_scope_or_missing_consent(self):
        for request in (
            {"scope": "fake", "app": "notepad"},
            {"scope": "app", "app": ""},
            {"scope": "app", "app": "notepad"},
            {"scope": "app", "app": "notepad", "approved": ["other", ""]},
            {"scope": "app", "app": "notepad", "model": "test", "approved": ["notepad", ""]},
            {"scope": "fake", "model": "test"},
            {"scope": "app", "app": "WindowsTerminal.exe", "approved": ["WindowsTerminal.exe", ""]},
            {"scope": "app", "app": "--yes", "approved": ["--yes", ""]},
            {"scope": "screen"},
        ):
            with self.subTest(request=request), self.assertRaises(preview.PreviewError):
                preview.request_args({"task": "放大", **request})

    def test_wrong_model_never_launches_client(self):
        with patch.object(asyncio, "create_subprocess_exec") as spawn:
            for meta in ({"capabilities": ["completion"]}, {"remote_host": "example", "capabilities": ["vision"]}):
                with stub(meta), self.assertRaises(preview.PreviewError):
                    simulate("描述画面", "stub")
            spawn.assert_not_called()

    def test_local_vision_transport(self):
        with patch.dict(os.environ, {"OLLAMA_API_KEY": "not-a-key"}), stub({"capabilities": ["vision"]}) as received:
            output = simulate("描述画面", "stub")
        self.assertIn("本地测试", output)
        self.assertEqual([r[0] for r in received], ["/api/show", "/v1/chat/completions"])
        self.assertTrue(all(auth is None for _, auth, _ in received))
        self.assertIn("data:image/jpeg;base64,", json.dumps(received[-1][2]))


if __name__ == "__main__":
    for key in list(os.environ):
        if key.upper().startswith("FREEFALL_"):
            del os.environ[key]
    unittest.main(verbosity=2)
