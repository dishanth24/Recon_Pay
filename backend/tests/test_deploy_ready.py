from pathlib import Path
from unittest.mock import patch

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.ai.provider import TransientGeminiError, generate_json_with_cache
from app.config import BACKEND_DIR, Settings, get_settings
from app.db import Base, build_engine, normalize_database_url
from app.models.catalog import Item
from app.models.order import Customer, Order
from app.services.seed import seed_grocery_if_empty


def test_postgres_url_normalization_and_transaction_pooler_safety() -> None:
    assert (
        normalize_database_url("postgres://u:p@aws-0.pooler.supabase.com:6543/postgres")
        == "postgresql+psycopg://u:p@aws-0.pooler.supabase.com:6543/postgres"
    )
    assert (
        normalize_database_url("postgresql://u:p@aws-0.pooler.supabase.com:6543/postgres?sslmode=require")
        == "postgresql+psycopg://u:p@aws-0.pooler.supabase.com:6543/postgres?sslmode=require"
    )
    assert (
        normalize_database_url("postgresql+psycopg://u:p@host/db")
        == "postgresql+psycopg://u:p@host/db"
    )

    eng_kwargs = {}
    with patch("app.db.create_engine") as mock_create:
        build_engine("postgresql://u:p@aws-0.pooler.supabase.com:6543/postgres?sslmode=require")
        _, eng_kwargs = mock_create.call_args
    assert eng_kwargs["connect_args"] == {"prepare_threshold": None}
    assert eng_kwargs["poolclass"].__name__ == "NullPool"


def test_cors_strips_trailing_slash() -> None:
    s = Settings(cors_origins="https://reconpay.vercel.app/, http://localhost:5173/ ")
    assert s.cors_origins_list == ["https://reconpay.vercel.app", "http://localhost:5173"]


def test_standalone_backend_data_files_bundled() -> None:
    data_dir = Path(BACKEND_DIR) / "data"
    assert (data_dir / "grocery.json").exists()
    assert (data_dir / "catalog.json").exists()
    assert (data_dir / "demo.json").exists()


def test_startup_seed_never_wipes_existing_data(tmp_path) -> None:
    eng = build_engine(f"sqlite:///{tmp_path / 'persist.db'}")
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autocommit=False, autoflush=False, class_=Session)

    with TestSession() as db:
        seed_grocery_if_empty(db)
        pack_id = db.execute(select(Item)).scalars().first().pack_id
        # Add a custom item and customer simulating live production data.
        db.add(Item(pack_id=pack_id, code="CUSTOM_LIVE", name="Live Item", unit="item", category="Home"))
        db.add(Customer(pack_id=pack_id, public_token="tok_live_keep", display_name="LiveUser"))
        db.commit()

        # Re-run startup seed -> must NEVER wipe or overwrite!
        seed_grocery_if_empty(db)
        assert db.execute(select(Item).where(Item.code == "CUSTOM_LIVE")).scalar_one_or_none() is not None
        assert db.execute(select(Customer).where(Customer.public_token == "tok_live_keep")).scalar_one_or_none() is not None
        assert len(db.execute(select(Order)).scalars().all()) == 7

    eng.dispose()


def test_gemini_retry_respects_vercel_total_budget(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-budget")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    monkeypatch.setenv("GEMINI_BACKUP_MODEL", "gemini-3.6-flash")
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "3.5")
    monkeypatch.setenv("AI_TOTAL_BUDGET_SECONDS", "8.5")
    get_settings.cache_clear()

    eng = build_engine(f"sqlite:///{tmp_path / 'budget.db'}")
    Base.metadata.create_all(bind=eng)
    TestSession = sessionmaker(bind=eng, autocommit=False, autoflush=False, class_=Session)
    seen_timeouts: list[float] = []

    def fake_call(*, timeout_seconds, model, **_kwargs):
        seen_timeouts.append(timeout_seconds)
        if len(seen_timeouts) < 3:
            raise TransientGeminiError(f"503 on {model}")
        return {"ok": True}

    try:
        with TestSession() as db:
            with patch("app.ai.provider._call_gemini_rest", side_effect=fake_call):
                res = generate_json_with_cache(
                    db,
                    role="investigator",
                    request_hash="budget-check-1",
                    system_instruction="sys",
                    user_prompt="user",
                )
        assert res.model_name == "gemini-3.6-flash"
        assert all(t <= 3.5 for t in seen_timeouts)
        assert len(seen_timeouts) == 3
    finally:
        eng.dispose()
        get_settings.cache_clear()
