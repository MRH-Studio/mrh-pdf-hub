"""Bounded operational logs. Callers supply fixed events and numeric status only."""

import logging
import os
from functools import lru_cache
from logging.handlers import RotatingFileHandler
from pathlib import Path


@lru_cache
def _logger(stream):
    folder, name = {
        "api": ("Application", "api"),
        "security": ("Security", "access"),
        "worker": ("Workers", "documents"),
        "housekeeping": ("Workers", "housekeeping"),
    }[stream]
    path = Path(os.environ["DATA_ROOT"]) / "Logs" / folder / (name + ".log")
    handler = RotatingFileHandler(
        path, maxBytes=1024 * 1024, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger = logging.getLogger("mrh.events." + stream)
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


def event(stream, message, status=0):
    if os.getenv("MRH_FILE_LOGS") == "1":
        _logger(stream).info("%s %d", message, status)
