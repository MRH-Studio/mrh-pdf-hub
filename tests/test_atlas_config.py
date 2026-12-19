from urllib.parse import quote

import pytest

from app.atlas import settings
from deploy.atlas_sandbox import sandbox, sandbox_target


def fixture_uri():
    return (
        "mongodb+srv://qa:" + quote("example fixture", safe="") + "@sample.mongodb.net/"
    )


@pytest.mark.parametrize(
    "uri",
    [
        "",
        "mongodb://localhost",
        "mongodb+srv://sample.mongodb.net/",
        fixture_uri() + "admin",
        fixture_uri() + "db?tls=false",
        fixture_uri() + "db?tlsAllowInvalidCertificates=true",
        fixture_uri().replace("sample.mongodb.net", "elsewhere.example"),
    ],
)
def test_invalid_atlas_settings_do_not_disclose_uri(uri):
    with pytest.raises(ValueError) as exc:
        settings(uri)
    assert (
        str(exc.value)
        == "Set MONGO_URI to a credentialed Atlas SRV URI with verified TLS."
    )


def test_database_selection_and_safe_test_namespace(monkeypatch):
    root = fixture_uri()
    assert settings(root)[1] == "mrh_pdf_hub"
    assert settings(root + "documents?retryWrites=true&w=majority")[1] == "documents"
    monkeypatch.setenv("ATLAS_TEST_URI", root + "documents")
    with pytest.raises(ValueError, match="mrh_ci"), sandbox("suite"):
        pytest.fail("Production namespace was accepted")


@pytest.mark.parametrize("path", ["", "/", "/mrh_ci"])
def test_cluster_uri_uses_only_isolated_test_namespaces(path):
    root = fixture_uri().rstrip("/")
    query = "?retryWrites=true&w=majority"
    for lane in ("suite", "stack", "suite_restore", "stack_restore", "preview"):
        uri, name = sandbox_target(root + path + query, lane)
        assert name == "mrh_ci_" + lane
        assert uri == root + "/" + name + query
    with pytest.raises(ValueError, match="mrh_ci"):
        sandbox_target(root + "/mrh_pdf_hub", "stack")
    with pytest.raises(ValueError, match="mrh_ci"):
        sandbox_target(root, "production")


def test_bootstrap_protects_existing_data():
    from unittest.mock import Mock

    from app.bootstrap import initialize

    db, migrate = Mock(), Mock()
    db.name = "other"
    with pytest.raises(SystemExit, match="dedicated"):
        initialize(db, migrate, ["sample"])
    db.list_collection_names.assert_not_called()
    db.name = "mrh_pdf_hub"
    db.list_collection_names.return_value = ["users"]
    db.settings.find_one.return_value = None
    with pytest.raises(SystemExit, match="Occupied"):
        initialize(db, migrate, ["sample"], deployment=True)
    migrate.assert_not_called()
    db.list_collection_names.return_value = []
    db.settings.find_one.return_value = {"_id": "site"}
    db.tools.count_documents.return_value = 1
    db.users.index_information.return_value = {"email_1": {"unique": True}}
    db.sessions.index_information.return_value = {
        "expires_1": {"expireAfterSeconds": 0}
    }
    initialize(db, migrate, ["sample"])
    db.list_collection_names.return_value = ["settings", "migrations", "roles"]
    initialize(db, migrate, ["sample"])
    migrate.assert_called_once_with()
    db.tools.count_documents.return_value = 0
    with pytest.raises(SystemExit, match="verified"):
        initialize(db, migrate, ["sample"])
