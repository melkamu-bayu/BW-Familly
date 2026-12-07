import importlib


def test_admin_site_served_with_spa_fallback(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<!doctype html><title>AssetFlow Admin</title>")
    (tmp_path / "assets" / "app-123.js").write_text("console.log(1)")
    (tmp_path.parent / "secret.txt").write_text("nope")
    monkeypatch.setenv("ADMIN_STATIC_DIR", str(tmp_path))

    import app.main as main

    main = importlib.reload(main)
    from fastapi.testclient import TestClient

    c = TestClient(main.app)
    r = c.get("/")
    assert r.status_code == 200 and "AssetFlow Admin" in r.text
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert c.get("/vehicles").text == r.text  # client-side route
    js = c.get("/assets/app-123.js")
    assert js.status_code == 200 and "immutable" in js.headers["cache-control"]
    assert c.get("/../secret.txt").status_code in (200, 404) and "nope" not in c.get("/../secret.txt").text
    assert c.get("/%2e%2e/secret.txt").status_code == 404 or "nope" not in c.get("/%2e%2e/secret.txt").text
    # API and health stay JSON
    assert c.get("/health").json()["status"] == "ok"
    assert c.get("/api/v1/nonexistent").status_code == 404
    assert c.get("/api/v1/nonexistent").json()["success"] is False

    monkeypatch.delenv("ADMIN_STATIC_DIR")
    importlib.reload(main)
