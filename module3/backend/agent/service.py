import json
import uuid
from typing import Any, Dict

from sqlalchemy.orm import Session

from agent.workflow import get_investigation_graph
from database.models import InvestigationRecord
from schemas import InvestigationOut


def run_investigation(
    db: Session,
    detection_id: str,
    detection_type: str,
) -> InvestigationOut:
    initial_state: Dict[str, Any] = {
        "detection_id": detection_id,
        "requested_detection_type": detection_type,
        "audit_events": [],
    }
    result = get_investigation_graph().invoke(
        initial_state,
        config={"configurable": {"db": db}},
    )
    report_data = result.get("final_investigation_report")
    if not report_data:
        raise RuntimeError("The investigation graph did not return a validated report.")

    report_data["investigation_id"] = f"INV-{uuid.uuid4().hex[:16].upper()}"
    report = InvestigationOut.model_validate(report_data)
    audit_record = {
        "detection_id": detection_id,
        "detection_type": detection_type,
        "events": [*result.get("audit_events", []), "persisted_investigation_report"],
        "evidence_counts": {
            "transactions": len(report.evidence),
            "related_alerts": len(report.related_alerts),
            "public_sources": len(report.external_research),
        },
        "result_status": report.investigation_status,
    }
    record = InvestigationRecord(
        investigation_id=report.investigation_id,
        detection_id=detection_id,
        detection_type=detection_type,
        status=report.investigation_status,
        report_json=report.model_dump_json(),
        audit_json=json.dumps(audit_record),
    )
    try:
        db.add(record)
        db.commit()
        db.refresh(record)
    except Exception:
        db.rollback()
        raise
    return report


def get_investigation(
    db: Session,
    investigation_id: str,
) -> InvestigationOut | None:
    record = (
        db.query(InvestigationRecord)
        .filter(InvestigationRecord.investigation_id == investigation_id)
        .first()
    )
    if record is None:
        return None
    return InvestigationOut.model_validate_json(record.report_json)
