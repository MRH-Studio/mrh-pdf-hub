import gzip
import hashlib
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest
from pymongo import MongoClient
from pymongo.errors import PyMongoError


def binary(name):
    return shutil.which(name) or next(
        iter(Path(".private/test-binaries").glob("**/" + name + ".exe")), None
    )


def test_compressed_replica_dump_and_isolated_restore(database, tmp_path, client, user):
    workflow = client.post("/api/workflows", json={"name": "Recovery fixture", "nodes": [{"tool": "rotate-pdf"}]})
    assert workflow.status_code == 200
    workflow_id = database.workflows.find_one({"owner": user["_id"], "name": "Recovery fixture"})["_id"]
    dump, restore, mongod = map(binary, ("mongodump", "mongorestore", "mongod"))
    if not (dump and restore and mongod):
        pytest.skip("Requires MongoDB Database Tools and mongod.")
    bash = Path("C:/Program Files/Git/bin/bash.exe") if os.name == "nt" else shutil.which("bash")
    assert bash, "Install Bash to exercise the deployed backup script."
    backups = tmp_path / "backups"
    backups.mkdir()
    env = dict(os.environ, BACKUP_DIR=backups.as_posix(), BACKUP_MONGO_URI=os.environ["MONGO_URI"],
               PATH=str(Path(dump).resolve().parent) + os.pathsep + os.environ["PATH"])
    command = [str(bash), "deploy/backup.sh", "--once"]
    for _ in range(4):
        saved = subprocess.run(command, check=False, env=env, capture_output=True, text=True, timeout=90)
        assert saved.returncode == 0, saved.stderr
    good = sorted(backups.glob("mongo-*.archive.gz"))
    assert len(good) == 3
    for candidate in good:
        checksum = Path(str(candidate) + ".sha256").read_text().split()[0]
        assert hashlib.sha256(candidate.read_bytes()).hexdigest() == checksum
    failed = subprocess.run(command, check=False, env={**env, "BACKUP_MONGO_URI": "invalid-uri"}, capture_output=True, timeout=30)
    assert failed.returncode != 0
    assert sorted(backups.glob("mongo-*.archive.gz")) == good
    assert not list(backups.glob(".dump-*"))
    archive = good[-1]
    with gzip.open(archive) as f:
        assert f.read()
    initial = hashlib.sha256(archive.read_bytes()).hexdigest()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    target = tmp_path / "restore"
    target.mkdir()
    with (tmp_path / "restore.log").open("wb") as logs:
        proc = subprocess.Popen(
            [
                str(mongod),
                "--dbpath",
                str(target),
                "--port",
                str(port),
                "--bind_ip",
                "127.0.0.1",
                "--wiredTigerCacheSizeGB",
                "0.25",
            ],
            stdout=logs,
            stderr=subprocess.STDOUT,
        )
        client = MongoClient(
            f"mongodb://127.0.0.1:{port}", serverSelectionTimeoutMS=600, tz_aware=True
        )
        try:
            for _ in range(50):
                try:
                    client.admin.command("ping")
                    break
                except PyMongoError:
                    time.sleep(0.25)
            subprocess.run(
                [
                    str(restore),
                    "--uri",
                    f"mongodb://127.0.0.1:{port}",
                    "--archive=" + str(archive),
                    "--oplogReplay",
                    "--gzip",
                    "--stopOnError",
                ],
                check=True,
                capture_output=True,
                timeout=90,
            )
            restored = client["mrh_pdf_hub"]
            assert restored.users.find_one({"_id":user["_id"]}) == database.users.find_one({"_id":user["_id"]})
            assert restored.workflows.find_one({"_id":workflow_id}) == database.workflows.find_one({"_id":workflow_id})
            assert restored.tools.count_documents({}) == 44
            assert restored.settings.find_one(
                {"_id": "site"}
            ) == database.settings.find_one({"_id": "site"})
            assert hashlib.sha256(archive.read_bytes()).hexdigest() == initial
        finally:
            client.close()
            proc.terminate()
            proc.wait(timeout=30)
