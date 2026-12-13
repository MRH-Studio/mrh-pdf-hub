from urllib.parse import quote

import pytest

from app.atlas import settings
from deploy.atlas_sandbox import sandbox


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
