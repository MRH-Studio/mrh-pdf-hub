"""Validate rendered production Compose input without logging credential values."""

import base64
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

from app.atlas import settings
from deploy.runtime import backend_port

DATA = Path("/home/mrh123/data/Project-2")
SERVICES = {"app"}


def validate_ports(services):
    for name, service in services.items():
        ports = service.get("ports", [])
        if name == "app" and (
            len(ports) != 1
            or ports[0].get("host_ip") != "127.0.0.1"
            or str(ports[0].get("published")) != str(backend_port(os.environ))
            or ports[0].get("target") != 8000
            or ports[0].get("protocol") != "tcp"
        ):
            raise ValueError("Require the private PDF Hub loopback origin")


def validate(config, release):
    services = config["services"]
    if set(services) != SERVICES or config["name"] != "mrh-pdf-hub":
        raise ValueError("Unexpected production project or services")
    networks = config.get("networks", {})
    if set(networks) != {"default"} or networks["default"].get("name") != "mrh-pdf-hub_default":
        raise ValueError("Unexpected production network")
    if config.get("volumes"):
        raise ValueError("Unexpected production volume")
    validate_ports(services)
    if (release / "images.yml").is_file():
        images = {service.get("image", "") for service in services.values()}
        if len(images) != 1 or not re.fullmatch(
            r"mrh-pdf-hub:[0-9a-f]{40}", images.pop()
        ):
            raise ValueError("Require a single immutable PDF Hub image")
        for service in services.values():
            if service.get("pull_policy") != "never" or service.get("build"):
                raise ValueError("Production requires locally staged PDF Hub images")
    for name, service in services.items():
        if service.get("container_name") or service.get("privileged"):
            raise ValueError(
                "Production services require isolated names and restricted privileges"
            )
        if service.get("network_mode"):
            raise ValueError("Unexpected network mode")
        for mount in service.get("volumes", []):
            path = Path(mount["source"])
            if mount["type"] != "bind" or not (
                (path == DATA or DATA in path.parents) and ".." not in path.parts
            ):
                raise ValueError("Unexpected persistent or configuration mount")
    env = services["app"]["environment"]
    required = (
        "OWNER_EMAIL",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "NVIDIA_API_KEY",
        "ADMIN_EMAILS",
        "DATA_KEY",
        "MONGO_URI",
        "PUBLIC_ORIGIN",
    )
    missing = [key for key in required if not (env.get(key) or "").strip()]
    if missing:
        raise ValueError("Missing VPS settings: " + ", ".join(missing))
    try:
        key = base64.b64decode(env["DATA_KEY"], altchars=b"-_", validate=True)
        if len(key) != 32:
            raise ValueError
    except ValueError:
        raise ValueError("Invalid DATA_KEY") from None
    errors = []
    for field in ("PUBLIC_ORIGIN", "NVIDIA_BASE_URL"):
        try:
            validate_https(field, env[field])
        except ValueError as exc:
            errors.append(str(exc))
    try:
        _, database = settings(env["MONGO_URI"])
        if database != "mrh_pdf_hub":
            errors.append(
                "MONGO_URI must select the dedicated mrh_pdf_hub Atlas database"
            )
    except ValueError:
        errors.append(
            "MONGO_URI requires a credentialed Atlas SRV URI with verified TLS"
        )
    if errors:
        raise ValueError(". ".join(errors))


def validate_https(field, value):
    # Report only the setting name and the violated rule, never its contents.
    reason = "malformed URL"
    try:
        origin = urlsplit(value)
        if any(c.isspace() or ord(c) < 32 for c in value) or "\\" in value:
            reason = "remove whitespace and invalid characters"
        elif origin.scheme != "https" or not origin.hostname:
            reason = "use https:// followed by the hostname"
        elif "?" in value or "#" in value or origin.username is not None:
            reason = "remove credentials, query and fragment"
        elif origin.port not in (None, 443):
            reason = "only the default HTTPS port is supported"
        elif field == "PUBLIC_ORIGIN" and origin.path not in ("", "/"):
            reason = "remove the URL path"
        else:
            return
    except ValueError:
        pass
    raise ValueError(f"Invalid HTTPS setting: {field} ({reason})")


if __name__ == "__main__":
    validate(json.load(sys.stdin), Path(sys.argv[1]))
