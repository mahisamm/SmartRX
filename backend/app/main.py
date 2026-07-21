"""FastAPI app entry. Creates tables, mounts routers, enables CORS."""
import os
import time
from collections import defaultdict, deque
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .database import Base, engine
from . import models  # noqa: F401
from .routers import (
    auth_router,
    prescriptions_router,
    summary_router,
    notes_router,
    settings_router,
    audit_router,
    interactions_router,
    access_router,
)

settings = get_settings()
settings.validate_for_startup()

Base.metadata.create_all(bind=engine)

app = FastAPI(title="smartRX API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_auth_attempts: dict[str, deque[float]] = defaultdict(deque)

@app.middleware("http")
async def security_headers_and_auth_throttle(request: Request, call_next):
    if request.url.path in {"/auth/login", "/auth/register"}:
        host = request.client.host if request.client else "unknown"
        key = f"{request.url.path}:{host}"
        now = time.monotonic()
        attempts = _auth_attempts[key]
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= settings.auth_rate_limit_per_minute:
            return JSONResponse({"detail": "too many authentication attempts"}, status_code=429, headers={"Retry-After": "60"})
        attempts.append(now)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(self), microphone=(), geolocation=()"
    response.headers.setdefault("Cache-Control", "no-store" if request.url.path != "/health" else "no-cache")
    return response

app.include_router(auth_router.router)
app.include_router(prescriptions_router.router)
app.include_router(summary_router.router)
app.include_router(notes_router.router)
app.include_router(settings_router.router)
app.include_router(audit_router.router)
app.include_router(interactions_router.router)
app.include_router(access_router.router)

os.makedirs(settings.upload_dir, exist_ok=True)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok", "version": "2.1.0", "ai_mode": "stub" if settings.stub_mode else "live"}
