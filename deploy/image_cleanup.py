"""Remove only verified, unused PDF Hub tags. Never remove a container or volume."""

import re
import subprocess
import sys
from pathlib import Path

# Exact tag and ID pairs from the two unsuccessful pre-unification deployments.
LEGACY = {
    "0b02fbb16e67df0e89c2f1ef468f8eaa89f55302": (
        "0d3e93bca661",
        "425f8c35f83a",
        "6309bba815ff",
        "16dfe6428f19",
        "90bfa6c88483",
    ),
    "b2037331de472bc463fa87aa7ba3dd85901af986": (
        "4c9d3277bdc8",
        "5840b34d188c",
        "8c95c86ee956",
        "8a5f764a992b",
        "f2cbf9350fb3",
    ),
}
TARGETS = ("server", "backup", "engine", "redis-service", "proxy-service")


def legacy_tags():
    for commit, ids in LEGACY.items():
        for role, identity in zip(TARGETS, ids):
            yield f"mrh-pdf-hub-{commit}:{role}", identity
            if commit.startswith("b2037331de47"):
                yield f"mrh-pdf-hub-{role}:b2037331de47.jMLX46Ci", identity


def docker(*args):
    return subprocess.check_output(
        ["docker", *args], text=True, stderr=subprocess.DEVNULL
    ).strip()


def unused(tag, prefix):
    try:
        identity = docker("image", "inspect", "--format", "{{.Id}}", tag)
        return (
            re.fullmatch("sha256:[0-9a-f]{64}", identity)
            and identity.startswith("sha256:" + prefix)
            and not docker("ps", "-aq", "--filter", "ancestor=" + identity)
        )
    except subprocess.CalledProcessError:
        return False


def remove(tag):
    # A concurrent container reference also blocks Docker's normal, non-force removal.
    docker("image", "rm", "--no-prune", tag)


def cleanup(history):
    keep = set()
    active = history / "active.yml"
    if active.is_symlink():
        installed = active.resolve(strict=True).parent
        previous = installed / "previous-source"
        protected = [installed]
        if previous.exists():
            protected.append(Path(previous.read_text().strip()).resolve(strict=True))
        for directory in protected:
            if directory.parent != history:
                raise ValueError("Unexpected rollback directory")
            revision = (directory / "revision").read_text().strip()
            if not re.fullmatch("[0-9a-f]{40}", revision):
                raise ValueError("Unknown rollback revision")
            keep.add(revision)
    elif active.exists():
        raise ValueError("Unexpected active pointer")
    removed = 0
    for tag, prefix in legacy_tags():
        if unused(tag, prefix):
            remove(tag)
            removed += 1
    # Never touch operator tags. Only our own revision-labelled releases qualify.
    for tag in docker(
        "image", "ls", "mrh-pdf-hub", "--format", "{{.Repository}}:{{.Tag}}"
    ).splitlines():
        match = re.fullmatch("mrh-pdf-hub:([0-9a-f]{40})", tag)
        if match and match[1] not in keep:
            rev = docker(
                "image",
                "inspect",
                "--format",
                '{{index .Config.Labels "org.opencontainers.image.revision"}}',
                tag,
            )
            if rev == match[1] and unused(tag, ""):
                remove(tag)
                removed += 1
    print(f"Removed {removed} unused PDF Hub image tags.", flush=True)


if __name__ == "__main__":
    cleanup(Path(sys.argv[1]))
