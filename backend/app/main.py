from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .assignment_engine import expire_stale_prep_assignments
from .config import BASE_DIR, get_settings
from .database import SessionLocal, engine, run_schema_migrations
from .maps_service import get_maps_public_config
from .routers import (
    admin,
    ai_control,
    auth,
    cart,
    cart_recovery,
    catalogue,
    delivery_partner,
    notifications,
    orders,
    prep_partner,
    support,
)
from .seed import seed_database
from .services.agents.cartRecovery.cart_recovery_agent import run_cart_recovery_cycle
from .services.ai.agent_registry import seed_ai_registry
from .services.ai.gemini_client import gemini_client
from .services.ai.permission_manager import get_operating_mode


async def _expiry_watcher_loop():
    tick = 0
    try:
        while True:
            await asyncio.sleep(15)
            tick += 1
            db = SessionLocal()
            try:
                changed = expire_stale_prep_assignments(db)
                if tick % 4 == 0:
                    sweep_res = run_cart_recovery_cycle(db, use_gemini=False)
                    if sweep_res.get("detected_count") or sweep_res.get("delivered_count"):
                        changed += 1
                if changed:
                    db.commit()
            except Exception:
                db.rollback()
            finally:
                db.close()
    except asyncio.CancelledError:
        return


@asynccontextmanager
async def lifespan(_app: FastAPI):
    run_schema_migrations(engine)
    db = SessionLocal()
    try:
        seed_database(db)
        seed_ai_registry(db)
        db.commit()
    finally:
        db.close()
    gemini_client.validate_startup()
    task = asyncio.create_task(_expiry_watcher_loop())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


settings = get_settings()

app = FastAPI(
    title="VegMitra Cloud API",
    description="VegMitra — A women-powered ready-to-cook marketplace. Fresh prep. Faster cooking. Stronger women.",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

uploads_dir = BASE_DIR / "uploads"
uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(uploads_dir)), name="uploads")

app.include_router(auth.router)
app.include_router(catalogue.router)
app.include_router(cart.router)
app.include_router(cart_recovery.router)
app.include_router(orders.router)
app.include_router(prep_partner.router)
app.include_router(delivery_partner.router)
app.include_router(admin.router)
app.include_router(notifications.router)
app.include_router(ai_control.router)
app.include_router(support.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "vegmitra-cloud-api"}


@app.get("/api/maps/config")
def maps_config():
    return get_maps_public_config()


@app.get("/api/system-status")
def system_status():
    db = SessionLocal()
    try:
        ai_mode = get_operating_mode(db)
    finally:
        db.close()
    return {
        "environment": settings.env_name,
        "brand": "VegMitra",
        "founder": "Bhakti Jokare",
        "demo_mode": settings.is_demo_mode,
        "payment_mode": "razorpay_live" if settings.is_razorpay_configured else "simulated_upi_demo",
        "maps_mode": "google_maps_live" if settings.is_maps_configured else "development_fallback",
        "sms_mode": settings.SMS_PROVIDER.lower() if settings.is_sms_configured else "dev_in_app_fallback",
        "otp_mode": "sms_gateway" if settings.is_sms_configured else "in_app_demo_otp",
        "ai_mode": ai_mode,
        "gemini_configured": settings.is_gemini_configured,
    }
