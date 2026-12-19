"""Scoped Atlas logical archives. Credentials reach Database Tools through a private file."""

import argparse
import gzip
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from pymongo.errors import PyMongoError

from .atlas import connect, settings


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def tool(command, uri, *args):
    if os.getenv("MRH_LOW_MEMORY") == "1":
        if command == "mongodump":
            args = (*args, "--numParallelCollections=1")
        elif command == "mongorestore":
            args = (*args, "--numParallelCollections=1", "--numInsertionWorkersPerCollection=1")
    with tempfile.TemporaryDirectory() as scratch:
        config = Path(scratch, "tools.json")
        with config.open("x", encoding="utf-8") as out:
            config.chmod(0o600)
            json.dump({"uri": uri}, out)
        result = subprocess.run(
            [command, "--config", str(config), *args],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if result.returncode:
            raise RuntimeError(
                f"{command} failed with exit status {result.returncode}. Check Atlas access and tools."
            )


def dump(folder):
    uri, database = settings()
    folder.mkdir(parents=True, exist_ok=True)
    previous = list(folder.glob("atlas-*.archive.gz"))
    required = 256 * 1024**2 + 2 * max((p.stat().st_size for p in previous), default=0)
    if shutil.disk_usage(folder).free < required:
        raise RuntimeError("Insufficient backup space.")
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    archive = folder / f"atlas-{stamp}-{secrets.token_hex(3)}.archive.gz"
    with tempfile.TemporaryDirectory(dir=folder, prefix=".dump-") as tmp:
        staged = Path(tmp, "archive")
        tool(
            "mongodump",
            uri,
            "--db",
            database,
            "--gzip",
            "--archive=" + str(staged),
            "--excludeCollection=mrh_test_lease",
        )
        with gzip.open(staged) as stream:
            if not stream.read(1):
                raise ValueError("Empty archive.")
            while stream.read(1024**2):
                pass
        tool(
            "mongorestore",
            urlsplit(uri)._replace(path="/").geturl(),
            "--dryRun",
            "--gzip",
            "--archive=" + str(staged),
            "--nsInclude=" + database + ".*",
        )
        manifest = Path(tmp, "checksum")
        manifest.write_text(
            checksum(staged) + "  " + archive.name + "\n", encoding="ascii"
        )
        manifest.replace(Path(str(archive) + ".sha256"))
        staged.replace(archive)
    # Retain only archives verified and published by this scheduler.
    completed = sorted(
        p
        for p in folder.glob("atlas-*.archive.gz")
        if Path(str(p) + ".sha256").is_file()
    )
    for old in completed[:-3]:
        old.unlink(missing_ok=True)
        Path(str(old) + ".sha256").unlink(missing_ok=True)
    print("Completed", archive.name, flush=True)
    return archive


def restore(archive, source):
    uri, target = settings()
    if (
        not re.fullmatch(r"[a-zA-Z0-9_-]{1,63}", source)
        or source == target
        or not re.fullmatch(
            r"mrh_restore_[a-z0-9_]+|mrh_ci(?:_[a-z0-9]{1,16})?_(?:stack|suite)_restore",
            target,
        )
    ):
        raise ValueError("Select an empty, separately named recovery database.")
    if (
        checksum(archive)
        != Path(str(archive) + ".sha256").read_text("ascii").split()[0]
    ):
        raise ValueError("Archive checksum mismatch.")
    with connect(uri) as client:
        db = client[target]
        if set(db.list_collection_names()) - {"mrh_test_lease"}:
            raise ValueError("Recovery target already contains data.")
        db.create_collection("mrh_restore_guard")
        tool(
            "mongorestore",
            urlsplit(uri)._replace(path="/").geturl(),
            "--gzip",
            "--stopOnError",
            "--archive=" + str(archive),
            "--nsInclude=" + source + ".*",
            "--nsFrom=" + source + ".*",
            "--nsTo=" + target + ".*",
        )
        if (
            not db.settings.find_one({"_id": "site"})
            or db.tools.count_documents({}) != 44
        ):
            raise ValueError("Restore validation failed.")
        db.mrh_restore_guard.drop()
    print("Archive restored and validated.", flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["once", "schedule", "restore", "predeploy"])
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--source")
    args = parser.parse_args()
    os.umask(0o077)
    if args.operation == "restore" and not (args.archive and args.source):
        parser.error("Restore requires an archive and source database name.")
    while True:
        try:
            if args.operation == "restore":
                restore(args.archive, args.source)
            elif args.operation == "predeploy":
                uri, name = settings()
                if name.startswith("mrh_ci") or name in {"admin", "local", "config"}:
                    raise ValueError("Pre-deployment backup requires the production database.")
                with connect(uri) as client:
                    client.admin.command("ping")
                    if client[name].list_collection_names():
                        if client[name].settings.find_one({"_id": "site"}, {"_id": 1}) is None:
                            raise ValueError("Unrecognized database. Review the production target.")
                        dump(Path(os.environ["BACKUP_DIR"]))
                    else:
                        print("Authenticated to empty Atlas database.")
            else:
                dump(Path(os.getenv("BACKUP_DIR", "/backups")))
        except (
            ValueError,
            RuntimeError,
            OSError,
            PyMongoError,
            EOFError,
            IndexError,
        ) as exc:
            print(
                f"Atlas archive operation failed ({type(exc).__name__}).",
                file=sys.stderr,
                flush=True,
            )
            if args.operation != "schedule":
                return 1
        if args.operation != "schedule":
            return 0
        time.sleep(21600)


if __name__ == "__main__":
    sys.exit(main())
