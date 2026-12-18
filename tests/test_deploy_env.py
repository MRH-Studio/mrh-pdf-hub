"""Exercise first install and key preservation without touching a real deployment."""

import os

import pytest
from cryptography.fernet import Fernet

from deploy.init_env import production_env


def test_new_install_creates_internal_keys_once(tmp_path):
    path = tmp_path / ".env"
    data = tmp_path / "storage"
    with pytest.raises(SystemExit, match="Created"):
        production_env(tmp_path, data, False)
    original = path.read_bytes()
    values = dict(line.split("=", 1) for line in original.decode().splitlines() if "=" in line)
    Fernet(values["DATA_KEY"])
    assert len(values["REDIS_PASSWORD"]) == 64
    assert values["PUBLIC_ORIGIN"] == values["MONGO_URI"] == ""
    if os.name == "posix":
        assert path.stat().st_mode & 0o777 == 0o600
        production_env(tmp_path, data, True)
        assert path.read_bytes() == original
        path.chmod(0o644)
        with pytest.raises(SystemExit, match="private file"):
            production_env(tmp_path, data, False)


def test_missing_config_with_existing_data_never_rekeys(tmp_path):
    data = tmp_path / "storage"
    with pytest.raises(SystemExit, match="Restore"):
        production_env(tmp_path, data, True)
    data.mkdir()
    (data / "Users").mkdir()
    with pytest.raises(SystemExit, match="Restore"):
        production_env(tmp_path, data, False)
    assert not (tmp_path / ".env").exists()
