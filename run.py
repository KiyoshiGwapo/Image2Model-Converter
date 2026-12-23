"""Start Image3D Studio with one command: python run.py

Options are read from the environment; see .env.example. A `.env` file in
the project folder is loaded first, and real environment variables win.

`python run.py --open` also opens the browser when the server is ready. The
Windows launcher "Start Image3D Studio.bat" uses it.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.request
import webbrowser
from collections.abc import Sequence
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent
ENV_FILE = PROJECT_DIR / ".env"


def load_env(path: Path) -> bool:
    """Load variables from a .env file without overwriting existing ones.

    Returns False when the file does not exist.
    """
    if not path.is_file():
        return False
    load_dotenv(path, override=False)
    return True


def browser_url(host: str, port: int) -> str:
    """Return the address for the browser. 0.0.0.0 is no address to visit."""
    return f"http://{'127.0.0.1' if host in ('0.0.0.0', '::') else host}:{port}"


def is_running(url: str) -> bool:
    """Return True when this app, and not another program, answers at url."""
    from backend.config import APP_NAME

    # A system proxy must not get requests for this computer.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{url}/api/health", timeout=2) as response:
            answer = json.load(response)
    except (OSError, ValueError):
        return False
    return isinstance(answer, dict) and answer.get("app") == APP_NAME


def open_when_ready(url: str, timeout: float = 60, interval: float = 0.3) -> bool:
    """Wait for the server, then open the browser. False when it never answers."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if is_running(url):
            webbrowser.open(url)
            return True
        time.sleep(interval)
    return False


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start Image3D Studio.")
    parser.add_argument("--open", action="store_true", help="open the browser when ready")
    options = parser.parse_args(argv)

    # Load the file before backend.config is imported, so its settings see it.
    load_env(ENV_FILE)
    from backend.config import APP_NAME, APP_VERSION, get_settings

    settings = get_settings()
    url = browser_url(settings.host, settings.port)
    if options.open:
        if is_running(url):
            print(f"\n  {APP_NAME} is already running. Opening {url}\n")
            webbrowser.open(url)
            return 0
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()

    print(f"\n  {APP_NAME} {APP_VERSION}")
    print(f"  Open {url} in your browser")
    print("  Press Ctrl+C to stop\n")
    try:
        uvicorn.run(
            "backend.main:app",
            host=settings.host,
            port=settings.port,
            log_level=settings.log_level.lower(),
            reload=settings.reload,
        )
    except KeyboardInterrupt:
        return 0
    except OSError as error:
        print(f"\nCould not start the server: {error}", file=sys.stderr)
        print("The port may be in use. Set IMAGE3D_PORT to another port.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
