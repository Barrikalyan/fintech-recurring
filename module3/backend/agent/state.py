from typing import Any, Dict, List, Optional, TypedDict


class InvestigationState(TypedDict, total=False):
    detection_id: str
    requested_detection_type: str
    detection_type: str
    detection_report: Dict[str, Any]
    transaction_evidence: List[Dict[str, Any]]
    subscription_evidence: Dict[str, Any]
    mandate_evidence: Dict[str, Any]
    related_alerts: List[Dict[str, Any]]
    external_search_evidence: List[Dict[str, Any]]
    investigation_findings: Dict[str, Any]
    missing_information: List[str]
    audit_events: List[str]
    final_investigation_report: Optional[Dict[str, Any]]
    error_information: Optional[str]
