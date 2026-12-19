"""Validate Atlas settings without including their values in diagnostics."""

import os
import re
from urllib.parse import parse_qsl, quote, unquote_plus, urlsplit


def _target(uri):
    scheme, sep, rest = uri.partition("://")
    if not sep or scheme.lower() not in ("mongodb+srv", "mongodb"):
        raise ValueError("missing MongoDB URI scheme")
    authority = rest.partition("/")[0].partition("?")[0]
    if "@" not in authority:
        raise ValueError("missing database login or invalid authority")
    login, hosts = authority.rsplit("@", 1)
    username, sep, password = login.partition(":")
    if not sep or not username or not password:
        raise ValueError("missing database username or password")
    if not all(ord(c) > 32 and c not in '"\\' for c in uri) or "#" in uri:
        raise ValueError("invalid whitespace or fragment in URI")
    try:
        parts = urlsplit(uri)
    except ValueError:
        raise ValueError("malformed Atlas address") from None
    pattern = r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.mongodb\.net"
    if parts.scheme == "mongodb+srv":
        if not re.fullmatch(pattern, hosts.lower()) or parts.hostname != hosts.lower():
            raise ValueError("expected one Atlas SRV hostname without a port")
    else:
        if not all(
            re.fullmatch(pattern + r"(?::27017)?", h.lower()) for h in hosts.split(",")
        ):
            raise ValueError("expected only Atlas seed hosts on the MongoDB port")
    database = parts.path[1:] or "mrh_pdf_hub"
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,63}", database) or database in {
        "admin",
        "local",
        "config",
    }:
        raise ValueError("unsupported database path")
    try:
        options = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        raise ValueError("malformed Atlas connection options") from None
    allowed = {
        "retrywrites",
        "retryreads",
        "w",
        "appname",
        "authsource",
        "tls",
        "ssl",
        "replicaset",
        "authmechanism",
        "readpreference",
        "compressors",
        "connecttimeoutms",
        "serverselectiontimeoutms",
        "sockettimeoutms",
    }
    seen = set()
    for key, value in options:
        key = key.lower()
        if key not in allowed or key in seen:
            raise ValueError("unsupported or duplicate Atlas connection option")
        seen.add(key)
        if key in ("tls", "ssl") and value.lower() != "true":
            raise ValueError("Atlas connection requires TLS")
        if key == "authmechanism" and value.upper() not in (
            "SCRAM-SHA-256",
            "SCRAM-SHA-1",
        ):
            raise ValueError("unsupported Atlas authentication mechanism")
    if parts.scheme == "mongodb" and not seen.intersection({"tls", "ssl"}):
        raise ValueError("standard Atlas connection requires explicit TLS")
    return database


def _driver_options(query):
    """Canonicalize copied driver strings before strict validation and PyMongo."""
    items = []
    for token in re.split(r"[&;]", query.replace("&amp;", "&").lstrip("?")):
        token = token.strip()
        if not token:
            continue
        key, equals, value = token.partition("=")
        name = unquote_plus(key).lower()
        if not equals:
            if name in ("retrywrites", "retryreads", "tls", "ssl"):
                value = "true"
            elif name == "appname":
                continue
            else:
                raise ValueError("unrecognized Atlas option without a value")
        if name == "appname" and not value:
            continue
        items.append(key + "=" + value)
    return "&".join(items)


def deployment_uri(value):
    """Normalize the credential component once, before Compose sees it."""
    scheme, _, raw = value.partition("://")
    if scheme.lower() not in ("mongodb+srv", "mongodb"):
        raise ValueError("missing MongoDB URI scheme")
    credentials, sep, target = raw.rpartition("@")
    user, colon, password = credentials.partition(":")
    if not sep or not colon or not user or not password:
        raise ValueError("missing database username or password")
    if ".mongodb.net/" in credentials.lower() or password in (
        "<password>",
        "<db_password>",
    ):
        raise ValueError("incomplete credentials or ambiguous Atlas URI")
    try:
        encoded = [
            quote(unquote_plus(part, errors="strict"), safe="")
            for part in (user, password)
        ]
    except UnicodeError:
        raise ValueError("invalid credential encoding") from None
    target, _, query = target.partition("?")
    if "/" not in target:
        target += "/"
    options = _driver_options(query)
    if options:
        target += "?" + options
    uri = scheme.lower() + "://" + ":".join(encoded) + "@" + target
    _target(uri)
    return uri


def settings(uri=None):
    uri = os.getenv("MONGO_URI", "") if uri is None else uri
    try:
        database = _target(uri)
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
