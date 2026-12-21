"""Read-only production admission checks. Only fixed setting names reach the log."""

import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

from deploy.production_config import validate
from deploy.runtime import KEYS, backend_port, overrides, verify_render, verify_target

ROOT = Path("/home/mrh123/apps/mrh-pdf-hub")
SOURCE = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024
HOST_RESERVE = 80


def budget(services):
    # Use the full resident cgroup limits. The migration runs before the API.
    active = {k: v for k, v in services.items() if k != "migrate"}
    hard = 0
    spill = 0
    for name, service in active.items():
        limit = int(service["mem_limit"])
        reserved = int(service["mem_reservation"])
        combined = int(service["memswap_limit"])
        if not 0 < reserved <= limit <= combined:
            raise ValueError("Invalid memory limits for " + name)
        hard += limit
        spill += combined - limit
    # Redis and engine can already be running during the one-shot migration.
    startup = sum(int(services[k]["mem_limit"]) for k in ("migrate", "engine", "redis"))
    spill += int(services["migrate"]["memswap_limit"]) - int(
        services["migrate"]["mem_limit"]
    )
    return max(hard, startup) // MIB + HOST_RESERVE, spill // MIB


def read_memory():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemAvailable", "MemTotal", "SwapFree", "SwapTotal"):
            values[key] = int(value.split()[0]) // 1024
    pressure = Path("/proc/pressure/memory")
    stalls = {}
    if pressure.exists():
        for line in pressure.read_text().splitlines():
            kind, average, *_ = line.split()
            stalls[kind] = float(average.split("=")[1])
    return values, stalls


def pressure_high(stalls):
    return stalls.get("some", 0) >= 5 or stalls.get("full", 0) >= 1


def capacity_errors(services, memory, stalls, stage=False):
    required, spill = budget(services)
    if stage:
        # Import and the standalone, capped database task run without the stack.
        required, spill = HOST_RESERVE + 112, 64
    available = memory["MemAvailable"]
    print(
        f"RAM available {available}/{memory['MemTotal']} MiB, required {required} MiB "
        f"including {HOST_RESERVE} MiB headroom. Swap free {memory['SwapFree']}/{memory['SwapTotal']} MiB."
    )
    errors = []
    if available < required:
        errors.append(f"Physical RAM shortfall: {required - available} MiB")
    if memory["SwapFree"] < spill + 256:
        errors.append("Insufficient free swap for bounded bursts and host headroom")
    if pressure_high(stalls):
        errors.append("Host under memory pressure (10-second PSI threshold exceeded)")
    return errors


def admit(services, stage=False, attempts=30):
    # Runner startup and image extraction can cause a short PSI spike. Require
    # two consecutive healthy samples and never admit sustained pressure.
    good = 0
    for i in range(attempts):
        memory, stalls = read_memory()
        errors = capacity_errors(services, memory, stalls, stage)
        if i == 0 or i == attempts - 1:
            print("Memory PSI avg10:", stalls, flush=True)
        good = 0 if errors else good + 1
        if good >= 2:
            return []
        if i + 1 < attempts:
            time.sleep(10)
    return errors or ["Host capacity has not stabilized"]


def render(env_file):
    # Ask Compose to parse its own dotenv syntax. Preserve blank values solely for
    # diagnostics so all missing keys can be reported in one pass.
    source = (SOURCE / "compose.yaml").read_text(encoding="utf-8")
    blankable = re.sub(r"\$\{(\w+):\?[^}]*\}", r"${\1:-}", source)
    keys = set(re.findall(r"\$\{(\w+)", source))
    clean = {
        k: v
        for k, v in os.environ.items()
        if k not in keys and not k.startswith(("COMPOSE_", "MRH_DEPLOY_"))
    }
    selected = overrides(os.environ)
    clean.update(selected)
    clean["MRH_PROXY_PORT"] = str(backend_port(os.environ))
    result = subprocess.run(
        [
            "docker",
            "compose",
            "--project-directory",
            str(SOURCE),
            "--env-file",
            str(env_file),
            "-p",
            "mrh-pdf-hub",
            "-f",
            "-",
            "-f",
            str(SOURCE / "compose.low-memory.yaml"),
            "-f",
            str(SOURCE / "compose.compact.yaml"),
            "-f",
            str(SOURCE / "compose.production.yaml"),
            "--profile",
            "production",
            "config",
            "--format",
            "json",
        ],
        input=blankable,
        text=True,
        capture_output=True,
        env=clean,
        check=False,
    )
    if result.returncode:
        raise SystemExit(
            "Compose could not parse the production configuration. Check .env syntax and Compose support for !override."
        )
    config = json.loads(result.stdout)
    verify_render(config, selected)
    return config


def check_origin_port(port=18746):
    # A previous PDF Hub proxy may already own this exact loopback binding.
    try:
        rows = subprocess.check_output(
            [
                "docker",
                "ps",
                "--filter",
                "label=com.docker.compose.project=mrh-pdf-hub",
                "--filter",
                "label=com.docker.compose.service=proxy",
                "--format",
                "{{.Ports}}",
            ],
            text=True,
        )
        if (
            f"127.0.0.1:{port}->8080/tcp" in rows.strip().split(", ")
            and rows.strip().count("->") == 1
        ):
            return []
    except (OSError, subprocess.CalledProcessError):
        return ["Could not check existing PDF Hub proxy bindings"]
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    except OSError as exc:
        return [f"Cannot bind PDF Hub at 127.0.0.1:{port} (errno {exc.errno})"]
    print(f"PDF Hub loopback port {port} is available.")
    return []


def docker_errors():
    errors = []
    try:
        info = json.loads(
            subprocess.check_output(["docker", "info", "--format", "{{json .}}"])
        )
    except (OSError, subprocess.CalledProcessError, ValueError):
        return ["Unable to verify Docker memory and storage capabilities"]
    if str(info.get("CgroupVersion")) not in ("1", "2"):
        errors.append("Docker memory controller version unknown")
    if not info.get("MemoryLimit") or not info.get("SwapLimit"):
        errors.append("Docker memory and swap enforcement unavailable")
    if info["NCPU"] < 2 or info["Architecture"] not in ("amd64", "x86_64"):
        errors.append("Require two Linux x86-64 CPUs")
    for path in (ROOT, Path(info["DockerRootDir"])):
        try:
            disk = os.statvfs(path)
        except OSError:
            errors.append(
                "Cannot verify free space on the release or Docker filesystem"
            )
            break
        if disk.f_bavail * disk.f_frsize < 8 * 1024**3:
            errors.append("Require 8 GiB free on release and Docker filesystems")
            break
    return errors


def initialize(env):
    sha = os.environ.get("GITHUB_SHA", "")
    if not re.fullmatch("[0-9a-f]{40}", sha):
        raise SystemExit("Verified image SHA required.")
    # No VPS mount, no production service restart, no storage credentials on argv.
    cmd = [
        "docker",
        "run",
        "--rm",
        "--pull",
        "never",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--memory",
        "80m",
        "--memory-swap",
        "144m",
        "--cpus",
        "0.3",
        "--pids-limit",
        "48",
        "-e",
        "MONGO_URI",
        "-e",
        "ADMIN_EMAILS",
        "-e",
        "MALLOC_ARENA_MAX=2",
        "mrh-pdf-hub:" + sha,
        "python",
        "-m",
        "app.bootstrap",
    ]
    child = {
        k: v
        for k, v in os.environ.items()
        if k not in KEYS and not k.startswith("MRH_DEPLOY_") and k != "GH_TOKEN"
    }
    child.update({k: env[k] for k in ("MONGO_URI", "ADMIN_EMAILS")})
    result = subprocess.run(cmd, env=child, check=False)
    if result.returncode:
        raise SystemExit(
            "Atlas initialization did not verify. Application activation blocked."
        )


def main():
    env_file = ROOT / ".env"
    if (
        env_file.resolve() != env_file
        or not env_file.is_file()
        or env_file.stat().st_mode & 0o777 not in (0o400, 0o600)
    ):
        raise SystemExit(
            "A private production .env with mode 0400 or 0600 is required."
        )
    config = render(env_file)
    stage = sys.argv[1:] in (["--stage"], ["--initialize"])
    services = config["services"]
    env = services["api"]["environment"]
    verify_target(env)
    errors = docker_errors()
    if not stage:
        try:
            validate(config, SOURCE)
        except ValueError as exc:
            errors.append(str(exc))
        errors.extend(check_origin_port(backend_port(os.environ)))
    if not errors:
        # The 1 GiB runner can take several minutes to settle after an image
        # import. Keep both healthy samples and the same admission thresholds.
        attempts = 90 if os.getenv("GITHUB_JOB") == "production" else 30
        errors.extend(admit(services, stage, attempts=attempts))
    if not errors and sys.argv[1:] == ["--initialize"]:
        initialize(env)
    for problem in errors:
        print("::error::" + problem, flush=True)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
