"""Verify this worker's Atlas heartbeat without loading the HTTP application."""

import os
import socket
import sys
from datetime import UTC, datetime, timedelta

from pymongo.errors import PyMongoError

from .atlas import connect, settings


def healthy():
    uri, name = settings()
    heartbeat = {
        "_id": os.getenv("WORKER_TYPE", "worker"),
        "host": socket.gethostname(),
        "seen": {"$gte": datetime.now(UTC) - timedelta(seconds=90)},
    }
    with connect(uri) as client:
        return client[name].health.count_documents(heartbeat) == 1


if __name__ == "__main__":
    try:
        sys.exit(not healthy())
    except (PyMongoError, ValueError):
        sys.exit(1)
