"""Offline archive safety checks. Live round-trip coverage lives in test_backup."""

import gzip
import json
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from app import atlas_archive


def test_retention_preserves_legacy_and_last_good_archives(monkeypatch, tmp_path):
    monkeypatch.setattr(atlas_archive, "settings", lambda: ("fixture", "documents"))
    legacy = tmp_path / "mongo-legacy.archive.gz"
    legacy.write_bytes(b"previous installation")
    corrupt = False

    def fixture_tool(command, uri, *args):
        archive = Path(
            next(
                arg.removeprefix("--archive=")
                for arg in args
                if arg.startswith("--archive=")
            )
        )
        if command == "mongodump":
            assert args[args.index("--db") + 1] == "documents"
            archive.write_bytes(b"incomplete" if corrupt else gzip.compress(b"fixture"))
        else:
            assert "--dryRun" in args and "--nsInclude=documents.*" in args

    monkeypatch.setattr(atlas_archive, "tool", fixture_tool)
    archives = [atlas_archive.dump(tmp_path) for _ in range(4)]
    assert sorted(tmp_path.glob("atlas-*.archive.gz")) == archives[1:]
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    for archive in archives[1:]:
        assert before[archive.name + ".sha256"].decode().split()[
            0
        ] == atlas_archive.checksum(archive)
    corrupt = True
    with pytest.raises(gzip.BadGzipFile):
        atlas_archive.dump(tmp_path)
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    assert legacy.read_bytes() == b"previous installation"


def test_archive_tool_keeps_credentials_out_of_process_arguments(monkeypatch):
    secret = "fixture-only-sensitive-value"
    configs = []

    def capture(argv, **kwargs):
        assert all(secret not in arg for arg in argv)
        config = Path(argv[argv.index("--config") + 1])
        assert json.loads(config.read_text()) == {"uri": secret}
        configs.append(config)
        return CompletedProcess(argv, 1)

    monkeypatch.setattr(atlas_archive.subprocess, "run", capture)
    with pytest.raises(RuntimeError) as error:
        atlas_archive.tool("mongodump", secret)
    assert secret not in str(error.value)
    assert configs and not configs[0].exists()


def test_restore_refuses_production_and_corrupt_archives(monkeypatch, tmp_path):
    archive = tmp_path / "fixture.archive.gz"
    monkeypatch.setattr(atlas_archive, "settings", lambda: ("fixture", "documents"))
    monkeypatch.setattr(
        atlas_archive,
        "connect",
        lambda _: pytest.fail("Unexpected database connection"),
    )
    with pytest.raises(ValueError, match="separately named"):
        atlas_archive.restore(archive, "documents")
    monkeypatch.setattr(
        atlas_archive, "settings", lambda: ("fixture", "mrh_restore_check")
    )
    archive.write_bytes(b"damaged fixture")
    Path(str(archive) + ".sha256").write_text("wrong-checksum")
    with pytest.raises(ValueError, match="checksum mismatch"):
        atlas_archive.restore(archive, "documents")
