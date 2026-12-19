"""FastAPI entry point for the Smart Subscription Detection Engine (Module 2)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from config.settings import settings
from routes.notification_routes import router as notification_router
from routes.subscription_routes import router as subscription_router
from routes.transaction_routes import router as transaction_router
from services.reminder_scheduler import default_scheduler


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("smart_subscription_detection")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.store_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Starting %s v%s", settings.app_name, settings.app_version)
    default_scheduler.start()
    yield
    default_scheduler.stop()
    logger.info("Shutting down %s", settings.app_name)


app = FastAPI(
    title=settings.app_title,
    version=settings.app_version,
    description=settings.app_description,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    """Prevent internal stack traces or sensitive transaction data from leaking."""
    logger.error("Unhandled error: %s", type(exc).__name__)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "detail": "An unexpected internal error occurred while processing the request."
        },
    )


@app.get(
    "/",
    tags=["Health"],
    summary="API health check",
    description="Returns service status, version, persistence mode, and available endpoints.",
)
def health_check() -> dict:
    return {
        "status": "healthy",
        "service": settings.app_name,
        "version": settings.app_version,
        "module": "Module 2: Intelligent Recurring Payment and Subscription Detection Engine",
        "persistence": "local_json (repository interface ready for PostgreSQL)",
        "docs_url": "/docs",
        "endpoints": [
            "GET /",
            "POST /transactions/upload",
            "GET /transactions",
            "POST /subscriptions/detect",
            "GET /subscriptions",
            "GET /subscriptions/summary",
            "GET /subscriptions/{merchant}",
            "GET /notifications/preferences",
            "PUT /notifications/preferences",
            "GET /notifications/history",
            "GET /notifications/upcoming",
            "POST /notifications/test",
            "POST /notifications/check",
        ],
    }


app.include_router(transaction_router)
app.include_router(subscription_router)
app.include_router(notification_router)
