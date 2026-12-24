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

from deploy.paths import ROOT, DATA
SOURCE = Path(__file__).resolve().parents[1]
MIB = 1024 * 1024
HOST_RESERVE = 80


def budget(services):
    hard = 0
    spill = 0
    for name, service in services.items():
        limit = int(service["mem_limit"])
        reserved = int(service["mem_reservation"])
        combined = int(service["memswap_limit"])
        if not 0 < reserved <= limit <= combined:
            raise ValueError("Invalid memory limits for " + name)
        hard += limit
        spill += combined - limit
    return hard // MIB + HOST_RESERVE, spill // MIB


def read_memory():
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemAvailable", "MemTotal", "SwapFree", "SwapTotal"):