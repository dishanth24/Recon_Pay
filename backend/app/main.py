from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sqlalchemy import text

import app.models  # noqa: F401
from app.auth import require_manager_pin
from app.config import get_settings
from app.db import Base, SessionLocal, check_db_connection, engine
from app.routers import control, incidents, live, me, shop
from app.services.live_detection import ensure_live_detection_items
from app.services.rules import get_active_pack
from app.services.seed import ensure_mixup_demo_items, seed_grocery_if_empty

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Fast-path cold starts on an already-seeded Postgres DB (1 lightweight query
    # instead of re-running create_all DDL checks + seed queries on every wake).
    ready = False
    try:
        with engine.connect() as conn:
            ready = conn.execute(text("SELECT 1 FROM domain_packs LIMIT 1")).first() is not None
    except Exception:
        ready = False

    if not ready:
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            pack = seed_grocery_if_empty(db)
            ensure_live_detection_items(db, pack)
    else:
        with SessionLocal() as db:
            ensure_mixup_demo_items(db)
            ensure_live_detection_items(db, get_active_pack(db))
    yield


app = FastAPI(
    title="ReconPay API",
    version="0.2.0",
    description="AI where there is judgement, code where there is money.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(shop.router)
app.include_router(me.router)
app.include_router(control.router)
app.include_router(incidents.router)
app.include_router(live.router)


@app.get("/health")
def health() -> dict[str, object]:
    current = get_settings()
    db_ok = check_db_connection()
    return {
        "status": "ok" if db_ok else "degraded",
        "db": "ok" if db_ok else "error",
        "currency": "INR",
        "env": current.env,
        "pin_configured": current.pin_configured,
        "cart_signing_configured": bool(current.cart_signing_secret.strip()),
        "ai_configured": current.ai_configured,
    }


@app.post("/api/v1/auth/verify")
def verify_pin(actor: str = Depends(require_manager_pin)) -> dict[str, object]:
    return {"verified": True, "actor": actor}
