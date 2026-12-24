import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import psutil


def stop_native_tree(proc):
    """Clean up native descendants while preserving the runner's outer process group."""
    if os.name == "nt":
        stop_windows_tree(proc)
        return
    try:
        children = psutil.Process(proc.pid).children(recursive=True)
    except psutil.NoSuchProcess:
        children = []
    for child in reversed(children):
        try:
            child.kill()
        except psutil.NoSuchProcess:
            pass
    proc.kill()
    proc.wait()
    psutil.wait_procs(children, timeout=2)


def stop_windows_tree(proc):
    """Stop the job launcher and the native programs it started."""
    try:
        subprocess.run(
            [str(Path(os.environ["SystemRoot"]) / "System32" / "taskkill.exe"),
             "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True, check=False, timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()


def execute_bounded(payload):
    timeout = min(900, max(5, int(payload["timeout"])))
    root = Path(os.environ.get("DATA_ROOT", ".private")).resolve()
    directory = (root / "pdfs" / Path(payload["base"]).relative_to("PDF")).resolve()
    if not directory.is_relative_to(root / "pdfs"):
        raise ValueError("Invalid job directory.")
    limit = payload["limits"]["aggregate_mb"] * 1000000
    deadline = time.monotonic() + timeout
    proc = subprocess.Popen(
        [sys.executable, "-m", "app.runner"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=None,
        start_new_session=os.name == "posix",
    )
    raw = json.dumps(payload).encode()
    try:
        while True:
            try:
                out, _ = proc.communicate(raw, timeout=0.75)
                return json.loads(out)
            except subprocess.TimeoutExpired:
                raw = None
            if (directory / "cancel").exists():
                return {"error": "Cancelled."}
            if time.monotonic() >= deadline:
                return {"error": "Document processing timed out."}
            used = 0
            for sub in ("Temporary", "Processed"):
                for file in (directory / sub).rglob("*"):
                    try:
                        if file.is_file():
                            used += file.stat().st_size
                    except FileNotFoundError:
                        pass
            if used > limit:
                return {
                    "error": "Working files exceeded this plan’s job storage budget."
                }
    finally:
        if proc.poll() is None:
            if os.name == "posix":
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
            else:
                stop_windows_tree(proc)
