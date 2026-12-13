import gzip
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path


def binary(name):
    return shutil.which(name) or next(
        iter(Path(".private/test-binaries").glob("**/" + name + ".exe")), None
    )


def test_compressed_replica_dump_and_isolated_restore(database, tmp_path, client, user):
    workflow = client.post(
        "/api/workflows",
        json={"name": "Recovery fixture", "nodes": [{"tool": "rotate-pdf"}]},
    )
    assert workflow.status_code == 200
    workflow_id = database.workflows.find_one(
        {"owner": user["_id"], "name": "Recovery fixture"}
    )["_id"]
    from deploy.atlas_sandbox import sandbox

    tools = [binary(name) for name in ("mongodump", "mongorestore")]
    assert all(tools), "MongoDB Database Tools are required."
    backups = tmp_path / "backups"
    backups.mkdir()
    env = dict(
        os.environ,
        BACKUP_DIR=str(backups),
        PATH=str(Path(tools[0]).resolve().parent) + os.pathsep + os.environ["PATH"],
    )
    command = [sys.executable, "-m", "app.atlas_archive", "once"]
    for _ in range(4):
        subprocess.run(command, check=True, env=env, timeout=120)
    good = sorted(backups.glob("atlas-*.archive.gz"))
    assert len(good) == 3
    for candidate in good:
        checksum = Path(str(candidate) + ".sha256").read_text().split()[0]
        assert hashlib.sha256(candidate.read_bytes()).hexdigest() == checksum
    failed = subprocess.run(
        command,
        check=False,
        env={**env, "MONGO_URI": "invalid-uri"},
        capture_output=True,
        timeout=30,
    )
    assert failed.returncode != 0
    assert sorted(backups.glob("atlas-*.archive.gz")) == good
    assert not list(backups.glob(".dump-*"))
    archive = good[-1]
    with gzip.open(archive) as f:
        assert f.read()
    initial = hashlib.sha256(archive.read_bytes()).hexdigest()
    with sandbox("suite_restore") as (target, restored):
        subprocess.run(
            [
                sys.executable,
                "-m",
                "app.atlas_archive",
                "restore",
                "--archive",
                str(archive),
                "--source",
                database.name,
            ],
            env={**env, "MONGO_URI": target},
            check=True,
            timeout=120,
        )
        assert restored.users.find_one({"_id": user["_id"]}) == database.users.find_one(
            {"_id": user["_id"]}
        )
        assert restored.workflows.find_one(
            {"_id": workflow_id}
        ) == database.workflows.find_one({"_id": workflow_id})
        assert restored.tools.count_documents({}) == 44
        assert restored.settings.find_one(
            {"_id": "site"}
        ) == database.settings.find_one({"_id": "site"})
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == initial
