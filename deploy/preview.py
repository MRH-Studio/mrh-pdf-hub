"""Start a disposable loopback preview with a dedicated Atlas test database and document processing."""

import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from cryptography.fernet import Fernet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--smoke", action="store_true", help="Verify a real rotation and close the preview.")
    args = parser.parse_args()
    project = Path(__file__).resolve().parent.parent
    local_tools = project / ".private" / "test-binaries"
    sys.path.insert(0, str(project))
    from deploy.atlas_sandbox import sandbox
    from deploy.public_smoke import verify_pdf

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", args.port))
    with sandbox("preview") as (uri, _), tempfile.TemporaryDirectory(prefix="mrh-pdf-preview-") as name:
        root = Path(name)
        env = dict(os.environ)
        # The disposable preview has no live external service configuration.
        for key in (
            "SMTP_USER",
            "SMTP_PASSWORD",
            "ADMIN_EMAILS",
            "TUNNEL_TOKEN",
            "NVIDIA_API_KEY",
            "ENGINE_SOCKET",
            "WORKER_TYPE",
            "MRH_FILE_LOGS",
        ):
            env.pop(key, None)
        origin = f"http://127.0.0.1:{args.port}"
        env.update(
            DATA_KEY=Fernet.generate_key().decode(),
            DATA_ROOT=str(root / "files"),
            MONGO_URI=uri,
            PUBLIC_ORIGIN=origin,
            REDIS_URL="redis://127.0.0.1:1/0",
            PREVIEW_QUEUE="mongo",
            MRH_WORKER_STOP_FILE=str(root / "stop-worker"),
        )
        for location in (
            local_tools / "lo" / "program",
            project
            / ".venv"
            / "Lib"
            / "site-packages"
            / "jdk4py"
            / "java-runtime"
            / "bin",
        ):
            if location.is_dir():
                env["PATH"] = str(location) + os.pathsep + env["PATH"]
        validator = next(iter(local_tools.glob("validator/bin/cli-*.jar")), None)
        if validator:
            env["VERAPDF_CLI"] = str(validator)
        children = []
        try:
            subprocess.run(
                [sys.executable, "-m", "app.migrate"],
                cwd=project,
                env=env,
                check=True,
            )
            children.append(
                subprocess.Popen(
                    [sys.executable, "-m", "app.worker"], cwd=project, env=env
                )
            )
            children.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "app.main:app",
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(args.port),
                        "--no-access-log",
                    ],
                    cwd=project,
                    env=env,
                )
            )
            print("MRH PDF Hub preview:", origin, flush=True)
            if args.smoke:
                verify_pdf(origin)
                return
            while all(child.poll() is None for child in children):
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            (root / "stop-worker").touch()
            for child in reversed(children):
                if child.poll() is None:
                    if "app.worker" in child.args:
                        try:
                            child.wait(timeout=200)
                            continue
                        except subprocess.TimeoutExpired:
                            if os.name == "nt":
                                subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True, check=False)
                                continue
                    child.terminate()
                child.wait(timeout=30)

if __name__ == "__main__":
    main()
