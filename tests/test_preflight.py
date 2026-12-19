"""Admission regressions for a swap-heavy shared VPS."""

import json
import subprocess

import pytest

from deploy import preflight
from deploy.production_config import SERVICES, validate


def services():
    reservations = {
        "engine": (240, 320, 512),
        "api": (80, 144, 192),
        "redis": (16, 32, 32),
        "backup": (64, 112, 176),
        "tunnel": (48, 64, 96),
        "proxy": (16, 24, 24),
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
    return output


def test_swap_cannot_replace_working_ram():
    host = {"MemAvailable": 231, "MemTotal": 952, "SwapFree": 18227, "SwapTotal": 19456}
    assert preflight.capacity_errors(services(), host, {}) == [
        "Physical RAM shortfall: 537 MiB"
    ]
    host["MemAvailable"] = 768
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
    monkeypatch.setenv("MONGO_URI", "unrelated-host-setting")

    def compose(command, **options):
        assert "MONGO_URI" not in options["env"]
        assert "${MONGO_URI:-}" in options["input"]
        return subprocess.CompletedProcess(command, 0, json.dumps(config))

    monkeypatch.setattr(subprocess, "run", compose)
    with pytest.raises(ValueError) as caught:
        validate(preflight.render(tmp_path / ".env"), preflight.SOURCE)
    detail = str(caught.value)
    assert "MONGO_URI" in detail and "TUNNEL_TOKEN" in detail
    assert "private-fixture" not in detail and "SMTP_PASSWORD" not in detail
