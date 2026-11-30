from fastapi.testclient import TestClient

from app.config import Settings
from app.website import create_website
from tests.test_http import NoDatabaseSessions


def test_website_serves_spa_without_masking_api_or_asset_errors(tmp_path):
    (tmp_path / "index.html").write_text("<html>club website</html>", encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app-hash.js").write_text("console.log('club')", encoding="utf-8")
    (tmp_path / ".env").write_text("PRIVATE", encoding="utf-8")
    settings = Settings(_env_file=None, token_secret="website-test-secret-" * 3)
    app = create_website(tmp_path, settings=settings, sessions=NoDatabaseSessions(), run_jobs=False)
    with TestClient(app) as client:
        for route in ("/", "/clubs/c-1", "/profile", "/admin/accounts"):
            response = client.get(route)
            assert response.status_code == 200 and "club website" in response.text
            assert response.headers["cache-control"] == "no-cache"
        asset = client.get("/assets/app-hash.js")
        assert asset.status_code == 200 and "javascript" in asset.headers["content-type"]
        assert "immutable" in asset.headers["cache-control"]
        assert client.get("/api/test/hello").json()["data"]["source"] == "server"
        for route in ("/api/missing", "/assets/missing.js", "/missing.css", "/.env"):
            response = client.get(route)
            assert response.status_code == 404 and "club website" not in response.text
        assert client.post("/profile").status_code == 405
