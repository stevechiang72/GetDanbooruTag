"""Start the standalone edition (ADR 0015): the offline server on this machine, shown in its own window.

PyInstaller freezes this file into DanbooruTagExplorer.exe; ``build_standalone.cmd`` bundles the built
frontend as ``frontend_dist`` and the seed database as ``seed``. It also runs unfrozen for testing:
``.venv\\Scripts\\python.exe standalone\\launcher.py`` (after ``npm run build`` and building the seed).
"""

from __future__ import annotations

import logging
import os
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import uvicorn  # noqa: E402

from backend.app.standalone import (  # noqa: E402
    DATABASE_NAME,
    create_standalone_app,
    prepare_database,
    standalone_data_dir,
)

TITLE = "Danbooru Tag Explorer（離線版）"
# The full app's port, so the ComfyUI node's default address works; another free port when it is taken.
PREFERRED_PORT = 8766


def resource_dir() -> Path:
    """Bundled files: PyInstaller's folder when frozen, else the build outputs in the repository."""
    bundle = getattr(sys, "_MEIPASS", None)
    return Path(bundle) if bundle else ROOT / "build" / "standalone"


def frontend_dir() -> Path:
    bundled = resource_dir() / "frontend_dist"
    return bundled if bundled.exists() else ROOT / "frontend" / "dist"


def pick_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind(("127.0.0.1", PREFERRED_PORT))
            return PREFERRED_PORT
        except OSError:
            probe.bind(("127.0.0.1", 0))
            return int(probe.getsockname()[1])


def start_server(app: object, port: int) -> tuple[uvicorn.Server, threading.Thread]:
    # Concrete loop/http choices and no logging config: a windowed exe has no console to write to.
    # No access log: it would keep every search the user typed in the log file.
    config = uvicorn.Config(
        app, host="127.0.0.1", port=port, loop="asyncio", http="h11", ws="none", log_config=None, access_log=False
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="server", daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("The local server did not start")
        time.sleep(0.05)
    return server, thread


def show_window(url: str, data_dir: Path) -> None:
    """A WebView2 window; without it, the default browser and a small window that ends the program."""
    try:
        import webview

        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window(TITLE, url, width=1440, height=900, min_size=(960, 600))
        # Not private: the UI keeps its choices (pick mode, Prompt options) in localStorage.
        webview.start(private_mode=False, storage_path=str(data_dir / "webview"))
    except Exception as error:
        # Only the type name, never the message (as everywhere in the app).
        logging.warning("The WebView2 window could not be shown (%s); using the browser instead", type(error).__name__)
        import tkinter
        import webbrowser

        webbrowser.open(url)
        root = tkinter.Tk()
        root.title(TITLE)
        tkinter.Label(root, text=f"已在瀏覽器開啟 {url}\n關閉這個視窗就會結束程式。", padx=24, pady=18).pack()
        root.mainloop()


def main() -> None:
    data_dir = standalone_data_dir()
    if sys.stdout is None or sys.stderr is None:
        # A windowed exe has no standard streams; anything printed goes to the log instead.
        log = open(data_dir / "standalone.log", "a", encoding="utf-8")  # noqa: SIM115
        sys.stdout = sys.stdout or log
        sys.stderr = sys.stderr or log
    logging.basicConfig(
        filename=data_dir / "standalone.log", level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    database = prepare_database(data_dir, resource_dir() / "seed" / DATABASE_NAME)
    app = create_standalone_app(database, frontend_dir())
    port = pick_port()
    server, thread = start_server(app, port)
    logging.info("Serving on 127.0.0.1:%s with %s", port, database)
    try:
        show_window(f"http://127.0.0.1:{port}/", data_dir)
    finally:
        server.should_exit = True
        thread.join(timeout=5)
    os._exit(0)


if __name__ == "__main__":
    main()
