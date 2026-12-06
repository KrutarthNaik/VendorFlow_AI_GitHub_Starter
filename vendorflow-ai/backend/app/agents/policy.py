from datetime import date, datetime, timezone


def eligible_quotes(request, quotes) -> list:
    deadline_days = None
    if request.required_by:
        try:
            required_by = date.fromisoformat(request.required_by)
            deadline_days = (required_by - datetime.now(timezone.utc).date()).days
        except (TypeError, ValueError):
            deadline_days = -1

    return [
        quote for quote in quotes
        if quote.source_document_checked
        and not quote.needs_review
        and quote.currency == request.currency
        and quote.total_amount > 0
        and quote.total_amount <= request.budget_amount
        and (deadline_days is None or quote.delivery_days <= deadline_days)
    ]


def distinct_supplier_count(quotes) -> int:
    suppliers = {
        ("id", quote.supplier_id) if quote.supplier_id is not None
        else ("name", " ".join(quote.vendor_name.split()).casefold())
        for quote in quotes
    }
    return len(suppliers)


class ProcurementPolicyAgent:
    """Deterministic policy checks. LLM output never overrides these checks."""

    def run(self, request, quotes, minimum_supplier_count: int = 2) -> list[dict]:
        checks = []
        complete_quotes = [
            q for q in quotes
            if q.source_document_checked and not q.needs_review and q.total_amount > 0
        ]
        eligible = eligible_quotes(request, quotes)
        supplier_count = distinct_supplier_count(eligible)
        checks.append({"name": "minimum_quotes", "passed": len(complete_quotes) >= 2, "detail": f"Found {len(complete_quotes)} complete quote(s); at least 2 complete quotes are required."})
        checks.append({"name": "minimum_suppliers", "passed": supplier_count >= minimum_supplier_count, "detail": f"Found {supplier_count} distinct eligible supplier(s); at least {minimum_supplier_count} are required."})
        currency_ok = all(q.currency == request.currency for q in quotes)
        checks.append({"name": "currency_consistency", "passed": currency_ok, "detail": "All quotes use the request currency." if currency_ok else "One or more quotes use a different currency; convert or review before comparison."})
        complete = len(complete_quotes) >= 2
        checks.append({"name": "extraction_review", "passed": complete, "detail": "At least two complete quotes are available; incomplete quotes are excluded." if complete else "At least two complete quotes are needed; incomplete quotes are excluded until reviewed."})
        deadline_ok = not request.required_by or supplier_count >= minimum_supplier_count
        checks.append({"name": "delivery_deadline", "passed": deadline_ok, "detail": f"At least {minimum_supplier_count} distinct eligible suppliers can meet the required delivery date." if deadline_ok else f"Fewer than {minimum_supplier_count} distinct eligible suppliers can meet the required delivery date."})
        within_budget = any(q.total_amount <= request.budget_amount for q in complete_quotes)
        checks.append({"name": "budget_available", "passed": within_budget, "detail": "At least one quote is within the request budget." if within_budget else "No quote is within the approved budget."})
        valid_totals = len(complete_quotes) >= 2
        checks.append({"name": "positive_totals", "passed": valid_totals, "detail": "At least two complete quotes have positive totals." if valid_totals else "Not enough complete quotes with positive totals."})
        return checks
