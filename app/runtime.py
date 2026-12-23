"""Run the single production process with bounded in-process workers."""

import subprocess
import sys

import uvicorn


def main():
    subprocess.run(
        [sys.executable, "-m", "app.bootstrap", "--deploy"],
        check=True,
    )
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=8000,
        workers=1,
        limit_concurrency=12,
        no_access_log=True,
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
