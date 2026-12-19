"""Measure only PDF Hub containers, including peak use and kernel OOM counters."""

import json
import subprocess
import sys
import time
from pathlib import Path

MIB = 1024**2


def memory_usage(membership, root=Path("/sys/fs/cgroup")):
    # Ubuntu 20.04 may use the legacy memory controller, including in hybrid mode.
    groups = [line.split(":", 2) for line in membership.splitlines()]
    for _, controllers, relative in groups:
        if "memory" in controllers.split(","):
            folder = root / "memory" / relative.lstrip("/")
            events = dict(
                line.split()
                for line in (folder / "memory.oom_control").read_text().splitlines()
            )
            if int(events["under_oom"]) or int(events["oom_kill"]):
                raise RuntimeError("Kernel memory limit exceeded")
            return int(
                (folder / "memory.usage_in_bytes").read_text()
            ), folder / "memory.max_usage_in_bytes"
    for group, _, relative in groups:
        if group == "0":
            folder = root / relative.lstrip("/")
            events = dict(
                line.split()
                for line in (folder / "memory.events").read_text().splitlines()
            )
            if int(events["oom"]) or int(events["oom_kill"]):
                raise RuntimeError("Kernel memory limit exceeded")
            return int((folder / "memory.current").read_text()), folder / "memory.peak"
    raise RuntimeError("Missing container memory controller")


def sample(invoke, require_ready=True, compact=False):
    expected = {"api", "worker", "housekeeping", "backup", "redis", "proxy", "engine"}
    if compact:
        expected -= {"worker", "housekeeping"}
    ids = invoke("ps", "-q", *sorted(expected), capture=True).stdout.split()
    if len(ids) != len(expected):
        raise RuntimeError("Missing PDF Hub runtime container")
    template = (
        '{{index .Config.Labels "com.docker.compose.service"}} '
        "{{.State.Pid}} {{.RestartCount}} {{.State.OOMKilled}} {{.HostConfig.Memory}} "
        "{{if .State.Health}}{{.State.Health.Status}}{{else}}running{{end}}"
    )
    rows = subprocess.check_output(
        ["docker", "inspect", "-f", template, *ids], text=True
    )
    usage = {}
    for row in rows.splitlines():
        name, pid, restarts, killed, limit, status = row.split()
        if name not in expected or restarts != "0" or killed != "false" or pid == "0":
            raise RuntimeError("Container missing, restarted or killed: " + name)
        if status == "unhealthy" or (require_ready and status == "starting"):
            raise RuntimeError("Health probe failed: " + name)
        current, peak = memory_usage(Path(f"/proc/{pid}/cgroup").read_text())
        usage[name] = {
            "current": round(current / MIB, 1),
            "peak": round(int(peak.read_text()) / MIB, 1) if peak.exists() else None,
            "cap": int(limit) // MIB,
        }
    if set(usage) != expected:
        raise RuntimeError("Unexpected PDF Hub container set")
    print("PDF Hub memory (MiB):", json.dumps(usage, sort_keys=True), flush=True)
    return sorted(ids)


def main():
    def invoke(*parts, capture=False):
        return subprocess.run(
            [*sys.argv[1:], *parts], check=True, capture_output=capture, text=True
        )

    verify_stability(invoke)


def verify_stability(invoke):
    # Cold image reads and the smoke process can briefly affect the rolling PSI.
    # Restart the observation window on a spike. Never accept sustained pressure.
    baseline = sample(invoke, compact=True)
    stable = 0
    for _ in range(9):
        time.sleep(20)
        from deploy.preflight import pressure_high, read_memory

        memory, pressure = read_memory()
        print("Available MiB:", memory["MemAvailable"], "PSI avg10:", pressure, flush=True)
        if memory["MemAvailable"] < 64:
            raise RuntimeError("Insufficient host headroom during activation")
        stable = 0 if pressure_high(pressure) else stable + 1
        if sample(invoke, compact=True) != baseline:
            raise RuntimeError("PDF Hub containers changed during stability check")
        invoke(
            "exec",
            "-T",
            "proxy",
            "wget",
            "-qO",
            "/dev/null",
            "http://127.0.0.1:8080/health/ready",
        )
        if stable == 3:
            return
    raise RuntimeError("Sustained host memory pressure during activation")


if __name__ == "__main__":
    main()
