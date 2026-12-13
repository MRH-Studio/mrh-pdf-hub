"""Lease only explicitly designated, empty Atlas test databases."""

import os
import re
import secrets
from contextlib import contextmanager
from urllib.parse import urlsplit

from app.atlas import connect, settings


@contextmanager
def sandbox(lane):
    source = os.getenv("ATLAS_TEST_URI")
    if not source:
        raise RuntimeError(
            "BLOCKED: set ATLAS_TEST_URI for a dedicated Atlas test deployment."
        )
    _, base = settings(source)
    if not re.fullmatch(r"mrh_ci(?:_[a-z0-9]{1,16})?", base) or lane not in {
        "suite",
        "stack",
        "suite_restore",
        "stack_restore",
        "preview",
    }:
        raise ValueError("An explicitly named mrh_ci test database is required.")
    name = base + "_" + lane
    uri = urlsplit(source)._replace(path="/" + name).geturl()
    with connect(uri) as connection:
        db = connection[name]
        if db.list_collection_names():
            raise RuntimeError(
                "Test database is occupied. Use an empty, dedicated Atlas test namespace."
            )
        # create_collection is atomic if two jobs observe an empty namespace.
        lease = db.create_collection("mrh_test_lease")
        token = secrets.token_hex(16)
        lease.insert_one({"_id": token})
        try:
            if set(db.list_collection_names()) != {"mrh_test_lease"}:
                raise RuntimeError("Unexpected data appeared during test setup.")
        except BaseException:
            lease.drop()
            raise
        try:
            yield uri, db
        finally:
            if lease.find_one({"_id": token}):
                connection.drop_database(name)
