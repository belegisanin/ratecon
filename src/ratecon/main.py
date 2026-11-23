"""FastAPI application factory."""

from fastapi import FastAPI

from ratecon.api.errors import register_error_handlers
from ratecon.api.health import health_router
from ratecon.api.middleware import RequestContextMiddleware
from ratecon.api.routes import router
from ratecon.config import get_settings
from ratecon.logging import configure_logging
from ratecon.schemas.public import SCHEMA_VERSION


def create_app() -> FastAPI:
    """Build the versioned extraction API application, plus an unversioned liveness route."""
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    app = FastAPI(title="ratecon", version=SCHEMA_VERSION)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(router)
    app.include_router(health_router)
    register_error_handlers(app)
    return app


app = create_app()
