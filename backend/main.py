"""FastAPI application entry point for Image3D Studio.

The backend serves the API under ``/api`` and the static frontend from the
same server, so the app runs locally at http://127.0.0.1:8000 after one
command.
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.analysis_routes import router as analysis_router
from backend.api.export_routes import router as export_router
from backend.api.health_routes import router as health_router
from backend.api.material_routes import router as material_router
from backend.api.model_routes import router as model_router
from backend.api.project_routes import router as project_router
from backend.api.render_routes import router as render_router
from backend.api.surface_routes import router as surface_router
from backend.api.upload_routes import router as upload_router
from backend.config import API_PREFIX, APP_NAME, APP_VERSION, FRONTEND_DIR, get_settings
from backend.utils.file_manager import ensure_storage
from backend.utils.logger import get_logger, setup_logging

settings = get_settings()
setup_logging(settings.log_level)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Prepare local folders before the first request."""
    ensure_storage()
    logger.info("%s %s started on http://%s:%s", APP_NAME, APP_VERSION, settings.host, settings.port)
    yield
    logger.info("%s stopped", APP_NAME)


def create_app() -> FastAPI:
    """Build the FastAPI application."""
    app = FastAPI(
        title=APP_NAME,
        version=APP_VERSION,
        description="Convert 2D images into editable 3D models.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def unhandled_error(request: Request, exc: Exception) -> JSONResponse:
        """Return a readable error instead of a bare 500 with no detail."""
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "error": str(exc)},
        )

    app.include_router(health_router, prefix=API_PREFIX)
    app.include_router(upload_router, prefix=API_PREFIX)
    app.include_router(analysis_router, prefix=API_PREFIX)
    app.include_router(material_router, prefix=API_PREFIX)
    app.include_router(surface_router, prefix=API_PREFIX)
    app.include_router(model_router, prefix=API_PREFIX)
    app.include_router(project_router, prefix=API_PREFIX)
    app.include_router(render_router, prefix=API_PREFIX)
    app.include_router(export_router, prefix=API_PREFIX)

    # The frontend is served last, so API routes always win.
    if FRONTEND_DIR.is_dir():
        app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
    else:
        logger.warning("Frontend folder not found: %s", FRONTEND_DIR)

    return app


app = create_app()
