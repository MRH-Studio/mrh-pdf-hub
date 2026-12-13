"""Validate the real Compose stack on an isolated Linux Docker host."""

import argparse
import base64
import http.cookiejar
import io
import json
import os
import secrets
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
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
    project = "mrh-check-" + secrets.token_hex(6)
    with tempfile.TemporaryDirectory(prefix=project) as temporary:
        scratch = Path(temporary).resolve()
        data = scratch / "data"
        compose = scratch / "compose.yaml"
        compose.write_text(
            (ROOT / "compose.yaml").read_text("utf-8").replace(DATA, data.as_posix()),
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
        for name in (
            "MONGO_ROOT_PASSWORD",
            "MONGO_BACKUP_PASSWORD",
            "MONGO_APP_PASSWORD",
            "REDIS_PASSWORD",
        ):
            env[name] = secrets.token_hex(24)
        for name in (
            "OWNER_EMAIL",
            "SMTP_USER",
            "SMTP_PASSWORD",
            "NVIDIA_API_KEY",
            "CF_ACCESS_ISSUER",
            "CF_ACCESS_AUDIENCE",
            "ADMIN_EMAILS",
            "TUNNEL_TOKEN",
            "COMPOSE_PROFILES",
        ):
            env.pop(name, None)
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
            [*command[:-2], "--profile", "production", "config", "--format", "json"],
            env=env, check=True, text=True, capture_output=True,
        )
        assert not any(service.get("ports") for service in json.loads(production.stdout)["services"].values())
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
        assert services["engine"]["tmpfs"] == ["/tmp:size=512m,mode=1777"]
        for name in ("mongo", "redis", "engine", "worker", "api"):
            assert int(services[name]["mem_limit"]) > 0
        assert float(services["engine"]["cpus"]) > 0 and int(services["engine"]["pids_limit"]) > 0
        for name in ("worker", "housekeeping", "engine", "api", "redis", "mongo"):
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
            origin = (
                "http://" + invoke("port", "proxy", "8080", capture=True).stdout.strip()
            )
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
            invoke("stop", "backup")
            invoke("run", "--rm", "--no-deps", "backup", "--once")
            archive = max((data / "Backups/MongoDB").glob("mongo-*.archive.gz"))
            subprocess.run(
                ["bash", str(ROOT / "deploy/restore-check.sh"), str(archive)],
                check=True,
            )
            # The bind mounts and random proxy port need to survive the test. Keep the proxy container.
            invoke(
                "up",
                "-d",
                "--no-deps",
                "--force-recreate",
                "--wait",
                "mongo",
                "redis",
                "api",
                "worker",
                "engine",
            )
            invoke("restart", "proxy")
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
            print(
                "Redis, isolated worker, persistence after recreation, backup and isolated restore passed."
            )
        finally:
            invoke("down")


if __name__ == "__main__":
    main()
