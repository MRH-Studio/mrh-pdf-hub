"""Admission regressions for a swap-heavy shared VPS."""

import json
import subprocess

import pytest

from deploy import preflight
from deploy.memory_check import memory_usage
from deploy.production_config import SERVICES, validate


def services():
    reservations = {
        "engine": (16, 96, 512),
        "api": (64, 128, 256),
        "redis": (8, 16, 32),
        "backup": (16, 24, 176),
        "proxy": (6, 12, 24),
    }
    output = {}
    for name in SERVICES:
        reserved, cap, combined = reservations.get(name, (64, 96, 144))
        output[name] = {
            "environment": {},
            "mem_reservation": reserved * preflight.MIB,
            "mem_limit": cap * preflight.MIB,
            "memswap_limit": combined * preflight.MIB,
        }
    output["engine"]["network_mode"] = "none"
    output["proxy"]["ports"] = [
        {
            "host_ip": "127.0.0.1",
            "published": "18746",
            "target": 8080,
            "protocol": "tcp",
        }
    ]
    return output


def test_swap_cannot_replace_working_ram():
    host = {"MemAvailable": 231, "MemTotal": 952, "SwapFree": 18227, "SwapTotal": 19456}
    assert preflight.capacity_errors(services(), host, {}) == [
        "Physical RAM shortfall: 125 MiB"
    ]
    host["MemAvailable"] = 356
    assert not preflight.capacity_errors(services(), host, {})
    assert preflight.capacity_errors(services(), host, {"full": 2})
    host["SwapFree"] = 0
    assert preflight.capacity_errors(services(), host, {})


def test_configuration_reports_names_only(monkeypatch, tmp_path):
    config = {
        "name": "mrh-pdf-hub",
        "services": services(),
        "networks": {
            name: {"name": "mrh-pdf-hub_" + name}
            for name in ("private", "ingress", "outbound")
        },
    }
    config["services"]["api"]["environment"]["SMTP_PASSWORD"] = "private-fixture"
    config["services"]["api"]["volumes"] = [
        {"type": "bind", "source": "/home/mrh123/data/Project-2/PDF"}
    ]
    monkeypatch.setenv("MONGO_URI", "unrelated-host-setting")

    def compose(command, **options):
        assert "MONGO_URI" not in options["env"]
        assert "${MONGO_URI:-}" in options["input"]
        return subprocess.CompletedProcess(command, 0, json.dumps(config))

    monkeypatch.setattr(subprocess, "run", compose)
    with pytest.raises(ValueError) as caught:
        validate(preflight.render(tmp_path / ".env"), preflight.SOURCE)
    detail = str(caught.value)
    assert "MONGO_URI" in detail and "OWNER_EMAIL" in detail
    assert "private-fixture" not in detail and "SMTP_PASSWORD" not in detail


def test_legacy_and_unified_cgroup_measurements(tmp_path):
    legacy = tmp_path / "memory" / "pdf"
    legacy.mkdir(parents=True)
    (legacy / "memory.usage_in_bytes").write_text("128")
    (legacy / "memory.oom_control").write_text("under_oom 0\noom_kill 0\n")
    assert memory_usage("0::/unified\n5:memory:/pdf", tmp_path) == (
        128,
        legacy / "memory.max_usage_in_bytes",
    )
    unified = tmp_path / "unified"
    unified.mkdir()
    (unified / "memory.current").write_text("256")
    (unified / "memory.events").write_text("oom 0\noom_kill 0\n")
    assert memory_usage("0::/unified", tmp_path) == (256, unified / "memory.peak")
    (legacy / "memory.oom_control").write_text("under_oom 0\noom_kill 1\n")
    with pytest.raises(RuntimeError):
        memory_usage("5:memory:/pdf", tmp_path)
    (unified / "memory.events").write_text("oom 1\noom_kill 0\n")
    with pytest.raises(RuntimeError):
        memory_usage("0::/unified", tmp_path)


def test_private_origin_only():
    from deploy.production_config import validate_ports

    cfg = services()
    validate_ports(cfg)
    for invalid in ("0.0.0.0", "::", ""):
        cfg["proxy"]["ports"][0]["host_ip"] = invalid
        with pytest.raises(ValueError):
            validate_ports(cfg)
    cfg = services()
    cfg["api"]["ports"] = cfg["proxy"]["ports"]
    with pytest.raises(ValueError):
        validate_ports(cfg)


def test_origin_collision(monkeypatch):
    import socket

    monkeypatch.setattr(subprocess, "check_output", lambda *a, **k: "")

    def occupied(*args):
        raise OSError("occupied")

    monkeypatch.setattr(socket, "socket", occupied)
    assert preflight.check_origin_port()
    monkeypatch.setattr(
        subprocess, "check_output", lambda *a, **k: "127.0.0.1:18746->8080/tcp"
    )
    assert not preflight.check_origin_port()


def test_https_origin_allows_root_and_redacts_invalid_input():
    from deploy.production_config import validate_https

    for value in (
        "https://pdf.example",
        "https://pdf.example/",
        "https://pdf.example:443/",
    ):
        validate_https("PUBLIC_ORIGIN", value)
    validate_https("NVIDIA_BASE_URL", "https://api.example/v1")
    for value in (
        "pdf.example",
        "http://pdf.example",
        "https://pdf.example:8000",
        "https://pdf.example/path",
        "https://pdf.example/?key=x",
        "https://name@pdf.example",
        "https://pdf.example/#x",
        "https://pdf.example\n",
    ):
        with pytest.raises(ValueError, match="PUBLIC_ORIGIN") as error:
            validate_https("PUBLIC_ORIGIN", value)
        assert "pdf.example" not in str(error.value)


def test_deploy_inputs(monkeypatch, capsys):
    from deploy.runtime import overrides, verify_render, verify_target

    values = {
        "MRH_DEPLOY_MONGO_URI": ' MONGO_URI="mongodb+srv://fixture:fixture@cluster.mongodb.net/?appName=Example" ',
        "MRH_DEPLOY_PUBLIC_ORIGIN": "https://Pdf.example/",
        "MRH_DEPLOY_ADMIN_EMAILS": "owner@example.invalid",
        "MRH_DEPLOY_SMTP_PASSWORD": "secret$fixture",
        "MONGO_URI": "wrong",
    }
    selected = overrides(values)
    assert selected["PUBLIC_ORIGIN"] == "https://pdf.example"
    assert selected["MONGO_URI"].startswith("mongodb+srv://")
    assert selected["SMTP_PASSWORD"] == "secret$fixture"
    verify_target(selected)
    cfg = {"services": services()}
    for name in ("api", "migrate", "backup"):
        cfg["services"][name]["environment"].update(selected)
    verify_render(cfg, selected)
    cfg["services"]["api"]["environment"]["MONGO_URI"] = "wrong"
    with pytest.raises(SystemExit, match="Compose changed MONGO_URI"):
        verify_render(cfg, selected)
    assert "fixture" not in capsys.readouterr().out
    with pytest.raises(SystemExit):
        verify_target(
            dict(selected, MONGO_URI=selected["MONGO_URI"].replace("/?", "/mrh_ci?"))
        )


def test_compact_capacity_recovers_only_after_two_safe_samples(monkeypatch):
    host = {"MemAvailable": 370, "MemTotal": 952, "SwapFree": 19141, "SwapTotal": 20479}
    assert preflight.budget(services())[0] == 356
    assert not preflight.capacity_errors(services(), host, {})
    assert preflight.capacity_errors(services(), host, {"some": 5}, stage=True)
    monkeypatch.setattr(preflight.time, "sleep", lambda _n: None)
    samples = iter([2, 0, 1, 0, 0])
    monkeypatch.setattr(
        preflight, "read_memory", lambda: (host, {"full": next(samples)})
    )
    assert preflight.admit(services(), attempts=3)
    assert not preflight.admit(services(), attempts=2)


def test_public_origin_always_uses_https(monkeypatch):
    monkeypatch.setattr("deploy.runtime.ingress_host", lambda port: "localhost")
    from deploy.runtime import normalize

    for value in (
        "http://pdf.example",
        "https://pdf.example/",
        "Pdf.Example",
        "PUBLIC_ORIGIN='http://pdf.example:80/'",
        "//pdf.example:443/",
        "[PDF](https://pdf.example)",
        "https//pdf.example",
    ):
        assert normalize("PUBLIC_ORIGIN", value) == "https://pdf.example"
    for value in (
        "http://127.0.0.1:18746",
        "localhost",
        "file:///etc/passwd",
        "https://a@b.example",
        "https://pdf.example?secret=1",
        "https://pdf.example/unrelated",
        "http://10.0.0.1",
    ):
        with pytest.raises(SystemExit):
            normalize("PUBLIC_ORIGIN", value)


def test_connector_endpoint_keeps_private_port_separate(monkeypatch):
    from deploy.runtime import backend_port, overrides

    source = {"MRH_DEPLOY_PUBLIC_ORIGIN": "http://pdf.example:18746"}
    assert overrides(source)["PUBLIC_ORIGIN"] == "https://pdf.example"
    source["MRH_DEPLOY_PUBLIC_ORIGIN"] = "http://127.0.0.1:18747"
    monkeypatch.setattr("deploy.runtime.ingress_host", lambda port: "mrh.example")
    assert backend_port(source) == 18747
    assert overrides(source)["PUBLIC_ORIGIN"] == "https://mrh.example"
    source["MRH_DEPLOY_PUBLIC_HOSTNAME"] = "public.example"
    assert overrides(source)["PUBLIC_ORIGIN"] == "https://public.example"
    source["MRH_DEPLOY_PUBLIC_ORIGIN"] = "http://localhost:4000"
    with pytest.raises(SystemExit):
        backend_port(source)


def test_image_retention_only_exact_unreferenced_tags(monkeypatch, tmp_path):
    from deploy import image_cleanup as cleanup

    current, previous, failed = ("a" * 40, "b" * 40, "c" * 40)
    for name in (current, previous):
        release = tmp_path / name
        release.mkdir()
        (release / "revision").write_text(name)
        (release / "images.yml").touch()
    (tmp_path / current / "previous-source").write_text(str(tmp_path / previous))
    if not hasattr(tmp_path, "symlink_to"):
        pytest.skip("Needs symbolic links")
    try:
        (tmp_path / "active.yml").symlink_to(tmp_path / current / "images.yml")
    except OSError:
        pytest.skip("Windows symlinks require developer mode")
    tags = dict(cleanup.legacy_tags())
    assert len(tags) == 15
    legacy, busy = list(tags)[:2]
    removed = []

    def fake(*args):
        if args[:2] == ("image", "ls"):
            return "\n".join(
                ["mrh-pdf-hub:" + t for t in (current, previous, failed, "local")]
                + ["portfolio-app:latest"]
            )
        if args[0] == "ps":
            return "container" if tags[busy] in args[-1] else ""
        if args[0:2] == ("image", "rm"):
            assert args[2] == "--no-prune"
            removed.append(args[-1])
            return ""
        if "revision" in args[3]:
            return args[-1].split(":")[1]
        return "sha256:" + (
            tags.get(args[-1], "") if args[-1] in (legacy, busy) else ""
        ).ljust(64, "0")

    monkeypatch.setattr(cleanup, "docker", fake)
    cleanup.cleanup(tmp_path)
    assert removed == [legacy, "mrh-pdf-hub:" + failed]


@pytest.mark.parametrize(
    ("pressure", "passes"),
    [([0, 0, 2, 0, 0, 0], True), ([2, 0, 0] * 3, False)],
)
def test_activation_needs_three_consecutive_safe_intervals(monkeypatch, pressure, passes):
    from deploy import memory_check

    readings = iter(pressure)
    monkeypatch.setattr(memory_check.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(memory_check, "sample", lambda *a, **kw: ["unchanged"])
    monkeypatch.setattr(
        preflight, "read_memory", lambda: ({"MemAvailable": 150}, {"full": next(readings)})
    )
    if passes:
        memory_check.verify_stability(lambda *args: None)
    else:
        with pytest.raises(RuntimeError, match="pressure"):
            memory_check.verify_stability(lambda *args: None)
    assert not list(readings)


@pytest.mark.parametrize("last", ["done", "running", "failed"])
def test_preview_allows_worker_budget_and_requires_completion(monkeypatch, last):
    from deploy import public_smoke

    clock = [0]
    monkeypatch.setattr(public_smoke.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(public_smoke.time, "sleep", lambda t: clock.__setitem__(0, clock[0] + t))

    class Web:
        def get(self, path):
            return self

        def raise_for_status(self):
            return self

        def json(self):
            return {"state": "running" if clock[0] < 170 else last}

    if last == "done":
        public_smoke.wait_for_result(Web(), "/example")
    else:
        with pytest.raises(RuntimeError, match=last):
            public_smoke.wait_for_result(Web(), "/example")
    assert 170 <= clock[0] <= 243
