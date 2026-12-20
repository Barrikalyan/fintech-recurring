from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.routes.anomalies import router as anomalies_router
from app.api.routes.auth import router as auth_router
from app.api.routes.mandates import router as mandates_router
from app.api.routes.notifications import router as notifications_router
from app.api.routes.orchestrator import router as orchestrator_router
from app.api.routes.optimization import router as optimization_router
from app.api.routes.predictions import router as predictions_router
from app.api.routes.subscriptions import router as subscriptions_router
from app.api.routes.transactions import router as transactions_router
from app.config import Settings, settings
from app.core.exceptions import register_exception_handlers
from app.database import get_db


def create_app(app_settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    cfg = app_settings or settings

    application = FastAPI(
        title=cfg.app_name,
        version="0.2.0",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    register_exception_handlers(application)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(auth_router)
    application.include_router(transactions_router)
    application.include_router(subscriptions_router)
    application.include_router(predictions_router)
    application.include_router(anomalies_router)
    application.include_router(notifications_router)
    application.include_router(optimization_router)
    application.include_router(mandates_router)
    application.include_router(orchestrator_router)

    @application.get("/health", tags=["health"])
    def health_check(db: Session = Depends(get_db)) -> dict[str, str]:
        """Verify API and PostgreSQL database connectivity."""
        try:
            db.execute(text("SELECT 1"))
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database connectivity check failed.",
            ) from exc
        return {"status": "ok", "database": "connected"}

    return application


app = create_app()
