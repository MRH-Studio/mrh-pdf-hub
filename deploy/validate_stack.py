"""Validate the real Compose stack on an isolated Linux Docker host."""

import argparse
import base64
import http.cookiejar
import io
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from contextlib import ExitStack
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = "/home/mrh123/data/Project-2"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config-only",
        action="store_true",
        help="Validate the resolved configuration without running containers.",
    )
    parser.add_argument("--compose", help="Path to a standalone Compose executable.")
    args = parser.parse_args()
    if not args.config_only and (os.name != "posix" or os.geteuid() != 0):
        parser.error(
            "The runtime check requires a disposable Linux Docker host and root to prepare temporary bind mounts."
        )
    sys.path.insert(0, str(ROOT))
    project = "mrh-check-" + secrets.token_hex(6)
    with ExitStack() as resources:
        temporary = resources.enter_context(tempfile.TemporaryDirectory(prefix=project))
        if args.config_only:
            uri = "mongodb+srv://fixture:fixture@config.mongodb.net/mrh_ci"
        else:
            from deploy.atlas_sandbox import sandbox

            uri, database = resources.enter_context(sandbox("stack"))
        scratch = Path(temporary).resolve()
        data = scratch / "data"
        compose = scratch / "compose.yaml"
        compose.write_text(
            (ROOT / "compose.yaml").read_text("utf-8").replace(DATA, data.as_posix()).replace("mrh-pdf-hub:local", f"mrh-ci:{project}"),
            "utf-8",
        )
        overlay = scratch / "loopback.yaml"
        overlay.write_text(
            'services:\n  proxy:\n    ports: ["127.0.0.1::8080"]\n', "utf-8"
        )
        env_file = scratch / ".env"
        env_file.touch(mode=0o600)
        env = dict(
            os.environ,
            PUBLIC_ORIGIN="http://127.0.0.1",
            DATA_KEY=base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(),
        )
        env["MONGO_URI"] = uri
        env["REDIS_PASSWORD"] = secrets.token_hex(24)
        for name in (
            "OWNER_EMAIL",
            "SMTP_USER",
            "SMTP_PASSWORD",
            "NVIDIA_API_KEY",
            "ADMIN_EMAILS",
            "COMPOSE_PROFILES",
        ):
            env.pop(name, None)
        for name in list(env):
            if name.startswith('MRH_DEPLOY_'):
                env.pop(name)
        command = ([args.compose] if args.compose else ["docker", "compose"]) + [
            "--project-directory",
            str(ROOT),
            "--env-file",
            str(env_file),
            "-p",
            project,
            "-f",
            str(compose),
            "-f",
            str(ROOT / "compose.low-memory.yaml"),
            "-f",
            str(overlay),
        ]

        def invoke(*parts, capture=False):
            return subprocess.run(
                [*command, *parts],
                env=env,
                check=True,
                text=True,
                capture_output=capture,
            )

        production = subprocess.run(
            [*command[:-2], "-f", str(ROOT / "compose.compact.yaml"), "-f", str(ROOT / "compose.production.yaml"), "--profile", "production", "config", "--format", "json"],
            env=env, check=True, text=True, capture_output=True,
        )
        from deploy.production_config import validate_ports

        validate_ports(json.loads(production.stdout)["services"])
        cfg = json.loads(
            invoke(
                "--profile", "production", "config", "--format", "json", capture=True
            ).stdout
        )
        services = cfg["services"]
        assert not any(
            services[s].get("ports")
            for s in services if s != "proxy"
        )
        bindings = services["proxy"]["ports"]
        assert len(bindings) == 1 and bindings[0]["host_ip"] == "127.0.0.1"
        assert bindings[0]["target"] == 8080
        assert (
            services["engine"]["network_mode"] == "none"
            and services["engine"]["read_only"]
        )
        assert services["engine"]["tmpfs"] == ["/tmp:size=96m,mode=1777"]
        for service in services.values():
            assert 0 < int(service["mem_reservation"]) <= int(service["mem_limit"]) <= int(service["memswap_limit"])
        for name in ("worker", "engine"):
            assert services[name]["environment"]["MRH_WORKER_SLOTS"] == "1"
        assert float(services["engine"]["cpus"]) > 0 and int(services["engine"]["pids_limit"]) > 0
        for name in ("worker", "housekeeping", "engine", "api", "redis"):
            assert services[name]["healthcheck"]["test"]
        assert cfg["name"] == project and cfg["networks"]["private"]["internal"]
        assert all(DATA not in str(s.get("volumes", [])) for s in services.values())
        print(
            "Compose profiles, mounts, network isolation and scratch configuration validated.",
            flush=True,
        )
        if args.config_only:
            return
        from pypdf import PdfReader, PdfWriter

        prepare = scratch / "prepare.sh"
        source = (ROOT / "deploy/prepare.sh").read_text()
        if source.splitlines().count("root=" + DATA) != 1:
            raise RuntimeError("Cannot redirect storage preparation to the disposable data tree.")
        prepare.write_text(
            source.replace("root=" + DATA, 'root="$1"')
        )
        subprocess.run(["bash", str(prepare), str(data)], check=True)
        branding = (ROOT / "web/assets/toolkit.png").read_bytes()
        logo = data / "Branding/brand.png"
        logo.write_bytes(branding)
        logo.chmod(0o444)
        try:
            invoke("up", "--build", "--wait", "--wait-timeout", "240")
            def proxy_origin():
                address = invoke("port", "proxy", "8080", capture=True).stdout.strip()
                print("Current proxy listener", address, flush=True)
                return "http://" + address

            origin = proxy_origin()
            browser = urllib.request.build_opener(
                urllib.request.ProxyHandler({}),
                urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            )

            def get(path):
                with browser.open(origin + path, timeout=10) as response:
                    return response.read()

            def wait_ready():
                deadline = time.monotonic() + 90
                while time.monotonic() < deadline:
                    try:
                        if json.loads(get("/health/ready"))["status"] == "ready":
                            return
                    except (OSError, urllib.error.URLError):
                        pass
                    time.sleep(1)
                raise RuntimeError(
                    "The proxy did not serve a ready API within 90 seconds."
                )

            wait_ready()
            assert get("/assets/brand.png") == branding
            assert json.loads(get("/api/session"))["tier"] == "guest"
            pdf = io.BytesIO()
            writer = PdfWriter()
            writer.add_blank_page(width=200, height=200)
            writer.write(pdf)
            boundary = secrets.token_hex(24)
            parts = [
                b'Content-Disposition: form-data; name="tool"\r\n\r\nrotate-pdf',
                b'Content-Disposition: form-data; name="files"; filename="sample.pdf"\r\nContent-Type: application/pdf\r\n\r\n'
                + pdf.getvalue(),
            ]
            marker = b"--" + boundary.encode()
            body = (
                b"".join(marker + b"\r\n" + part + b"\r\n" for part in parts)
                + marker
                + b"--\r\n"
            )
            request = urllib.request.Request(
                origin + "/api/jobs",
                data=body,
                headers={
                    "Content-Type": "multipart/form-data; boundary=" + boundary,
                    "X-MRH-Request": "1",
                },
            )
            invoke("stop", "worker")
            with browser.open(request, timeout=15) as response:
                job_id = json.load(response)["id"]
            invoke(
                "exec", "-T", "api", "python", "-c",
                "import sys; from app.store import queue; "
                "sys.exit(sys.argv[1].encode() not in queue.lrange('pdf:guest', 0, -1))",
                job_id,
            )
            invoke("start", "worker")
            path = "/api/jobs/" + job_id
            for _ in range(120):
                status = json.loads(get(path))
                if status["state"] in ("done", "failed", "cancelled"):
                    break
                time.sleep(1)
            assert status["state"] == "done", status.get("message")
            original = get(path + "/download")
            assert PdfReader(io.BytesIO(original)).pages[0].rotation == 90
            # Run the same smoke probe inside the constrained API container.
            with (ROOT / "deploy/public_smoke.py").open("rb") as smoke:
                subprocess.run(
                    [*command, "exec", "-T", "-e", "PUBLIC_ORIGIN=http://127.0.0.1:8000",
                     "api", "python", "-"], stdin=smoke, env=env, check=True, timeout=210,
                )
            from deploy.memory_check import sample

            sample(invoke, require_ready=False)
            invoke("stop", "backup")
            invoke("run", "--rm", "--no-deps", "backup", "once")
            archive = max((data / "Backups/MongoDB").glob("atlas-*.archive.gz"))
            target, restored = resources.enter_context(sandbox("stack_restore"))
            env["MONGO_URI"] = target
            try:
                invoke("run", "--rm", "--no-deps", "backup", "restore", "--archive", "/backups/" + archive.name,
                       "--source", database.name)
                assert restored.jobs.find_one({"_id": job_id})["state"] == "done"
            finally:
                env["MONGO_URI"] = uri
            invoke(
                "up",
                "-d",
                "--no-deps",
                "--force-recreate",
                "--wait",
                "redis",
                "api",
                "worker",
                "engine",
            )
            # Exercise backend DNS refresh with the proxy still running.
            wait_ready()
            invoke("restart", "proxy")
            origin = proxy_origin()
            wait_ready()
            assert original == get(path + "/download")
            assert get("/assets/brand.png") == branding
            assert (data / "Logs/Application/api.log").stat().st_size > 0
            assert (data / "Logs/Workers/documents.log").stat().st_size > 0
            stranger = urllib.request.build_opener(
                urllib.request.ProxyHandler({}),
                urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
            )
            with stranger.open(origin + "/api/session", timeout=10) as response:
                assert json.load(response)["tier"] == "guest"
            try:
                with stranger.open(origin + path + "/download", timeout=10):
                    raise AssertionError("A second guest downloaded a private result")
            except urllib.error.HTTPError as denied:
                assert denied.code == 404
            # Repeat the public job with the production worker topology and hard caps.
            invoke("stop", "worker", "housekeeping")
            command.extend(["-f", str(ROOT / "compose.compact.yaml")])
            invoke("up", "--no-build", "--wait", "--wait-timeout", "300")
            origin = proxy_origin()
            wait_ready()
            assert original == get(path + "/download")
            from deploy.public_smoke import verify_pdf

            result_id = verify_pdf(origin)
            assert database.jobs.find_one({"_id": result_id})["state"] == "done"
            sample(invoke, compact=True)
            print("Compact deployment verified through the loopback proxy.", flush=True)
            print(
                "Redis, isolated worker, persistence after recreation, backup and isolated restore passed."
            )
        except BaseException:
            # Do not dump inspect/config/environment or upload credential-bearing logs.
            for args_log in (("ps", "--all"), ("logs", "--no-color", "--tail", "60",
                                             "proxy","api","worker","engine","redis","migrate","backup")):
                output = subprocess.run([*command,*args_log], env=env, capture_output=True, text=True, check=False)
                safe = re.sub(r"mongodb(?:\+srv)?://\S+", "[REDACTED URI]", output.stdout+output.stderr)
                for key in ("MONGO_URI","REDIS_PASSWORD","DATA_KEY","ATLAS_TEST_URI"):
                    if env.get(key):
                        safe = safe.replace(env[key], "[REDACTED]")
                print(safe, file=sys.stderr)
            raise
        finally:
            invoke("--profile", "dedicated", "down", "--remove-orphans")
            subprocess.run(
                ["docker", "image", "rm", f"mrh-ci:{project}"],
                check=False,
            )


if __name__ == "__main__":
    main()
