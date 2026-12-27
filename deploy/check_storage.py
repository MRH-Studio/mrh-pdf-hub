"""Check the production bind mount with the candidate container's credentials."""

import os
import stat
import tempfile
from pathlib import Path


def audit(root):
    if os.geteuid() != 10001 or os.getegid() != 10001:
        raise RuntimeError("Storage check requires the application UID and GID")
    directories = files = legacy_sockets = 0
    legacy_engine_socket = root / "settings/config/ipc/engine.sock"
    failures = []
    for name in ("uploads", "images", "pdfs", "receipts", "settings"):
        base = root / name
        pending = [base]
        while pending:
            path = pending.pop()
            try:
                mode = path.lstat().st_mode
                if stat.S_ISDIR(mode):
                    directories += 1
                    if not os.access(path, os.R_OK | os.W_OK | os.X_OK):
                        raise PermissionError
                    pending.extend(path.iterdir())
                elif stat.S_ISREG(mode):
                    files += 1
                    if not os.access(path, os.R_OK):
                        raise PermissionError
                elif stat.S_ISSOCK(mode) and path == legacy_engine_socket:
                    # Older releases used this local IPC endpoint. It is not
                    # persistent user data: leave it untouched (even if stale).
                    # Never follow symlinks or accept other special file types.
                    legacy_sockets += 1
                else:
                    raise ValueError("Unexpected file type")
            except FileNotFoundError:
                if path == base:
                    failures.append(name + " (missing)")
            except (OSError, ValueError) as exc:
                failures.append(f"{name} ({type(exc).__name__})")
        # Check actual creation, writing, reading and cleanup on the mount.
        with tempfile.TemporaryDirectory(prefix=".mrh-preflight-", dir=base) as probe:
            sample = Path(probe) / "probe"
            sample.write_bytes(b"storage probe")
            if sample.read_bytes() != b"storage probe":
                raise OSError("Storage probe failed")
    if failures:
        raise PermissionError(f"{len(failures)} inaccessible entries: {sorted(set(failures))}")
    print(f"Runtime storage verified: {directories} directories, {files} readable files, "
          f"{legacy_sockets} retained legacy engine sockets")


if __name__ == "__main__":
    audit(Path("/data/mrh"))
