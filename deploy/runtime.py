"""Resolve deployment inputs in memory. Never rewrite the operator's dotenv file."""

import json
import os
import re
import sys
from urllib.parse import urlsplit

from app.atlas import deployment_uri, settings

KEYS = (
    "MONGO_URI",
    "PUBLIC_ORIGIN",
    "ADMIN_EMAILS",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "OWNER_EMAIL",
    "NVIDIA_API_KEY",
)


def normalize(key, value):
    value = value.strip().lstrip("\ufeff").strip()
    if key in ("PUBLIC_ORIGIN", "MONGO_URI") and value.startswith("{"):
        try:
            record = json.loads(value)
            value = record[key]
            if not isinstance(value, str):
                raise TypeError
        except (ValueError, KeyError, TypeError):
            raise SystemExit("Expected a single value for " + key) from None
    # Accept a copied single dotenv assignment or its quoted value.
    for _ in range(2):
        if len(value) > 1 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1].strip()
        if key in ("MONGO_URI", "PUBLIC_ORIGIN"):
            value = value.strip(chr(96)).strip()
        label = "(?:MONGO_URI|MONGODB_URI)" if key == "MONGO_URI" else key
        value = re.sub(
            r"^(?:export\s+)?" + label + r"\s*[:=]\s*", "", value, count=1, flags=re.IGNORECASE
        )
    if any(ord(c) < 32 for c in value):
        raise SystemExit("Unexpected multiline setting " + key)
    if key == "MONGO_URI":
        try:
            return deployment_uri(value)
        except ValueError as error:
            raise SystemExit("MONGO_URI rejected: " + str(error)) from None
    if key == "PUBLIC_ORIGIN":
        if re.fullmatch(r"[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?::443)?/?", value):
            value = "https://" + value
        try:
            parts = urlsplit(value)
            if (
                parts.scheme == "https"
                and parts.hostname
                and parts.port in (None, 443)
                and parts.username is None
                and parts.path in ("", "/")
                and not any(c in value for c in "?#\\")
                and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", parts.hostname)
            ):
                value = "https://" + parts.hostname
        except ValueError:
            pass
    return value


def overrides(source):
    if (
        source.get("GITHUB_ACTIONS") == "true"
        and source.get("RUNNER_NAME") == "Public-server-1"
        and not source.get("MRH_DEPLOY_MONGO_URI")
    ):
        raise SystemExit("Production requires the current GitHub MONGO_URI secret.")
    selected = {}
    for key in KEYS:
        raw = source.get("MRH_DEPLOY_" + key)
        if raw:
            selected[key] = normalize(key, raw)
            if not selected[key]:
                raise SystemExit("Empty deployment setting " + key)
    return selected


def verify_target(env):
    try:
        _, name = settings(env.get("MONGO_URI", ""))
    except ValueError:
        raise SystemExit(
            "Atlas SRV validation failed before connecting. Check the deployment source, URI scheme, credentials, TLS and options."
        ) from None
    if name != "mrh_pdf_hub":
        raise SystemExit("Refusing a database other than mrh_pdf_hub.")
    owners = [e.strip() for e in env.get("ADMIN_EMAILS", "").split(",") if e.strip()]
    if not owners or not all(
        re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", e) for e in owners
    ):
        raise SystemExit("Invalid administrator email allowlist.")


def verify_render(config, selected):
    for name in ("api", "migrate", "backup"):
        env = config["services"][name]["environment"]
        for key, value in selected.items():
            if name == "backup" and key != "MONGO_URI":
                continue
            if env.get(key) != value:
                raise SystemExit(f"Compose changed {key} for {name}. Stopping.")
    print("Effective settings from Actions:", ", ".join(sorted(selected)) or "none")
    print(
        "Effective settings from VPS:",
        ", ".join(sorted(set(KEYS) - set(selected))) or "none",
    )


if __name__ == "__main__":
    # Pass settings by environment only. Do not write them to GITHUB_ENV or argv.
    env = dict(os.environ)
    for key in KEYS:
        env.pop(key, None)
    env.update(overrides(env))
    os.execvpe("bash", ["bash", "deploy/rollout.sh", sys.argv[1]], env)
