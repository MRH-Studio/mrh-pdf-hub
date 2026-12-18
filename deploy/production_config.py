"""Validate rendered production Compose input without logging credential values."""

import base64
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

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
                proxy_config or path.is_relative_to(DATA) and path != DATA
            ):
                raise ValueError("Unexpected persistent or configuration mount")
    env = services["api"]["environment"]
    for key in (
        "OWNER_EMAIL",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "NVIDIA_API_KEY",
        "ADMIN_EMAILS",
        "CF_ACCESS_AUDIENCE",
        "CF_ACCESS_ISSUER",
        "DATA_KEY",
        "MONGO_URI",
    ):
        if not env.get(key, "").strip():
            raise ValueError("Missing production setting " + key)
    if not services["tunnel"]["environment"].get("TUNNEL_TOKEN"):
        raise ValueError("Missing production setting TUNNEL_TOKEN")
    if len(base64.b64decode(env["DATA_KEY"], altchars=b"-_", validate=True)) != 32:
        raise ValueError("Invalid DATA_KEY")
    origin = urlsplit(env["PUBLIC_ORIGIN"])
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.path
        or origin.query
        or origin.fragment
        or origin.username
        or origin.password
    ):
        raise ValueError("Set PUBLIC_ORIGIN to the PDF Hub HTTPS origin")
    if not env["CF_ACCESS_ISSUER"].startswith("https://"):
        raise ValueError("Set the HTTPS Cloudflare Access issuer")
    db = urlsplit(env["MONGO_URI"])
    if db.scheme != "mongodb+srv" or db.path.lstrip("/").startswith("mrh_ci"):
        raise ValueError("Set MONGO_URI to the production Atlas database")


if __name__ == "__main__":
    validate(json.load(sys.stdin), Path(sys.argv[1]))
