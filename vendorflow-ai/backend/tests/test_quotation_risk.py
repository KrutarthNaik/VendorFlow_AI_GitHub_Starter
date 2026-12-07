from datetime import date
from types import SimpleNamespace

from app.agents.quotation_risk import QuotationRiskAgent
from app.services.workflow import ProcurementWorkflow


def quote(quote_id, vendor, *, subtotal="100", tax="0", shipping="0", total="100", currency="INR", **overrides):
    value = {
        "id": quote_id,
        "vendor_name": vendor,
        "vendor_id": quote_id,
        "supplier_id": quote_id,
        "supplier_gstin": f"GSTIN{quote_id}",
        "document_hash": f"hash-{quote_id}",
        "currency": currency,
        "subtotal": subtotal,
        "tax_amount": tax,
        "shipping_amount": shipping,
        "total_amount": total,
        "subtotal_reported": True,
        "tax_amount_reported": True,
        "shipping_amount_reported": True,
        "total_amount_reported": True,
        "delivery_days": 10,
        "warranty_months": 12,
        "specification_match": 95,
        "field_sources": {},
        "extracted_text": "",
    }
    value.update(overrides)
    return SimpleNamespace(**value)


def test_normal_comparable_quotes_have_no_findings():
    findings = QuotationRiskAgent().run([
        quote(1, "Nova Systems", subtotal="1000", tax="100", shipping="20", total="1120"),
        quote(2, "BluePeak", subtotal="1050", tax="105", shipping="20", total="1175"),
    ], request_currency="INR", today=date(2026, 12, 7))
    assert findings == []


def test_incomplete_quote_is_reported_without_inventing_missing_values():
    incomplete = quote(
        1, "Nova Systems", tax="0", shipping="0", total="0",
        tax_amount_reported=False, shipping_amount_reported=False, total_amount_reported=False,
        field_sources={"tax_amount": "MISSING", "shipping_amount": "MISSING", "total_amount": "MISSING", "warranty_months": "MISSING"},
    )
    findings = QuotationRiskAgent().run([incomplete], request_currency="INR", today=date(2026, 12, 7))
    missing = next(item for item in findings if item["risk_type"] == "missing_important_fields")
    assert set(missing["evidence"]["fields"]) >= {"tax_amount", "shipping_amount", "total_amount", "warranty_months"}
    assert all(item["blocking"] is False for item in findings)
    assert all({"risk_type", "severity", "quote_id", "evidence", "explanation", "corrective_action"} <= set(item) for item in findings)


def test_anomalies_include_decimal_mismatch_duplicates_outlier_and_expiry():
    quotes = [
        quote(1, "Nova Systems", subtotal="1000", tax="100", shipping="0", total="1100", document_hash="same", supplier_gstin="GST-SHARED"),
        quote(2, "BluePeak", subtotal="1100", tax="110", shipping="0", total="1210", document_hash="same", supplier_gstin="GST-SHARED"),
        quote(3, "Currency vendor", subtotal="100", tax="0", shipping="0", total="100", currency="USD"),
        quote(4, "Other vendor", subtotal="3000", tax="1000", shipping="100", total="4500", delivery_days=100, warranty_months=48, extracted_text="Offer valid until 2025-01-01"),
    ]
    findings = QuotationRiskAgent().run(quotes, request_currency="INR", today=date(2026, 12, 7))
    types = {item["risk_type"] for item in findings}
    assert {
        "component_total_mismatch", "duplicate_document", "duplicate_supplier_identity",
        "abnormal_price", "currency_inconsistency", "delivery_inconsistency",
        "warranty_inconsistency", "expired_quotation",
    } <= types
    mismatch = next(item for item in findings if item["risk_type"] == "component_total_mismatch")
    assert mismatch["evidence"]["components_total"] == "4100"
    assert mismatch["evidence"]["quoted_total"] == "4500"
    assert all(item["blocking"] is False for item in findings)


def test_workflow_returns_risk_findings_separately_from_policy_checks():
    request = SimpleNamespace(currency="INR", budget_amount=1000, required_by=None, quantity=1)
    anomalous = quote(1, "Nova Systems", subtotal="100", tax="10", shipping="0", total="120")
    anomalous.subtotal, anomalous.tax_amount, anomalous.shipping_amount, anomalous.total_amount = 100.0, 10.0, 0.0, 120.0
    anomalous.source_document_checked = True
    anomalous.needs_review = False
    result = ProcurementWorkflow().run(request, [anomalous])
    assert result["policy_passed"] is False
    assert result["risk_findings"][0]["risk_type"] == "component_total_mismatch"
    assert result["risk_findings"][0]["blocking"] is False
