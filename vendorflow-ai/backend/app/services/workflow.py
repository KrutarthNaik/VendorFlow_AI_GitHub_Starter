from typing import Any, TypedDict
from app.agents.policy import ProcurementPolicyAgent
from app.agents.comparison import VendorComparisonAgent
from app.agents.recommendation import RecommendationAgent
from app.agents.quotation_risk import QuotationRiskAgent

try:
    from langgraph.graph import END, StateGraph
except ImportError:  # Allows lightweight test/dev environments to use the sequential fallback.
    END = None
    StateGraph = None


class ProcurementState(TypedDict, total=False):
    request: Any
    quotes: list[Any]
    minimum_supplier_count: int
    policy_checks: list[dict]
    policy_passed: bool
    ranked_quotes: list[dict]
    explanation: str
    risks: list[str]
    risk_findings: list[dict]


class ProcurementWorkflow:
    """Explicit multi-agent procurement graph with a safe sequential fallback."""
    def __init__(self):
        self.policy_agent = ProcurementPolicyAgent()
        self.comparison_agent = VendorComparisonAgent()
        self.recommendation_agent = RecommendationAgent()
        self.quotation_risk_agent = QuotationRiskAgent()
        self.graph = self._build_graph() if StateGraph is not None else None

    def _policy_node(self, state: ProcurementState) -> dict:
        checks = self.policy_agent.run(
            state["request"],
            state["quotes"],
            state.get("minimum_supplier_count", 2),
        )
        return {"policy_checks": checks, "policy_passed": all(check["passed"] for check in checks)}

    def _comparison_node(self, state: ProcurementState) -> dict:
        ranked = self.comparison_agent.run(state["request"], state["quotes"]) if state.get("policy_passed") else []
        return {"ranked_quotes": ranked}

    def _recommendation_node(self, state: ProcurementState) -> dict:
        explanation, risks = self.recommendation_agent.run(state.get("ranked_quotes", []))
        return {"explanation": explanation, "risks": risks}

    def _quotation_risk_node(self, state: ProcurementState) -> dict:
        findings = self.quotation_risk_agent.run(state["quotes"], getattr(state["request"], "currency", None))
        return {"risk_findings": findings}

    def _build_graph(self):
        builder = StateGraph(ProcurementState)
        builder.add_node("policy_agent", self._policy_node)
        builder.add_node("comparison_agent", self._comparison_node)
        builder.add_node("recommendation_agent", self._recommendation_node)
        builder.add_node("quotation_risk_agent", self._quotation_risk_node)
        builder.set_entry_point("policy_agent")
        builder.add_edge("policy_agent", "comparison_agent")
        builder.add_edge("comparison_agent", "recommendation_agent")
        builder.add_edge("recommendation_agent", "quotation_risk_agent")
        builder.add_edge("quotation_risk_agent", END)
        return builder.compile()

    def run(self, request, quotes, minimum_supplier_count: int = 2):
        initial: ProcurementState = {
            "request": request,
            "quotes": quotes,
            "minimum_supplier_count": minimum_supplier_count,
        }
        if self.graph is not None:
            result = self.graph.invoke(initial)
        else:
            # Deterministic fallback keeps the MVP runnable if optional graph runtime is absent.
            checks = self.policy_agent.run(request, quotes, minimum_supplier_count)
            passed = all(check["passed"] for check in checks)
            ranked = self.comparison_agent.run(request, quotes) if passed else []
            explanation, risks = self.recommendation_agent.run(ranked)
            risk_findings = self.quotation_risk_agent.run(quotes, getattr(request, "currency", None))
            result = {"policy_checks": checks, "policy_passed": passed, "ranked_quotes": ranked, "explanation": explanation, "risks": risks, "risk_findings": risk_findings}
        return {key: result[key] for key in ["policy_checks", "policy_passed", "ranked_quotes", "explanation", "risks", "risk_findings"]}
