"""Tests for the one-click start: run.py --open and the Windows launcher file."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

import run
from backend.config import APP_NAME

LAUNCHER = Path(run.__file__).with_name("Start Image3D Studio.bat")


@contextmanager
def _server(answer: dict) -> Iterator[str]:
    """Serve one JSON answer on a free port and return the address."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - name set by the base class
            body = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture()
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Collect the addresses instead of opening a real browser."""
    urls: list[str] = []
    monkeypatch.setattr(run.webbrowser, "open", lambda url: urls.append(url) or True)
    return urls


def test_browser_url_uses_a_reachable_address() -> None:
    assert run.browser_url("127.0.0.1", 8000) == "http://127.0.0.1:8000"
    assert run.browser_url("0.0.0.0", 8100) == "http://127.0.0.1:8100"


def test_is_running_knows_this_app_only() -> None:
    with _server({"app": APP_NAME}) as url:
        assert run.is_running(url) is True
    assert run.is_running(url) is False
    with _server({"app": "Another program"}) as url:
        assert run.is_running(url) is False
    with _server(["not", "a", "record"]) as url:  # type: ignore[arg-type]
        assert run.is_running(url) is False


def test_browser_opens_only_after_the_server_answers(
    opened: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    answers = iter([False, False, True])
    seen_before_ready: list[int] = []

    def fake_is_running(_url: str) -> bool:
        seen_before_ready.append(len(opened))
        return next(answers)

    monkeypatch.setattr(run, "is_running", fake_is_running)
    assert run.open_when_ready("http://x", timeout=5, interval=0) is True
    assert seen_before_ready == [0, 0, 0]
    assert opened == ["http://x"]


def test_browser_stays_closed_when_the_server_never_answers(
    opened: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "is_running", lambda _url: False)
    assert run.open_when_ready("http://x", timeout=0.05, interval=0.01) is False
    assert opened == []


def test_second_start_opens_the_running_app(
    opened: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "load_env", lambda _path: False)
    monkeypatch.setattr(run, "is_running", lambda _url: True)
    monkeypatch.setattr(run.uvicorn, "run", lambda *_a, **_k: pytest.fail("started twice"))
    assert run.main(["--open"]) == 0
    assert len(opened) == 1


def test_plain_start_does_not_open_a_browser(
    opened: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[bool] = []
    monkeypatch.setattr(run, "load_env", lambda _path: False)
    monkeypatch.setattr(run.uvicorn, "run", lambda *_a, **_k: started.append(True))
    assert run.main([]) == 0
    assert started == [True]
    assert opened == []


def test_launcher_file_is_safe_for_the_command_prompt() -> None:
    data = LAUNCHER.read_bytes()
    data.decode("ascii")
    # Batch labels can fail to resolve in files without Windows line ends.
    assert data.count(b"\n") == data.count(b"\r\n") > 0
    assert b'cd /d "%~dp0"' in data
    assert b"run.py --open" in data
