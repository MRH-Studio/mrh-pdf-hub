"""Initialize the dedicated production Atlas database without touching other data."""

import getpass
import os
import sys

from pymongo.errors import OperationFailure, PyMongoError, ServerSelectionTimeoutError

from .atlas import settings
from .runtime_database import local_review


def initialize(db, migrate, catalog, *, deployment=False):
    if db.name != "mrh_pdf_hub":
        raise SystemExit("Only the dedicated mrh_pdf_hub database is supported.")
    occupied = bool(db.list_collection_names())
    if occupied and not (
        db.settings.find_one({"_id": "site"}, {"_id": 1})
        and db.migrations.find_one({"_id": 2, "name": "document schema validation"})
        and db.roles.find_one({"_id": "super_admin"})
    ):
        raise SystemExit(
            "Occupied or incomplete Atlas database. Inspect before retrying."
        )
    # Only the gated rollout takes a pre-migration snapshot of an existing installation.
    if deployment or not occupied:
        migrate()
    if not (
        db.settings.find_one({"_id": "site"}, {"_id": 1})
        and db.migrations.find_one({"_id": 2})
        and db.roles.find_one({"_id": "super_admin"})
        and db.tools.count_documents({"_id": {"$in": list(catalog)}}) == len(catalog)
        and db.users.index_information().get("email_1", {}).get("unique")
        and db.sessions.index_information()
        .get("expires_1", {})
        .get("expireAfterSeconds")
        == 0
    ):
        raise SystemExit("Atlas initialization could not be verified.")
    print(
        f"Verified mrh_pdf_hub settings, owner role, indexes and {len(catalog)} tools."
    )


def main():
    deployment = sys.argv[1:] == ["--deploy"]
    if not local_review() and not os.getenv("MONGO_URI"):
        if deployment or not sys.stdin.isatty():
            raise SystemExit("Set MONGO_URI or use an interactive terminal.")
        os.environ["MONGO_URI"] = getpass.getpass("Production Atlas SRV URI (hidden): ")
    try:
        if not local_review() and settings()[1] != "mrh_pdf_hub":
            raise SystemExit(
                "Use the dedicated mrh_pdf_hub database or omit the URI path."
            )
        from .migrate import migrate
        from .store import CATALOG, db, mongo

        with mongo:
            initialize(db, migrate, CATALOG, deployment=deployment)
    except ServerSelectionTimeoutError:
        raise SystemExit(
            "Atlas unreachable. Check DNS and the Atlas IP access list."
        ) from None
    except OperationFailure as exc:
        raise SystemExit(
            f"Atlas operation denied or failed (code {exc.code}). Check database privileges."
        ) from None
    except (ValueError, PyMongoError, OSError) as exc:
        import re
        from urllib.parse import urlsplit, unquote

        detail = str(exc)
        uri = os.getenv("MONGO_URI", "")
        if uri:
            detail = detail.replace(uri, "[REDACTED]")
            try:
                parsed = urlsplit(uri)
                for value in (parsed.username, parsed.password):
                    if value:
                        detail = detail.replace(value, "[REDACTED]")
                        detail = detail.replace(unquote(value), "[REDACTED]")
            except ValueError:
                detail = "[Details suppressed]"
        detail = re.sub(r"mongodb(?:\+srv)?://[^\s]+", "[REDACTED]", detail)
        print(f"Atlas exception: {type(exc).__name__}: {detail}", file=sys.stderr)
        raise SystemExit(
            "Atlas setup failed. Check the SRV URI, TLS and database access."
        ) from None


if __name__ == "__main__":
    main()
