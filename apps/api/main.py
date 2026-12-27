import asyncio
import os
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from apps.api.core.config import settings
from apps.api.core.database import init_db
from apps.api.routers import agents, auth, dashboard, projects, scoring, studio, subscriptions, trends, uploads
from apps.api.services.trend_service import seed_demo_trends
from apps.api.studio.jobs import start_workers


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await seed_demo_trends()
    workers = start_workers()
    yield
    for task in workers:
        task.cancel()
    # Lets a running job hand itself back to the queue before the process ends.
    await asyncio.gather(*workers, return_exceptions=True)


app = FastAPI(
    title="Swappy API",
    description="AI app for content creators",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs" if not settings.is_production else None,
    redoc_url="/redoc" if not settings.is_production else None,
)

cors_origins = {settings.FRONTEND_URL.rstrip("/")}
if settings.is_development:
    cors_origins.update(
        {
            "http://localhost:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3000",
            "http://127.0.0.1:3001",
        }
    )
for origin in settings.CORS_ALLOW_ORIGINS.split(","):
    candidate = origin.strip().rstrip("/")
    if candidate:
        cors_origins.add(candidate)

cors_kwargs: dict[str, Any] = {
    "allow_origins": sorted(cors_origins),
    "allow_credentials": True,
    "allow_methods": ["*"],
    "allow_headers": ["*"],
}
# Private-network regex only for local development
if settings.is_development:
    cors_kwargs["allow_origin_regex"] = (
        r"https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|10\.\d+\.\d+\.\d+"
        r"|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[0-1])\.\d+\.\d+)(:\d+)?"
    )

app.add_middleware(CORSMiddleware, **cors_kwargs)

API_PREFIX = "/api/v1"
app.include_router(auth.router, prefix=API_PREFIX)
app.include_router(uploads.router, prefix=API_PREFIX)
app.include_router(projects.router, prefix=API_PREFIX)
app.include_router(scoring.router, prefix=API_PREFIX)
app.include_router(trends.router, prefix=API_PREFIX)
app.include_router(dashboard.router, prefix=API_PREFIX)
app.include_router(agents.router, prefix=API_PREFIX)
app.include_router(subscriptions.router, prefix=API_PREFIX)
app.include_router(studio.router, prefix=API_PREFIX)


@app.get("/health")
async def health_check():
    from apps.api.core.storage import storage_backend_label

    return {
        "status": "healthy",
        "env": settings.APP_ENV,
        "storage": storage_backend_label(),
        "mock_storage": settings.allow_mock_storage,
    }


@app.get("/")
async def root():
    return {
        "message": "Swappy API",
        "version": "1.0.0",
        "env": settings.APP_ENV,
    }


@app.get("/auth/callback")
async def oauth_frontend_callback_fallback(request: Request):
    """If a client lands on the API /auth/callback, bounce them to the Next.js app."""
    from fastapi.responses import RedirectResponse

    query = request.url.query
    target = f"{settings.FRONTEND_URL.rstrip('/')}/auth/callback"
    if query:
        target = f"{target}?{query}"
    return RedirectResponse(url=target, status_code=302)


@app.put("/mock-upload/{path:path}")
async def mock_upload(path: str, request: Request):
    """Development-only upload sink. Disabled on staging/ECS — use private S3."""
    import os

    from fastapi import HTTPException

    # Hard gate: never write into an ECS task filesystem in cloud environments.
    if not settings.is_development or not settings.allow_mock_storage:
        raise HTTPException(status_code=404, detail="Not found")

    parts = path.replace("\\", "/").split("/")
    if (
        not path
        or path.startswith("/")
        or path.startswith("\\")
        or any(p in ("", ".", "..") for p in parts)
    ):
        raise HTTPException(status_code=400, detail="Invalid upload path")

    root = os.path.abspath("local_uploads")
    local_path = os.path.abspath(os.path.join(root, path))
    if not local_path.startswith(root + os.sep) and local_path != root:
        raise HTTPException(status_code=400, detail="Invalid upload path")

    os.makedirs(os.path.dirname(local_path) or root, exist_ok=True)
    body = await request.body()
    if len(body) > 50 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Upload too large")
    with open(local_path, "wb") as f:
        f.write(body)
    return {"status": "ok", "path": path}
