import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import REPO_ROOT, get_settings
from app.db import build_engine, normalize_database_url
from app.main import app

client = TestClient(app)


def test_health_ok_and_hides_secrets(monkeypatch) -> None:
    monkeypatch.setenv("MANAGER_PIN", "super-secret-pin-9999")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-gemini-key-xyz")
    get_settings.cache_clear()
    try:
        res = client.get("/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "ok"
        assert body["db"] == "ok"
        assert body["currency"] == "INR"
        assert body["pin_configured"] is True
        assert body["ai_configured"] is True
        raw = json.dumps(body)
        assert "super-secret-pin-9999" not in raw
        assert "fake-gemini-key-xyz" not in raw
    finally:
        get_settings.cache_clear()


def test_verify_pin_requires_server_config(monkeypatch) -> None:
    monkeypatch.setenv("MANAGER_PIN", "")
    get_settings.cache_clear()
    try:
        res = client.post("/api/v1/auth/verify", headers={"X-Manager-Pin": "1234"})
        assert res.status_code == 503
    finally:
        get_settings.cache_clear()


def test_verify_pin_rejects_missing_or_wrong_and_accepts_match(monkeypatch) -> None:
    monkeypatch.setenv("MANAGER_PIN", "2468")
    get_settings.cache_clear()
    try:
        assert client.post("/api/v1/auth/verify").status_code == 401
        assert (
            client.post("/api/v1/auth/verify", headers={"X-Manager-Pin": "0000"}).status_code
            == 401
        )
        ok = client.post("/api/v1/auth/verify", headers={"X-Manager-Pin": "2468"})
        assert ok.status_code == 200
        assert ok.json() == {"verified": True, "actor": "manager"}
    finally:
        get_settings.cache_clear()


def test_database_url_normalization_and_sqlite_fk() -> None:
    assert (
        normalize_database_url("postgres://user:pass@host/db")
        == "postgresql+psycopg://user:pass@host/db"
    )
    assert (
        normalize_database_url("postgresql://user:pass@host/db")
        == "postgresql+psycopg://user:pass@host/db"
    )
    eng = build_engine("sqlite:///:memory:")
    with eng.connect() as conn:
        fk_enabled = conn.execute(text("PRAGMA foreign_keys")).scalar()
    assert fk_enabled == 1
    eng.dispose()


def test_grocery_pack_config_matches_phase_a_decisions() -> None:
    pack_path = Path(REPO_ROOT) / "domain-packs" / "grocery.json"
    data = json.loads(pack_path.read_text(encoding="utf-8"))
    assert data["slug"] == "grocery"
    assert data["currency"] == "INR"
    assert data["fees_are_taxed"] is False
    assert data["default_tax_rate_bps"] == 0
    assert data["default_fees"] == []
    assert data["default_discounts"] == []
    assert data["supported_error_types"] == [1]
    names = {item["name"] for item in data["sample_items"]}
    assert {"Tomato", "Premium Tea", "Rice"}.issubset(names)
