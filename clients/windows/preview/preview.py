"""Run one dry-run session with the Windows release client, with or without the WPF front end."""

import asyncio
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import httpx
from websockets.asyncio.server import serve

from freefall import instant
from freefall.config import Config
from freefall.providers._http import aclose_all
from freefall.server import Hub, ws_logger

OLLAMA = "http://127.0.0.1:11434"
DEMO = "演示流程"
SHORTCUTS = {
    "放大": "zoom in",
    "缩小": "zoom out",
    "下一标签页": "next tab",
    "下一个标签页": "next tab",
    "上一个标签页": "previous tab",
    "向下滚动": "scroll down",
    "向上滚动": "scroll up",
    "向下翻页": "page down",
    "向上翻页": "page up",
    "撤销": "undo",
    "刷新": "reload",
    "新建标签页": "new tab",
}


class PreviewError(Exception):
    """A message safe to display without exposing window titles, typed data or keys."""


def request_args(request):
    task, app, model = (request.get(key, "").strip() for key in ("task", "app", "model"))
    if not task or not task.isprintable() or len(task) > 512:
        raise PreviewError("请输入一行指令，最多 512 个字符。")
    if request.get("scope") == "app":
        if not re.fullmatch(r"[\w][\w. ()-]{0,99}", app) or app.lower().removesuffix(".exe") in {
            "windowsterminal",
            "applicationframehost",
        }:
            raise PreviewError("请输入已打开的应用进程名，例如 notepad。不能选 Windows Terminal 或共享宿主。")
    elif request.get("scope") != "fake" or app:
        raise PreviewError("请选择模拟桌面或指定应用。")
    if (app or model) and request.get("approved") != [app, model]:
        raise PreviewError("需要先确认本次共享的应用和接收方。")
    if model and (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_./:-]{0,127}", model) or "cloud" in model.lower()):
        raise PreviewError("请填写本机 Ollama 已安装的视觉模型名称。暂不支持云端模型。")
    text = SHORTCUTS.get(task, task)
    if task.startswith("输入 ") and task[3:].strip():
        text = 'type "' + task[3:] + '"'
    if not model and task != DEMO and instant.match(text, platform="windows", app=app) is None:
        raise PreviewError(
            "离线模式只支持演示和快捷指令。试试「放大」「向上滚动」或「输入 你好」。自由提问需要开启 Ollama。"
        )
    if task == DEMO:
        if model:
            raise PreviewError("请将「演示流程」改为你的实际问题，或关闭 Ollama 运行脚本演示。")
        text = "show the offline demo"
    return text, app, model


async def check_model(model):
    """Don't start a capture if Ollama or the selected vision model is unavailable."""
    try:
        async with httpx.AsyncClient(base_url=OLLAMA, trust_env=False, timeout=5) as api:
            response = await api.post("/api/show", json={"model": model})
            if response.status_code == 404:
                raise PreviewError("Ollama 找不到该模型。请用 ollama list 核对已安装的模型名称。")
            response.raise_for_status()
            meta = response.json()
            if not isinstance(meta, dict) or meta.get("remote_host") or meta.get("remote_model"):
                raise PreviewError("无法确认这是本地模型。已在截屏前停止。")
            capabilities = meta.get("capabilities")
            if not isinstance(capabilities, list) or "vision" not in capabilities:
                raise PreviewError("这个模型没有声明视觉能力。请换用支持图片的本机模型。")
    except (httpx.HTTPError, ValueError, TypeError) as exc:
        raise PreviewError("无法验证本机 Ollama 模型。请检查 127.0.0.1:11434 和模型名称。尚未截屏。") from exc


class Trace:
    """Observe command lines and client acknowledgements. Keep no images or accessibility values."""

    def __init__(self, ws):
        self.ws = ws
        self.lines = {}
        self.steps = []
        self.size = None
        self.elements = None
        self.verified = False

    def __getattr__(self, name):
        return getattr(self.ws, name)

    async def send(self, message):
        if isinstance(message, str):
            event = json.loads(message)
            if event["type"] == "session.created":
                self.verified = bool(event["data"].get("owner_proof"))
            if event["type"] == "computer.commands":
                for cmd in event["data"]["cmds"]:
                    if cmd["mode"] != "dry-run":
                        raise PreviewError("拒绝执行非预演模式的指令。")
                    self.lines[cmd["cmd_id"]] = cmd["line"]
        await self.ws.send(message)

    async def __aiter__(self):
        async for message in self.ws:
            if isinstance(message, str):
                event = json.loads(message)
                data = event["data"]
                if event["type"] == "media.frame.meta":
                    self.size = (data["width"], data["height"])
                if event["type"] == "ax.elements" and "elements" in data:
                    self.elements = len(data["elements"])
                if event["type"] == "computer.command.results":
                    for result in data["results"]:
                        line = self.lines.pop(result["cmd_id"])
                        observed = result.get("observed") or {}
                        self.steps.append((line, result["ok"], observed.get("planned", [])))
            yield message


def show_result(trace, app, model):
    if not trace or not trace.verified or not trace.size or trace.lines or not trace.steps:
        raise PreviewError("未收到完整的窗口画面或动作回执，无法确认本次预演。")
    if not all(ok for _, ok, _ in trace.steps):
        raise PreviewError("有指令被客户端拒绝。未对应用执行操作。")
    w, h = trace.size
    source = app or "模拟桌面"
    details = f"  ·  {trace.elements} 个可见控件" if trace.elements is not None else ""
    print(f"{source}  ·  {w} × {h}{details}")
    print()
    for line, _, planned in trace.steps:
        if not model and line.startswith(("say ", "done ")):
            continue
        verb, _, args = line.partition(" ")
        label = {
            "move": "移动指针",
            "click": "点击",
            "type": "输入",
            "press": "按键",
            "scroll": "滚动",
            "say": "模型回复",
            "done": "计划摘要",
        }.get(verb, verb)
        print(f"{label}   {args}")
        if planned:
            print("    " + "  →  ".join(planned[:12]) + (" …" if len(planned) > 12 else ""))
        print()
    print("客户端已确认预演，未执行操作。")


async def run(root, request, work):
    text, app, model = request_args(request)
    client = root / "bin" / "freefall-windows.exe"
    if not client.is_file():
        raise PreviewError("未找到 Windows 客户端。请保留整个 Freefall 文件夹并解压后启动。")
    if model:
        await check_model(model)
    config = Config(
        provider="ollama:" + model if model else "fake:demo",
        decider="local",
        stt="off",
        app_notes=False,
        data_dir=work,
        key_envs={},
        base_urls={"ollama": OLLAMA + "/v1"},
    )
    if model and config.base_url("ollama") != OLLAMA + "/v1":
        raise PreviewError("仅支持本机 Ollama 默认地址。")
    token = secrets.token_hex(32)
    hub = Hub(config, owner_token=token)
    trace = None

    async def session(ws):
        nonlocal trace
        current = Trace(ws)
        await hub.websocket(current)
        if current.verified:
            trace = current

    # A dedicated ephemeral port and temporary profile prevent sharing a session
    # or a consent record with an existing installation.
    async with serve(session, "127.0.0.1", 0, max_size=8 << 20, origins=[None], logger=ws_logger()) as server:
        url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/v1/session"
        env = {
            "SYSTEMROOT": os.environ["SYSTEMROOT"],
            "USERPROFILE": work,
            "FREEFALL_OWNER_TOKEN": token,
            "FREEFALL_OWNER_BRAIN": url,
        }
        scope = ["--private", app, "--yes"] if app else ["--fake"]
        timeout = 120 if model else 15
        proc = await asyncio.create_subprocess_exec(
            str(client),
            "--brain",
            url,
            "--mode",
            "dry-run",
            *scope,
            "--seconds",
            str(timeout),
            "--text",
            text,
            env=env,
            cwd=work,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout + 15)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
    if b"stopped: Esc" in out:
        raise PreviewError("已停止本次预演。")
    if proc.returncode:
        # Window discovery errors may contain a list of unrelated window titles.
        if b"no visible window" in err:
            raise PreviewError("找不到该应用的可见窗口。请先打开窗口，确认没有最小化，并核对进程名。")
        if b"0x80070005" in err.lower():
            raise PreviewError("Windows 拒绝了截屏检查 (0x80070005)。请从已登录的桌面启动，或切换到模拟桌面。")
        if b"capture:" in err or b"uia:" in err:
            raise PreviewError("无法读取指定应用。请检查窗口可见性和当前会话的屏幕捕获权限。")
        if b"timed out" in err:
            raise PreviewError("预演超时。请检查模型运行状态。")
        raise PreviewError(f"客户端退出，状态码 {proc.returncode}。请检查指令、模型及窗口状态。")
    show_result(trace, app, model)


def main():
    for key in list(os.environ):
        if key.upper().startswith("FREEFALL_"):
            del os.environ[key]
    request = {"scope": "fake", "task": DEMO}
    if sys.argv[1:] in (["--ui"], ["--ui", "--watch"]):
        request = json.loads(sys.stdin.buffer.readline().decode("utf-8-sig"))
    elif sys.argv[1:]:
        raise PreviewError("无参数启动只运行离线演示。")
    with tempfile.TemporaryDirectory(prefix="FreefallPreview-") as work:
        asyncio.run(start(Path(__file__).resolve().parent, request, work))


async def start(root, request, work):
    if "--watch" in sys.argv:
        loop, job = asyncio.get_running_loop(), asyncio.current_task()

        def watch_window():
            # The launcher's Stop button or exit closes the pipe. Don't leave
            # the capture client running while the planner waits on a model.
            try:
                os.read(sys.stdin.fileno(), 1)
            except OSError:
                pass
            if not loop.is_closed():
                loop.call_soon_threadsafe(job.cancel)

        threading.Thread(target=watch_window, daemon=True).start()
    try:
        await run(root, request, work)
    finally:
        await aclose_all()


if __name__ == "__main__":
    try:
        main()
    except asyncio.CancelledError:
        sys.exit(1)
    except PreviewError as exc:
        print(exc)
        sys.exit(1)
    except TimeoutError:
        print("客户端未按时响应，已停止预演。")
        sys.exit(1)
    except Exception as exc:
        print(f"预演失败（{type(exc).__name__}）。请确认已完整解压文件夹。")
        sys.exit(1)
