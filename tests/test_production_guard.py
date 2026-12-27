"""Regression tests for isolated PDF Hub production deployment."""
import os
from pathlib import Path
import stat
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from deploy.check_storage import audit

from deploy.production_guard import DATA, PORT, check_containers, check_environment
from deploy.runtime import backend_port


def app():
    return {
        "Name": "/mrh-pdf-hub-app-1",
        "Config": {
            "User": "10001:10001",
            "Labels": {
                "com.docker.compose.project": "mrh-pdf-hub",
                "com.docker.compose.service": "app",
            },
        },
        "Mounts": [{
            "Type": "bind", "Source": str(DATA), "Destination": "/data/mrh", "RW": True
        }],
        "HostConfig": {"PortBindings": {
            "8000/tcp": [{"HostIp": "127.0.0.1", "HostPort": PORT}]
        }},
        "State": {"Status": "running", "Health": {"Status": "healthy"}},
    }


class ProductionGuardTests(unittest.TestCase):
    def test_fixed_production_inputs(self):
        check_environment({"MRH_DATA_DIR": str(DATA), "MRH_PROXY_PORT": PORT})
        for bad in ("Project-3", "Project-4", "Project-2/../Project-2", ""):
            with self.subTest(path=bad), self.assertRaises(ValueError):
                check_environment({"MRH_DATA_DIR": str(DATA.parent / bad), "MRH_PROXY_PORT": PORT})
        with self.assertRaises(ValueError):
            check_environment({"MRH_DATA_DIR": str(DATA), "MRH_PROXY_PORT": "18746"})

    def test_other_project_is_independent(self):
        property_app = {
            "Name": "/shubh-lakshmi-web",
            "Mounts": [{"Source": str(DATA.parent / "Project-3")}],
        }
        check_containers([app(), property_app], verify_running=True)

    def test_other_container_overlapping_project2_is_blocked(self):
        for source in ("Project-2", "Project-2/uploads", "."):
            other = {"Name": "/another-app", "Mounts": [{"Source": str(DATA.parent / source)}]}
            with self.subTest(source=source), self.assertRaisesRegex(ValueError, "overlapping"):
                check_containers([app(), other])

    def test_existing_wrong_mount_is_blocked(self):
        bad = app()
        bad["Mounts"][0]["Source"] = str(DATA.parent / "Project-3")
        with self.assertRaisesRegex(ValueError, "mapping"):
            check_containers([bad])

    def test_wrong_user_and_extra_mount_are_blocked(self):
        bad = app()
        bad["Config"]["User"] = "1001:1001"
        with self.assertRaisesRegex(ValueError, "runtime user"):
            check_containers([bad])
        bad = app()
        bad["Mounts"].append({"Source": str(DATA.parent / "Project-3")})
        with self.assertRaisesRegex(ValueError, "exactly one"):
            check_containers([bad])

    def test_final_wrong_port_and_unhealthy_app_are_blocked(self):
        bad = app()
        bad["HostConfig"]["PortBindings"]["8000/tcp"][0]["HostPort"] = "18746"
        with self.assertRaisesRegex(ValueError, "port"):
            check_containers([bad], verify_running=True)
        bad = app()
        bad["State"]["Health"]["Status"] = "starting"
        with self.assertRaisesRegex(ValueError, "healthy"):
            check_containers([bad], verify_running=True)
        with self.assertRaisesRegex(ValueError, "missing"):
            check_containers([], verify_running=True)

    def test_explicit_port_overrides_public_origin_and_legacy_default(self):
        self.assertEqual(backend_port({"MRH_PROXY_PORT": "8000", "MRH_DEPLOY_PUBLIC_ORIGIN": "https://pdf.example:18746"}), 8000)
        self.assertEqual(backend_port({"MRH_PROXY_PORT": "8000"}), 8000)
        self.assertEqual(backend_port({}), 18746)
        for bad in ("", "invalid", "4000", "65536"):
            with self.subTest(port=bad), self.assertRaisesRegex(SystemExit, "MRH_PROXY_PORT"):
                backend_port({"MRH_PROXY_PORT": bad})


class StorageAuditTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        for name in ("uploads", "images", "pdfs", "receipts", "settings/config/ipc"):
            (self.root / name).mkdir(parents=True)
        self.proof = self.root / "receipts/proof.png"
        self.proof.write_bytes(b"existing payment proof")

    def audit(self):
        with patch("deploy.check_storage.os.geteuid", return_value=10001), patch(
            "deploy.check_storage.os.getegid", return_value=10001
        ):
            audit(self.root)

    def socket_metadata(self, endpoint):
        # Exercise lstat's socket-type branch without requiring socket creation
        # privileges in a restricted test environment.
        endpoint.touch()
        real_lstat = Path.lstat

        def lstat(path):
            if path == endpoint:
                return SimpleNamespace(st_mode=stat.S_IFSOCK | 0o600)
            return real_lstat(path)

        return patch.object(Path, "lstat", lstat)

    def test_preserves_known_legacy_socket_and_receipt(self):
        endpoint = self.root / "settings/config/ipc/engine.sock"
        with self.socket_metadata(endpoint):
            self.audit()
        self.assertTrue(endpoint.exists())
        self.assertEqual(self.proof.read_bytes(), b"existing payment proof")

    def test_unexpected_socket_remains_blocked(self):
        endpoint = self.root / "settings/config/ipc/other.sock"
        with self.socket_metadata(endpoint):
            with self.assertRaisesRegex(PermissionError, "ValueError"):
                self.audit()

    def test_symlink_and_fifo_at_legacy_path_remain_blocked(self):
        endpoint = self.root / "settings/config/ipc/engine.sock"
        endpoint.symlink_to(self.proof)
        with self.assertRaisesRegex(PermissionError, "ValueError"):
            self.audit()
        endpoint.unlink()
        os.mkfifo(endpoint)
        with self.assertRaisesRegex(PermissionError, "ValueError"):
            self.audit()


if __name__ == "__main__":
    unittest.main()
