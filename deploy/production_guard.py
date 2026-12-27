"""Fail closed before touching persistent storage on the shared production VPS."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

DATA = Path("/home/mrh123/data/Project-2")
PORT = "8000"
APP = "/mrh-pdf-hub-app-1"


def check_environment(env):
    if env.get("MRH_DATA_DIR") != str(DATA):
        raise ValueError("PDF Hub must use its dedicated Project-2 storage")
    if env.get("MRH_PROXY_PORT") != PORT:
        raise ValueError("PDF Hub must use loopback port 8000")


def overlaps(source):
    if not source or not os.path.isabs(source):
        return False
    # Check both the literal path and its resolved location.
    return any(
        p == DATA or p in DATA.parents or DATA in p.parents
        for p in (Path(os.path.normpath(source)), Path(os.path.realpath(source)))
    )


def check_containers(containers, verify_running=False):
    found = False
    for container in containers:
        name = container.get("Name")
        mounts = container.get("Mounts", [])
        if name != APP:
            if any(overlaps(mount.get("Source")) for mount in mounts):
                raise ValueError("Another container has a mount overlapping Project-2")
            continue
        found = True
        labels = container.get("Config", {}).get("Labels") or {}
        if (
            labels.get("com.docker.compose.project") != "mrh-pdf-hub"
            or labels.get("com.docker.compose.service") != "app"
            or container.get("Config", {}).get("User") != "10001:10001"
        ):
            raise ValueError("Unexpected PDF Hub container identity or runtime user")
        if len(mounts) != 1:
            raise ValueError("PDF Hub must have exactly one persistent mount")
        mount = mounts[0]
        if (
            mount.get("Type") != "bind"
            or mount.get("Source") != str(DATA)
            or mount.get("Destination") != "/data/mrh"
            or mount.get("RW") is not True
        ):
            raise ValueError("Existing PDF Hub storage mapping is not Project-2")
        if verify_running:
            bindings = container.get("HostConfig", {}).get("PortBindings")
            if bindings != {"8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": PORT}]}:
                raise ValueError("PDF Hub loopback port mapping is incorrect")
            state = container.get("State", {})
            if state.get("Status") != "running" or state.get("Health", {}).get("Status") != "healthy":
                raise ValueError("PDF Hub is not healthy")
    if verify_running and not found:
        raise ValueError("PDF Hub container missing after deployment")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-running", action="store_true")
    args = parser.parse_args()
    try:
        check_environment(os.environ)
        if not DATA.is_dir() or DATA.resolve() != DATA:
            raise ValueError("Project-2 must exist as a real, non-aliased directory")
        ids = subprocess.check_output(["docker", "ps", "-aq", "--no-trunc"], text=True).split()
        containers = json.loads(subprocess.check_output(
            ["docker", "inspect", "--type", "container", *ids], text=True
        )) if ids else []
        check_containers(containers, args.verify_running)
    except (OSError, subprocess.CalledProcessError, ValueError) as exc:
        # Do not log Docker inspect output (it may contain environment secrets).
        if isinstance(exc, (OSError, subprocess.CalledProcessError, json.JSONDecodeError)):
            print("::error::Unable to verify production storage safely", file=sys.stderr)
        else:
            print("::error::" + str(exc), file=sys.stderr)
        return 1
    print("Verified dedicated Project-2 storage and fixed loopback endpoint")
    return 0


if __name__ == "__main__":
    sys.exit(main())
