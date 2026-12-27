"""Regression tests for isolated PDF Hub production deployment."""
import unittest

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


if __name__ == "__main__":
    unittest.main()
