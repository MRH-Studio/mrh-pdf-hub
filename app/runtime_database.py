"""Select the runtime database. Production always uses the Atlas validator."""

import os
from pathlib import Path

from . import atlas


def local_review():
    return os.getenv("MRH_LOCAL_REVIEW") == "1"


def database():
    if not local_review():
        uri, name = atlas.settings()
        return atlas.connect(uri)[name]

    if os.getenv("MONGO_URI") or os.getenv("PUBLIC_ORIGIN") != "http://127.0.0.1:18746":
        raise ValueError("Local review requires the loopback review origin and an empty MONGO_URI.")

    from pymongo import MongoClient

    secrets = Path("/run/mrh-review")
    return MongoClient(
        "mrh-review-db",
        username="mrh-review-app",
        password=(secrets / "db-password").read_text(encoding="ascii").strip(),
        authSource="mrh_pdf_hub",
        replicaSet="mrh-review",
        tls=True,
        tlsCAFile=str(secrets / "ca.pem"),
        connect=False,
        tz_aware=True,
        maxPoolSize=8,
        serverSelectionTimeoutMS=8000,
        connectTimeoutMS=5000,
    )["mrh_pdf_hub"]
