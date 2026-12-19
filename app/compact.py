"""Single API process with supervised scheduler and mail threads on the shared VPS."""

import os
import threading

import uvicorn

from . import worker
from .main import app


def main():
    if not os.getenv("ENGINE_SOCKET") or os.environ.get("MRH_WORKER_SLOTS") != "1":
        raise SystemExit("Compact operation requires one slot and an isolated engine")
    stop = threading.Event()
    threads = [
        threading.Thread(target=worker.main, args=(role, stop), name=role, daemon=True)
        for role in ("worker", "housekeeping")
    ]
    app.state.background = threads
    for thread in threads:
        thread.start()
    try:
        uvicorn.run(
            app,
            host="0.0.0.0",
            port=8000,
            workers=1,
            limit_concurrency=8,
            access_log=False,
            proxy_headers=False,
        )
    finally:
        stop.set()
        for thread in threads:
            thread.join(timeout=5)


if __name__ == "__main__":
    main()
