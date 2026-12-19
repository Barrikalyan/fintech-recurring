import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from agent.service import get_investigation, run_investigation
from database.db import get_db
from schemas import InvestigateRequest, InvestigationOut

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/agent", tags=["AI Investigation"])


@router.post("/investigate", response_model=InvestigationOut, status_code=status.HTTP_201_CREATED)
def investigate_detection(
    request: InvestigateRequest,
    db: Session = Depends(get_db),
):
    try:
        return run_investigation(db, request.detection_id, request.detection_type)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Investigation failed for detection %s", request.detection_id)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Investigation could not be completed. The original detection is unchanged.",
        ) from exc


@router.get("/investigations/{investigation_id}", response_model=InvestigationOut)
def retrieve_investigation(
    investigation_id: str,
    db: Session = Depends(get_db),
):
    report = get_investigation(db, investigation_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Investigation report was not found.",
        )
    return report
