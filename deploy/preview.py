"""Start a disposable loopback preview with a dedicated Atlas test database and document processing."""

import argparse
import io
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from cryptography.fernet import Fernet


def verify_preview(origin):
    from pypdf import PdfReader, PdfWriter

    with httpx.Client(base_url=origin, headers={"X-MRH-Request": "1"}, trust_env=False) as web:
        for _ in range(120):
            try:
                if web.get("/health/ready").status_code == 200:
                    break
            except httpx.ConnectError:
                pass
            time.sleep(0.5)
        web.get("/api/session").raise_for_status()
        writer = PdfWriter()
        writer.add_blank_page(width=240, height=320)
        source = io.BytesIO()
        writer.write(source)
        accepted = web.post("/api/jobs", data={"tool": "rotate-pdf", "options": "{}"},
                            files={"files": ("preview.pdf", source.getvalue(), "application/pdf")})
        accepted.raise_for_status()
        job = "/api/jobs/" + accepted.json()["id"]
        for _ in range(120):
            state = web.get(job).raise_for_status().json()["state"]
            if state in ("done", "cancelled", "failed"):
                break
            time.sleep(1)
        if state != "done":
            raise RuntimeError("Preview job ended in state " + state)
        pdf = PdfReader(io.BytesIO(web.get(job + "/download").raise_for_status().content))
        if len(pdf.pages) != 1 or pdf.pages[0].rotation != 90:
            raise RuntimeError("Preview returned an incorrect rotation")
        print("Loopback API, real worker and private rotated PDF verified.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--smoke", action="store_true", help="Verify a real rotation and close the preview.")
    args = parser.parse_args()
    project = Path(__file__).resolve().parent.parent
    local_tools = project / ".private" / "test-binaries"
    sys.path.insert(0, str(project))
    from deploy.atlas_sandbox import sandbox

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
                verify_preview(origin)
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
