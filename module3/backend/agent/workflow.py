from functools import lru_cache
from typing import Literal

from langgraph.graph import END, START, StateGraph

from agent.nodes import (
    analyze_evidence,
    generate_report,
    investigate_anomaly,
    investigate_duplicate,
    investigate_price_increase,
    search_external_pricing,
    should_search_external,
    validate_detection,
    validate_report,
)
from agent.state import InvestigationState


def _route_detection(
    state: InvestigationState,
) -> Literal["anomaly", "duplicate", "price_increase"]:
    return state["detection_type"]  # type: ignore[return-value]


def _route_external_search(state: InvestigationState) -> Literal["search", "generate"]:
    return should_search_external(state)  # type: ignore[return-value]


@lru_cache(maxsize=1)
def get_investigation_graph():
    """Compile the independent, single-pass Module 3 investigation graph."""
    graph = StateGraph(InvestigationState)
    graph.add_node("validate_detection", validate_detection)
    graph.add_node("investigate_anomaly", investigate_anomaly)
    graph.add_node("investigate_duplicate", investigate_duplicate)
    graph.add_node("investigate_price_increase", investigate_price_increase)
    graph.add_node("analyze_evidence", analyze_evidence)
    graph.add_node("search_external_pricing", search_external_pricing)
    graph.add_node("generate_report", generate_report)
    graph.add_node("validate_report", validate_report)

    graph.add_edge(START, "validate_detection")
    graph.add_conditional_edges(
        "validate_detection",
        _route_detection,
        {
            "anomaly": "investigate_anomaly",
            "duplicate": "investigate_duplicate",
            "price_increase": "investigate_price_increase",
        },
    )
    graph.add_edge("investigate_anomaly", "analyze_evidence")
    graph.add_edge("investigate_duplicate", "analyze_evidence")
    graph.add_edge("investigate_price_increase", "analyze_evidence")
    graph.add_conditional_edges(
        "analyze_evidence",
        _route_external_search,
        {
            "search": "search_external_pricing",
            "generate": "generate_report",
        },
    )
    graph.add_edge("search_external_pricing", "generate_report")
    graph.add_edge("generate_report", "validate_report")
    graph.add_edge("validate_report", END)
    return graph.compile()
