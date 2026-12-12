"""Start the server: this machine only, or every interface once local network access is on (ADR 0024)."""

from __future__ import annotations

import os
import sys

import uvicorn

from .lan import SETTING_KEY
from .routes.lan import LISTENING_ENV
from .sqlite_store import SqliteStore

DEFAULT_PORT = 8766


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    lan = SqliteStore().get().get(SETTING_KEY) == "1"
    os.environ[LISTENING_ENV] = "1" if lan else "0"
    if lan:
        print("區域網路連線已開啟：同網路的裝置輸入配對碼後可以使用。", file=sys.stderr)
    uvicorn.run(
        "backend.app.main:create_default_app", factory=True, host="0.0.0.0" if lan else "127.0.0.1", port=port
    )


if __name__ == "__main__":
    main()
