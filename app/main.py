from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.routes import router as api_router
from .container import ApplicationContainer, build_container

static_dir = Path(__file__).parent / "static"


def create_app(container: ApplicationContainer | None = None) -> FastAPI:
    services = container or build_container()
    services.db.initialize()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        services.db.initialize()
        application.state.container = services
        yield

    application = FastAPI(
        title="Sentinel RAG",
        description="Citation-grounded cyber analysis and educational lab workspace",
        version="0.2.0",
        lifespan=lifespan,
    )
    application.add_middleware(GZipMiddleware, minimum_size=800)
    application.state.container = services
    application.include_router(api_router)
    application.mount("/static", StaticFiles(directory=static_dir), name="static")

    @application.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
            "base-uri 'none'; frame-ancestors 'self'; form-action 'self'"
        )
        response.headers["X-Request-ID"] = request.headers.get(
            "X-Request-ID", str(uuid.uuid4())
        )
        return response

    @application.get("/", include_in_schema=False)
    async def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    return application


app = create_app()
