"""Size document execution slots against the host and Linux container limits."""

import os
from pathlib import Path

import psutil


def worker_slots():
    cpu = os.cpu_count() or 1
    memory = psutil.virtual_memory().available
    cgroup = Path("/sys/fs/cgroup")
    if (cgroup / "cpu.max").is_file():
        quota, period = (cgroup / "cpu.max").read_text().split()
        if quota != "max":
            cpu = min(cpu, max(1, int(quota) // int(period)))
    if (cgroup / "memory.max").is_file():
        cap = (cgroup / "memory.max").read_text().strip()
        if cap != "max":
            memory = min(
                memory, int(cap) - int((cgroup / "memory.current").read_text())
            )
    ceiling = int(os.getenv("MRH_WORKER_SLOTS", "2"))
    return max(1, min(ceiling, cpu // 2, memory // (1200 * 1024**2)))
