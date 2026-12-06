from app.agents.policy import eligible_quotes


class VendorComparisonAgent:
    """Explainable weighted scoring; calculations are deterministic."""
    WEIGHTS = {"price": 0.50, "specification": 0.25, "delivery": 0.15, "warranty": 0.10}

    def run(self, request, quotes) -> list[dict]:
        eligible = eligible_quotes(request, quotes)
        if not eligible:
            return []
        lowest_price = min(q.total_amount for q in eligible)
        fastest_delivery = min(max(q.delivery_days, 1) for q in eligible)
        max_warranty = max(max(q.warranty_months, 1) for q in eligible)
        results = []
        for quote in eligible:
            breakdown = {
                "price": round((lowest_price / quote.total_amount) * 100, 2),
                "specification": round(quote.specification_match, 2),
                "delivery": round((fastest_delivery / max(quote.delivery_days, 1)) * 100, 2),
                "warranty": round((quote.warranty_months / max_warranty) * 100, 2),
            }
            total = sum(breakdown[key] * self.WEIGHTS[key] for key in self.WEIGHTS)
            results.append({"quote_id": quote.id, "vendor_name": quote.vendor_name, "total_amount": quote.total_amount, "currency": quote.currency, "delivery_days": quote.delivery_days, "warranty_months": quote.warranty_months, "score": round(total, 2), "score_breakdown": breakdown, "eligible": True})
        return sorted(results, key=lambda item: item["score"], reverse=True)
