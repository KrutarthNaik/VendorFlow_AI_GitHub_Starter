class RecommendationAgent:
    """Creates an evidence-backed explanation from validated comparison results."""
    def run(self, ranked_quotes: list[dict]) -> tuple[str, list[str]]:
        if not ranked_quotes:
            return "No recommendation can be made. Resolve policy failures or missing quote fields and run the analysis again.", ["No eligible quote met all starter policy checks."]
        best = ranked_quotes[0]
        risks = []
        if len(ranked_quotes) > 1 and best["score"] - ranked_quotes[1]["score"] < 3:
            risks.append("The top two vendors have similar scores; review the trade-offs before approval.")
        if best["delivery_days"] > 14:
            risks.append("Recommended vendor delivery time exceeds 14 days.")
        if best["warranty_months"] < 12:
            risks.append("Recommended vendor warranty is shorter than 12 months.")
        explanation = (
            f"{best['vendor_name']} is ranked first with a weighted score of {best['score']:.2f}/100. "
            f"Its quoted total is {best['currency']} {best['total_amount']:,.2f}, delivery is {best['delivery_days']} days, "
            f"and warranty is {best['warranty_months']} months. The score weights price (50%), specification fit (25%), "
            "delivery (15%) and warranty (10%). This is a decision-support recommendation and requires human approval."
        )
        return explanation, risks
