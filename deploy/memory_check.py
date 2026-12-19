"""Measure only PDF Hub containers, including peak use and kernel OOM counters."""

import json
import subprocess
import sys
import time
from pathlib import Path

MIB = 1024**2


def sample(invoke, include_tunnel=True):
    expected = {"api", "worker", "housekeeping", "backup", "redis", "proxy", "engine"}
    if include_tunnel:
        expected.add("tunnel")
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
        if status == "unhealthy" or (include_tunnel and status == "starting"):
            raise RuntimeError("Health probe failed: " + name)
        relative = next(
            line[3:]
            for line in Path(f"/proc/{pid}/cgroup").read_text().splitlines()
            if line.startswith("0::")
        )
        folder = Path("/sys/fs/cgroup") / relative.lstrip("/")
        events = dict(
            line.split() for line in (folder / "memory.events").read_text().splitlines()
        )
        if int(events["oom"]) or int(events["oom_kill"]):
            raise RuntimeError("Kernel memory limit exceeded: " + name)
        current = int((folder / "memory.current").read_text())
        peak = folder / "memory.peak"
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

    baseline = sample(invoke)
    for _ in range(3):
        time.sleep(20)
        if sample(invoke) != baseline:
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


if __name__ == "__main__":
    main()
