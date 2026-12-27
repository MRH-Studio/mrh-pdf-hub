"""Resolve deployment inputs in memory. Never rewrite the operator's dotenv file."""

import json
import os
import re
import sys
from pathlib import Path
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


def normalize(key, value, *, backend=False):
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
            r"^(?:export\s+)?" + label + r"\s*[:=]\s*",
            "",
            value,
            count=1,
            flags=re.IGNORECASE,
        )
    if any(ord(c) < 32 for c in value):
        raise SystemExit("Unexpected multiline setting " + key)
    if key == "MONGO_URI":
        try:
            return deployment_uri(value)
        except ValueError as error:
            raise SystemExit("MONGO_URI rejected: " + str(error)) from None
    if key == "PUBLIC_ORIGIN":
        return secure_origin(value, backend=backend)
    return value


def ingress_host(port):
    # Only a unique, direct, hostname-to-loopback rule can identify this app.
    # Never edit existing connector configuration or log any of its contents.
    names = set()
    for parent in (
        Path("/etc/cloudflared"),
        Path("/usr/local/etc/cloudflared"),
        Path.home() / ".cloudflared",
    ):
        for filename in ("config.yml", "config.yaml"):
            try:
                path = parent / filename
                if (
                    path.is_symlink()
                    or not path.is_file()
                    or path.stat().st_size > 262144
                ):
                    continue
                content = path.read_text("utf8")
            except (OSError, UnicodeError):
                continue
            for item in re.split(r"(?m)^\s*-\s+", content)[1:]:
                host = re.search(
                    r"(?m)^\s*hostname:\s*['\"]?([a-zA-Z0-9.-]+)['\"]?\s*$", item
                )
                service = re.search(
                    r"(?m)^\s*service:\s*['\"]?http://(?:localhost|127\.0\.0\.1):(\d+)/?['\"]?\s*$",
                    item,
                )
                if (
                    host
                    and service
                    and int(service[1]) == port
                    and not re.search(r"(?m)^\s*path:", item)
                ):
                    names.add(host[1])
    if len(names) != 1:
        raise SystemExit(
            "No unique public hostname for this loopback endpoint. Set the PDF_HUB_PUBLIC_HOSTNAME repository variable."
        )
    return names.pop()


def secure_origin(value, *, backend=False):
    # The connector uses HTTP on host loopback. The externally visible origin
    # must use verified HTTPS even if the supplied hostname has an HTTP prefix.
    value = value.strip("\ufeff\u200b \t")
    link = re.fullmatch(r"\[[^\]]+\]\(([^()]+)\)", value)
    if link:
        value = link[1]
    if value.startswith("<") and value.endswith(">"):
        value = value[1:-1]
    if any(c in value for c in "?#@\\") or any(c.isspace() for c in value):
        raise SystemExit(
            "PUBLIC_ORIGIN contains credentials, a query, whitespace or a fragment."
        )
    value = re.sub(r"^(?:https?:?/{1,2}|//)", "", value, flags=re.IGNORECASE)
    try:
        url = urlsplit("https://" + value)
        host = (url.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        port = url.port
    except (ValueError, UnicodeError):
        raise SystemExit("PUBLIC_ORIGIN has a malformed hostname or port.") from None
    if backend:
        if port in (None, 80, 443):
            return 18746
        if port < 1024 or port == 4000:
            raise SystemExit("Reserved port cannot be used as the PDF Hub backend.")
        return port
    if url.path.strip("/"):
        raise SystemExit("PUBLIC_ORIGIN contains a non-root URL path.")
    if host in ("localhost", "127.0.0.1", "::1") and port and port >= 1024:
        host = ingress_host(port).lower()
    labels = host.split(".")
    if (
        len(labels) < 2
        or len(host) > 253
        or labels[-1].isdigit()
        or labels[-1] in ("local", "localhost", "internal")
        or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in labels
        )
    ):
        raise SystemExit("PUBLIC_ORIGIN requires a public DNS hostname.")
    return "https://" + host


def backend_port(source):
    # An explicit loopback port takes precedence over the public URL.
    # Production fixes this in build.yml; retain the legacy fallback elsewhere.
    explicit = source.get("MRH_PROXY_PORT")
    if explicit is not None:
        if not re.fullmatch(r"[0-9]{1,5}", explicit):
            raise SystemExit("Invalid MRH_PROXY_PORT")
        port = int(explicit)
        if not 1024 <= port <= 65535 or port == 4000:
            raise SystemExit("Reserved or invalid MRH_PROXY_PORT")
        return port
    value = source.get("MRH_DEPLOY_PUBLIC_ORIGIN")
    return normalize("PUBLIC_ORIGIN", value, backend=True) if value else 18746


def overrides(source):
    if (
        source.get("GITHUB_ACTIONS") == "true"
        and not source.get("MRH_DEPLOY_MONGO_URI")
    ):
        raise SystemExit("Production requires the current GitHub MONGO_URI secret.")
    selected = {}
    for key in KEYS:
        raw = source.get("MRH_DEPLOY_" + key)
        if key == "PUBLIC_ORIGIN" and source.get("MRH_DEPLOY_PUBLIC_HOSTNAME"):
            raw = source["MRH_DEPLOY_PUBLIC_HOSTNAME"]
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
    env = config["services"]["app"]["environment"]
    for key, value in selected.items():
        if env.get(key) != value:
            raise SystemExit(f"Compose changed {key} for app. Stopping.")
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
    from deploy.paths import ROOT, DATA
    env["MRH_STATE_DIR"] = str(ROOT)
    env["MRH_DATA_DIR"] = str(DATA)
    env["MRH_PROXY_PORT"] = str(backend_port(env))
    os.execvpe("bash", ["bash", "deploy/rollout.sh", sys.argv[1]], env)
