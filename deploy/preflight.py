"""Read-only production admission checks. Only fixed setting names reach the log."""

import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

from deploy.production_config import validate

ROOT = Path("/home/mrh123/apps/mrh-pdf-hub")
SOURCE = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024
HOST_RESERVE = 96


def budget(services):
    # Migrations complete before the application starts. Budget the entire engine
    # limit plus the working sets of all other concurrent services, including backup.
    active = {k: v for k, v in services.items() if k != "migrate"}
    resident = 0
    hard = 0
    spill = 0
    for name, service in active.items():
        limit = int(service["mem_limit"])
        reserved = int(service["mem_reservation"])
        combined = int(service["memswap_limit"])
        if not 0 < reserved <= limit <= combined:
            raise ValueError("Invalid memory limits for " + name)
        resident += limit if name == "engine" else reserved
        hard += limit
        spill += combined - limit
    return resident // MIB + HOST_RESERVE, hard // MIB + HOST_RESERVE, spill // MIB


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


def capacity_errors(services, memory, stalls):
    minimum, full, spill = budget(services)
    # Swap is burst insurance only. A swap-poor machine must fit the hard caps.
    required = minimum if memory["SwapFree"] >= spill + full - minimum else full
    available = memory["MemAvailable"]
    print(
        f"RAM available {available}/{memory['MemTotal']} MiB, required {required} MiB "
        f"including {HOST_RESERVE} MiB headroom. Swap free {memory['SwapFree']}/{memory['SwapTotal']} MiB."
    )
    errors = []
    if available < required:
        errors.append(f"Physical RAM shortfall: {required - available} MiB")
    if stalls.get("some", 0) >= 5 or stalls.get("full", 0) >= 1:
        errors.append("Host under memory pressure (10-second PSI threshold exceeded)")
    return errors


def render(env_file):
    # Ask Compose to parse its own dotenv syntax. Preserve blank values solely for
    # diagnostics so all missing keys can be reported in one pass.
    source = (SOURCE / "compose.yaml").read_text(encoding="utf-8")
    blankable = re.sub(r"\$\{(\w+):\?[^}]*\}", r"${\1:-}", source)
    keys = set(re.findall(r"\$\{(\w+)", source))
    clean = {
        k: v
        for k, v in os.environ.items()
        if (k not in keys or k.startswith("MRH_DEPLOY_"))
        and not k.startswith("COMPOSE_")
    }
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
    return json.loads(result.stdout)


def check_origin_port():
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
            "127.0.0.1:18746->8080/tcp" in rows.strip().split(", ")
            and rows.strip().count("->") == 1
        ):
            return []
    except (OSError, subprocess.CalledProcessError):
        return ["Could not check existing PDF Hub proxy bindings"]
    try:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 18746))
    except OSError as exc:
        return [f"Cannot bind PDF Hub at 127.0.0.1:18746 (errno {exc.errno})"]
    print("PDF Hub loopback port 18746 is available.")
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
    errors = capacity_errors(config["services"], *read_memory())
    try:
        validate(config, SOURCE)
    except ValueError as exc:
        errors.append(str(exc))
    errors.extend(docker_errors())
    errors.extend(check_origin_port())
    for problem in errors:
        print("::error::" + problem, flush=True)
    return int(bool(errors))


if __name__ == "__main__":
    sys.exit(main())
