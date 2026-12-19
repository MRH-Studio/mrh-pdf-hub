"""Validate rendered production Compose input without logging credential values."""

import base64
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from app.atlas import settings

DATA = Path("/home/mrh123/data/Project-2")
SERVICES = {
    "api",
    "worker",
    "housekeeping",
    "migrate",
    "engine",
    "proxy",
    "redis",
    "backup",
    "tunnel",
}


def validate(config, release):
    services = config["services"]
    if set(services) != SERVICES or config["name"] != "mrh-pdf-hub":
        raise ValueError("Unexpected production project or services")
    if set(config["networks"]) != {"private", "outbound", "ingress"} or config.get(
        "volumes"
    ):
        raise ValueError("Unexpected production network or volume")
    for name, net in config["networks"].items():
        if net.get("external") or net["name"] != "mrh-pdf-hub_" + name:
            raise ValueError("External or shared production network")
    for name, service in services.items():
        if (
            service.get("ports")
            or service.get("container_name")
            or service.get("privileged")
        ):
            raise ValueError(
                "Production services require isolated names and zero published ports"
            )
        if service.get("network_mode") != ("none" if name == "engine" else None):
            raise ValueError("Unexpected network mode")
        for mount in service.get("volumes", []):
            path = Path(mount["source"])
            proxy_config = (
                name == "proxy"
                and path == release / "deploy/nginx.conf"
                and mount.get("read_only")
                and mount["target"] == "/etc/nginx/conf.d/default.conf"
            )
            if mount["type"] != "bind" or not (
                proxy_config or (DATA in path.parents and ".." not in path.parts)
            ):
                raise ValueError("Unexpected persistent or configuration mount")
    env = services["api"]["environment"]
    required = (
        "OWNER_EMAIL",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "NVIDIA_API_KEY",
        "ADMIN_EMAILS",
        "CF_ACCESS_AUDIENCE",
        "CF_ACCESS_ISSUER",
        "DATA_KEY",
        "MONGO_URI",
        "PUBLIC_ORIGIN",
    )
    missing = [key for key in required if not (env.get(key) or "").strip()]
    if not (services["tunnel"]["environment"].get("TUNNEL_TOKEN") or "").strip():
        missing.append("TUNNEL_TOKEN")
    if not (services["redis"]["environment"].get("REDIS_PASSWORD") or "").strip():
        missing.append("REDIS_PASSWORD")
    if missing:
        raise ValueError("Missing VPS settings: " + ", ".join(missing))
    try:
        key = base64.b64decode(env["DATA_KEY"], altchars=b"-_", validate=True)
        if len(key) != 32:
            raise ValueError
    except ValueError:
        raise ValueError("Invalid DATA_KEY") from None
    for field in ("PUBLIC_ORIGIN", "CF_ACCESS_ISSUER", "NVIDIA_BASE_URL"):
        try:
            origin = urlsplit(env[field])
            if (
                origin.scheme != "https"
                or not origin.hostname
                or origin.query
                or origin.fragment
                or origin.username
                or origin.password
                or origin.port not in (None, 443)
                or (field == "PUBLIC_ORIGIN" and origin.path)
            ):
                raise ValueError
        except ValueError:
            raise ValueError("Invalid HTTPS setting: " + field) from None
    _, database = settings(env["MONGO_URI"])
    if database.startswith("mrh_ci"):
        raise ValueError("MONGO_URI must select the production Atlas database")


if __name__ == "__main__":
    validate(json.load(sys.stdin), Path(sys.argv[1]))
