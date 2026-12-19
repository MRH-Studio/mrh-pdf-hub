"""Validate Atlas settings without including their values in diagnostics."""

import os
import re
from urllib.parse import parse_qsl, urlsplit


def settings(uri=None):
    uri = os.getenv("MONGO_URI", "") if uri is None else uri
    try:
        parts = urlsplit(uri)
        host = parts.hostname or ""
        database = parts.path[1:] or "mrh_pdf_hub"
        options = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
        allowed = {"retrywrites", "retryreads", "w", "appname", "authsource", "tls"}
        if not (
            parts.scheme == "mongodb+srv"
            and parts.username
            and parts.password
            and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.mongodb\.net", host)
            and parts.port is None
            and not parts.fragment
            and all(ord(c) > 32 and c not in '"\\' for c in uri)
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,63}", database)
            and database not in {"admin", "local", "config"}
            and all(
                k.lower() in allowed and (k.lower() != "tls" or v.lower() == "true")
                for k, v in options
            )
        ):
            raise ValueError
    except (ValueError, UnicodeError):
        raise ValueError(
            "Set MONGO_URI to a credentialed Atlas SRV URI with verified TLS."
        ) from None
    return uri, database


def connect(uri):
    from pymongo import MongoClient
    from pymongo.errors import PyMongoError

    settings(uri)
    try:
        return MongoClient(
            uri,
            connect=False,
            tls=True,
            tz_aware=True,
            maxPoolSize=8 if os.getenv("MRH_COMPACT") == "1" else 25,
            waitQueueTimeoutMS=5000,
            serverSelectionTimeoutMS=8000,
            connectTimeoutMS=5000,
            retryReads=True,
            retryWrites=True,
        )
    except (PyMongoError, ValueError):
        raise ValueError("Atlas client configuration is invalid.") from None
