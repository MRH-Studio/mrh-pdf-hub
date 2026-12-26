"""Verify this worker's Atlas heartbeat without loading the HTTP application."""

import os
import socket
import sys
from datetime import UTC, datetime, timedelta

from pymongo.errors import PyMongoError

from .runtime_database import database


def healthy():
    db = database()
    heartbeat = {
        "_id": os.getenv("WORKER_TYPE", "worker"),
        "host": socket.gethostname(),
        "seen": {"$gte": datetime.now(UTC) - timedelta(seconds=90)},
    }
    with db.client:
        return db.health.count_documents(heartbeat) == 1


if __name__ == "__main__":
    try:
        sys.exit(not healthy())
    except (PyMongoError, ValueError):
        sys.exit(1)
