"""FastAPI application factory."""

from fastapi import FastAPI

from ratecon.api.errors import register_error_handlers
from ratecon.api.routes import router
from ratecon.schemas.public import SCHEMA_VERSION


def create_app() -> FastAPI:
    """Build the versioned extraction API application."""
    app = FastAPI(title="ratecon", version=SCHEMA_VERSION)
    app.include_router(router)
    register_error_handlers(app)
    return app


app = create_app()
