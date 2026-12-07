"""Deterministic quotation discrepancy checks; findings are advisory, never approval gates."""
import re
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


def _decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None


def _name(value):
    return " ".join((value or "").casefold().split())


def _validity_date(text):
    if not text:
        return None
    match = re.search(
        r"(?:valid\s+(?:until|through|till|up\s+to)|expires?\s+(?:on|at)?)\s*[:\-]?\s*"
        r"(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
        text,
        re.IGNORECASE,
    )
    if not match:
        return None
    raw = match.group(1)
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%d/%m/%y", "%d-%m-%y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    return None


class QuotationRiskAgent:
    """Find explainable anomalies with Decimal comparisons and explicit evidence."""

    def run(self, quotes, request_currency=None, today=None):
        today = today or date.today()
        findings = []

        def add(kind, severity, quote, evidence, explanation, action):
            findings.append({
                "risk_type": kind,
                "severity": severity,
                "quote_id": getattr(quote, "id", None),
                "vendor_name": getattr(quote, "vendor_name", "Unknown supplier"),
                "evidence": evidence,
                "explanation": explanation,
                "corrective_action": action,
                "blocking": False,
            })

        complete_amounts = []
        for quote in quotes:
            fields = getattr(quote, "field_sources", {}) or {}
            missing = []
            for field, reported in (
                ("subtotal", "subtotal_reported"), ("tax_amount", "tax_amount_reported"),
                ("shipping_amount", "shipping_amount_reported"), ("total_amount", "total_amount_reported"),
            ):
                if not getattr(quote, reported, False) or fields.get(field) == "MISSING":
                    missing.append(field)
            for field in ("delivery_days", "warranty_months", "specification_match", "currency"):
                if fields.get(field) == "MISSING" or (field == "delivery_days" and not getattr(quote, field, 0)) or (field == "currency" and not getattr(quote, field, None)):
                    missing.append(field)
            if missing:
                add("missing_important_fields", "medium", quote, {"fields": missing},
                    "Important quotation values are missing or have not been verified.",
                    "Check the source document and complete the quotation review.")

            subtotal = _decimal(getattr(quote, "subtotal", None))
            tax = _decimal(getattr(quote, "tax_amount", None))
            shipping = _decimal(getattr(quote, "shipping_amount", None))
            total = _decimal(getattr(quote, "total_amount", None))
            if all(value is not None for value in (subtotal, tax, shipping, total)) and all(getattr(quote, name, False) for name in ("subtotal_reported", "tax_amount_reported", "shipping_amount_reported", "total_amount_reported")):
                component_total = subtotal + tax + shipping
                delta = abs(component_total - total)
                if delta > Decimal("0.01"):
                    add("component_total_mismatch", "high", quote,
                        {"subtotal": str(subtotal), "tax": str(tax), "shipping": str(shipping), "components_total": str(component_total), "quoted_total": str(total), "difference": str(delta)},
                        "Subtotal, tax and shipping do not add up to the stated total.",
                        "Verify the line items and stated total against the original quotation.")
                if total > 0 and getattr(quote, "currency", None):
                    complete_amounts.append((quote, total))

            if request_currency and getattr(quote, "currency", None) and quote.currency != request_currency:
                add("currency_inconsistency", "medium", quote,
                    {"request_currency": request_currency, "quotation_currency": quote.currency},
                    "Quotation currency differs from the purchase request currency.",
                    "Confirm the quoted currency and normalize amounts before comparing suppliers.")

            valid_until = _validity_date(getattr(quote, "extracted_text", ""))
            if valid_until and valid_until < today:
                add("expired_quotation", "high", quote, {"valid_until": valid_until.isoformat()},
                    f"The quotation explicitly states validity through {valid_until.isoformat()}, which has passed.",
                    "Request a current quotation or confirm an extension with the supplier.")

        # A repeated hash is evidence of a duplicate document; keep each affected quote visible.
        by_hash = defaultdict(list)
        for quote in quotes:
            digest = getattr(quote, "document_hash", None)
            if digest:
                by_hash[digest].append(quote)
        for digest, group in by_hash.items():
            if len(group) > 1:
                for quote in group:
                    add("duplicate_document", "high", quote, {"document_hash": digest, "quote_ids": [q.id for q in group]},
                        "The same source document is attached to more than one quotation.",
                        "Confirm whether the second entry is intentional; remove duplicate uploads if not.")

        # Flag repeated supplier identities, not suspected misconduct. Vendor IDs alone are not identity proof.
        identities = defaultdict(list)
        for quote in quotes:
            gstin = re.sub(r"\s+", "", getattr(quote, "supplier_gstin", "") or "").upper()
            identity = ("gstin", gstin) if gstin else ("name", _name(getattr(quote, "vendor_name", "")))
            if identity[1]:
                identities[identity].append(quote)
        for identity, group in identities.items():
            if len(group) > 1:
                for quote in group:
                    add("duplicate_supplier_identity", "low", quote,
                        {"identity_type": identity[0], "identity": identity[1], "quote_ids": [q.id for q in group]},
                        "Multiple quotations resolve to the same supplier identity.",
                        "Verify the supplier profile and ensure distinct supplier counts reflect the actual vendor.")

        comparable = [(q, amount) for q, amount in complete_amounts if not request_currency or q.currency == request_currency]
        if len(comparable) >= 3:
            ordered = sorted(amount for _, amount in comparable)
            mid = len(ordered) // 2
            median = ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / Decimal("2")
            if median > 0:
                for quote, amount in comparable:
                    deviation = abs(amount - median) / median
                    if deviation > Decimal("0.50"):
                        add("abnormal_price", "medium", quote,
                            {"amount": str(amount), "currency": quote.currency, "comparable_median": str(median), "deviation_percent": str((deviation * 100).quantize(Decimal("0.1")))},
                            "This complete quotation is more than 50% away from the comparable quotation median.",
                            "Recheck quantities, units and scope, then confirm the price with the supplier.")

        for attribute, kind, threshold in (("delivery_days", "delivery_inconsistency", 30), ("warranty_months", "warranty_inconsistency", 24)):
            values = [(q, _decimal(getattr(q, attribute, None))) for q in quotes]
            values = [(q, value) for q, value in values if value is not None and value >= 0 and (getattr(q, "field_sources", {}) or {}).get(attribute) != "MISSING"]
            if len(values) < 2:
                continue
            nums = sorted(value for _, value in values)
            mid = len(nums) // 2
            median = nums[mid] if len(nums) % 2 else (nums[mid - 1] + nums[mid]) / Decimal("2")
            for quote, value in values:
                if abs(value - median) >= Decimal(str(threshold)):
                    add(kind, "low", quote, {"value": str(value), "comparable_median": str(median)},
                        f"This {attribute.replace('_', ' ')} differs substantially from the other quotations.",
                        "Confirm the delivery or warranty commitment in writing before approval.")
        return findings
