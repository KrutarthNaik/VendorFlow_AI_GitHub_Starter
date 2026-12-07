from pathlib import Path
from io import BytesIO
import uuid
from datetime import datetime, timedelta, timezone
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db.database import Base, get_db
from app.db import models
from app.main import app
from app.core.config import settings
from app.agents.extraction import QuoteExtractionAgent
from app.agents.policy import eligible_quotes
from app.services.authentication import create_user_access_token, hash_password, initialize_bootstrap_admin, login_rate_limiter, verify_password
from app.services.document_storage import S3DocumentStorage

settings.auth_secret = "test-only-auth-secret-with-at-least-32-bytes"
engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
Base.metadata.create_all(bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db
client = TestClient(app)
with TestingSessionLocal() as db:
    test_admin = models.User(
        email="admin@example.test",
        full_name="Test Administrator",
        password_hash=hash_password("test-admin-password-123"),
        role="ADMIN",
    )
    db.add(test_admin)
    db.flush()
    admin_token = create_user_access_token(test_admin)
    db.commit()
client.headers.update({"Authorization": f"Bearer {admin_token}"})


def setup_request():
    response = client.post("/api/v1/purchase-requests", json={
        "title": "20 Business Laptops", "description": "16GB RAM, 512GB SSD",
        "category": "IT Equipment", "quantity": 20, "unit": "laptops",
        "budget_amount": 1350000, "currency": "INR"
    })
    assert response.status_code == 200
    return response.json()["id"]


def create_account(email: str, role: str):
    response = client.post("/api/v1/users", json={
        "email": email,
        "full_name": role.title(),
        "password": "secure-test-password-123",
        "role": role,
    })
    assert response.status_code == 201
    login = client.post("/api/v1/auth/login", json={
        "email": email,
        "password": "secure-test-password-123",
    })
    assert login.status_code == 200
    return login.json()["access_token"]


_workflow_approver_token = None


def approve_request(request_id: int, decision: str, comment: str = ""):
    global _workflow_approver_token
    if _workflow_approver_token is None:
        _workflow_approver_token = create_account(
            f"workflow-approver-{uuid.uuid4().hex}@example.test",
            "APPROVER",
        )
    return client.post(
        f"/api/v1/purchase-requests/{request_id}/approval",
        headers={"Authorization": f"Bearer {_workflow_approver_token}"},
        json={"decision": decision, "comment": comment},
    )


def upload(request_id: int, vendor: str, filename: str, token: str | None = None):
    path = Path(__file__).parents[2] / "sample_data" / "quotations" / filename
    with path.open("rb") as file:
        headers = {"Authorization": f"Bearer {token}"} if token else None
        return client.post(f"/api/v1/purchase-requests/{request_id}/quotes", data={"vendor_name": vendor}, files={"file": (filename, file, "text/plain")}, headers=headers)


def review_quote(request_id: int, quote: dict, token: str | None = None, **updates):
    payload = {
        "source_document_checked": True,
        "currency": quote["currency"] if quote["currency"] in {"INR", "USD", "EUR"} else "INR",
        "subtotal": quote["subtotal"],
        "tax_amount": quote["tax_amount"],
        "shipping_amount": quote["shipping_amount"],
        "total_amount": quote["total_amount"],
        "delivery_days": quote["delivery_days"],
        "warranty_months": quote["warranty_months"],
        "specification_match": quote["specification_match"],
        "gst_type": quote["gst_type"],
        "supplier_gstin": quote["supplier_gstin"] or "",
    }
    payload.update(updates)
    headers = {"Authorization": f"Bearer {token}"} if token else None
    return client.patch(
        f"/api/v1/purchase-requests/{request_id}/quotes/{quote['id']}/review",
        json=payload,
        headers=headers,
    )


def test_full_procurement_flow_requires_approval_before_po():
    request_id = setup_request()
    nova_quote = upload(request_id, "Nova Systems", "01_nova_systems.txt")
    bluepeak_quote = upload(request_id, "BluePeak Technologies", "02_bluepeak_technologies.txt")
    assert nova_quote.status_code == 200
    assert bluepeak_quote.status_code == 200
    assert nova_quote.json()["total_amount"] == 1274400
    assert nova_quote.json()["components_match_total"] is True
    assert bluepeak_quote.json()["total_amount"] == 1244000
    assert bluepeak_quote.json()["components_match_total"] is True
    before_review = client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    assert before_review.status_code == 200
    assert before_review.json()["quotes"] == []
    assert before_review.json()["policy_passed"] is False
    assert review_quote(request_id, nova_quote.json()).json()["source_document_checked"] is True
    assert review_quote(request_id, bluepeak_quote.json()).json()["source_document_checked"] is True
    analysis = client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    assert analysis.status_code == 200
    body = analysis.json()
    assert body["policy_passed"] is True
    assert body["status"] == "PENDING_APPROVAL"
    assert body["recommendation"]["recommended_quote_id"] is not None
    assert body["quotes"]
    assert all("quote_id" in ranked and "id" not in ranked for ranked in body["quotes"])

    po_before_approval = client.post(f"/api/v1/purchase-requests/{request_id}/purchase-order")
    assert po_before_approval.status_code == 409

    approval = approve_request(request_id, "APPROVED", "Looks good")
    assert approval.status_code == 200
    po_after_approval = client.post(f"/api/v1/purchase-requests/{request_id}/purchase-order")
    assert po_after_approval.status_code == 200
    assert po_after_approval.json()["status"] == "DRAFT"
    repeated_po = client.post(f"/api/v1/purchase-requests/{request_id}/purchase-order")
    assert repeated_po.status_code == 200
    assert repeated_po.json()["id"] == po_after_approval.json()["id"]
    assert repeated_po.json()["po_number"] == po_after_approval.json()["po_number"]
    assert client.post(f"/api/v1/purchase-requests/{request_id}/analyze").status_code == 409
    assert upload(request_id, "Late Vendor", "01_nova_systems.txt").status_code == 409
    assert review_quote(request_id, nova_quote.json()).status_code == 409


def test_extraction_distinguishes_total_from_subtotal_and_detects_currencies(monkeypatch):
    monkeypatch.setattr(settings, "use_llm", False)
    agent = QuoteExtractionAgent()
    text = "Sub-total: 100\nGrand total: 115\nDelivery: 5 days\nWarranty: 12 months\nMatch: 90%\nCurrency: EUR"
    extracted = agent.run(text, 1)
    assert extracted.total_amount == 115
    assert extracted.currency == "EUR"

    for symbol_or_code, expected in [
        ("₹", "INR"),
        ("Rs. ", "INR"),
        ("USD ", "USD"),
        ("US$", "USD"),
        ("€", "EUR"),
        ("EUR ", "EUR"),
    ]:
        result = agent.run(
            f"Subtotal: {symbol_or_code}100\nTotal: {symbol_or_code}115\nDelivery: 5 days\nWarranty: 12 months",
            1,
        )
        assert result.currency == expected

    unknown = agent.run(
        "Subtotal: CAD 100\nTotal: CAD 115\nDelivery: 5 days\nWarranty: 12 months",
        1,
    )
    assert unknown.currency == "XXX"
    assert "currency" in unknown.missing_fields
    assert unknown.needs_review
    ambiguous = agent.run(
        "Subtotal: $100\nTotal: $115\nDelivery: 5 days\nWarranty: 12 months",
        1,
    )
    assert ambiguous.currency == "XXX"


def test_purchase_request_rejects_unsupported_currency():
    response = client.post(
        "/api/v1/purchase-requests",
        json={
            "title": "Unsupported currency request",
            "quantity": 1,
            "budget_amount": 100,
            "currency": "CAD",
        },
    )
    assert response.status_code == 422


def test_unknown_currency_can_be_reviewed_and_corrected():
    request_id = setup_request()
    content = b"Subtotal: 100\nTotal: 115\nDelivery: 5 days\nWarranty: 12 months\nMatch: 90%\nCurrency: CAD"
    uploaded = client.post(
        f"/api/v1/purchase-requests/{request_id}/quotes",
        data={"vendor_name": "Unknown Currency Supplier"},
        files={"file": ("unknown-currency.txt", BytesIO(content), "text/plain")},
    )
    assert uploaded.status_code == 200
    quote = uploaded.json()
    assert quote["currency"] == "XXX"
    assert quote["needs_review"] is True
    assert quote["field_sources"]["currency"] == "MISSING"

    reviewed = review_quote(request_id, quote, currency="USD")
    assert reviewed.status_code == 200
    assert reviewed.json()["currency"] == "USD"
    assert reviewed.json()["needs_review"] is False


def test_quote_review_requires_confirmation_validates_and_audits_corrections():
    request_id = setup_request()
    uploaded = upload(request_id, "Nova Systems", "01_nova_systems.txt")
    assert uploaded.status_code == 200
    quote = uploaded.json()
    assert quote["source_document_checked"] is False
    assert quote["field_sources"]["subtotal"] == "EXTRACTED"
    source_document = client.get(
        f"/api/v1/purchase-requests/{request_id}/quotes/{quote['id']}/document"
    )
    assert source_document.status_code == 200
    assert b"Nova Systems" in source_document.content

    url = f"/api/v1/purchase-requests/{request_id}/quotes/{quote['id']}/review"
    payload = {
        "reviewer": "test.reviewer",
        "currency": quote["currency"],
        "subtotal": quote["subtotal"],
        "tax_amount": quote["tax_amount"],
        "shipping_amount": quote["shipping_amount"],
        "total_amount": quote["total_amount"],
        "delivery_days": quote["delivery_days"],
        "warranty_months": quote["warranty_months"],
        "specification_match": quote["specification_match"],
        "gst_type": quote["gst_type"],
        "supplier_gstin": "",
    }
    missing_confirmation = client.patch(url, json=payload)
    assert missing_confirmation.status_code == 422
    invalid_amount = client.patch(url, json={**payload, "source_document_checked": True, "tax_amount": -1})
    assert invalid_amount.status_code == 422

    corrected_tax = quote["tax_amount"] + 100
    reviewed = client.patch(
        url,
        json={**payload, "source_document_checked": True, "tax_amount": corrected_tax},
    )
    assert reviewed.status_code == 200
    saved = reviewed.json()
    assert saved["tax_amount"] == corrected_tax
    assert saved["field_sources"]["tax_amount"] == "MANUAL"
    assert saved["source_document_checked"] is True
    assert saved["source_checked_by"] == "admin@example.test"
    assert saved["source_checked_at"]
    assert saved["components_match_total"] is False
    assert saved["needs_review"] is False

    audit = client.get(f"/api/v1/purchase-requests/{request_id}/audit")
    assert audit.status_code == 200
    assert any(event["event_type"] == "QUOTE_REVIEWED" and event["actor"] == "admin@example.test" for event in audit.json())


def test_s3_document_storage_upload_and_authenticated_stream(monkeypatch):
    class FakeStreamingBody:
        def __init__(self, content: bytes):
            self.stream = BytesIO(content)
            self.closed = False

        def iter_chunks(self, chunk_size: int):
            while True:
                chunk = self.stream.read(chunk_size)
                if not chunk:
                    break
                yield chunk

        def close(self):
            self.closed = True
            self.stream.close()

    class FakeS3Client:
        def __init__(self):
            self.objects = {}
            self.put_arguments = None
            self.response_body = None

        def put_object(self, **kwargs):
            self.put_arguments = kwargs
            self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"]

        def get_object(self, Bucket, Key):
            self.response_body = FakeStreamingBody(self.objects[(Bucket, Key)])
            return {"Body": self.response_body}

    fake_client = FakeS3Client()
    storage = S3DocumentStorage(
        bucket="vendorflow-test",
        region="us-east-1",
        prefix="test",
        client=fake_client,
    )
    monkeypatch.setattr("app.api.routes.get_document_storage", lambda locator=None: storage)

    request_id = setup_request()
    uploaded = upload(request_id, "S3 Test Supplier", "01_nova_systems.txt")
    assert uploaded.status_code == 200
    with TestingSessionLocal() as db:
        saved_quote = db.query(models.Quote).filter_by(id=uploaded.json()["id"]).one()
        assert saved_quote.storage_path.startswith("s3://vendorflow-test/test/")

    put_arguments = fake_client.put_arguments
    assert put_arguments["ServerSideEncryption"] == "AES256"
    assert put_arguments["ContentType"] == "text/plain; charset=utf-8"
    assert "ACL" not in put_arguments

    source_url = f"/api/v1/purchase-requests/{request_id}/quotes/{uploaded.json()['id']}/document"
    downloaded = client.get(source_url)
    assert downloaded.status_code == 200
    assert b"Nova Systems" in downloaded.content
    assert fake_client.response_body.closed is True
    assert TestClient(app).get(source_url).status_code == 401


def test_analysis_requires_two_quotes():
    request_id = setup_request()
    response = client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    assert response.status_code == 400


def test_analysis_and_approval_require_two_distinct_eligible_suppliers():
    request_id = setup_request()
    quotes = [
        upload(request_id, "Same Supplier", "01_nova_systems.txt").json(),
        upload(request_id, "Same Supplier", "02_bluepeak_technologies.txt").json(),
    ]
    assert all(review_quote(request_id, quote).status_code == 200 for quote in quotes)

    analysis = client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    assert analysis.status_code == 200
    result = analysis.json()
    assert result["policy_passed"] is False
    assert result["status"] == "NEEDS_REVIEW"
    assert next(check for check in result["policy_checks"] if check["name"] == "minimum_suppliers")["passed"] is False

    with TestingSessionLocal() as db:
        request = db.query(models.PurchaseRequest).filter_by(id=request_id).one()
        request.status = "PENDING_APPROVAL"
        request.recommendation.policy_passed = True
        db.commit()
    approval = approve_request(request_id, "APPROVED")
    assert approval.status_code == 409


def test_required_delivery_date_excludes_late_suppliers():
    request_id = setup_request()
    with TestingSessionLocal() as db:
        request = db.query(models.PurchaseRequest).filter_by(id=request_id).one()
        request.required_by = (datetime.now(timezone.utc).date() + timedelta(days=5)).isoformat()
        db.commit()
    quotes = [
        upload(request_id, "Timely Supplier", "01_nova_systems.txt").json(),
        upload(request_id, "Late Supplier", "02_bluepeak_technologies.txt").json(),
    ]
    assert review_quote(request_id, quotes[0], delivery_days=3).status_code == 200
    assert review_quote(request_id, quotes[1], delivery_days=10).status_code == 200

    analysis = client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    assert analysis.status_code == 200
    result = analysis.json()
    assert result["policy_passed"] is False
    assert next(check for check in result["policy_checks"] if check["name"] == "delivery_deadline")["passed"] is False
    with TestingSessionLocal() as db:
        request = db.query(models.PurchaseRequest).filter_by(id=request_id).one()
        eligible = eligible_quotes(request, request.quotes)
        assert [quote.vendor_name for quote in eligible] == ["Timely Supplier"]


def test_rejected_request_cannot_be_analyzed_or_modified():
    request_id = setup_request()
    quotes = [
        upload(request_id, "Nova Systems", "01_nova_systems.txt").json(),
        upload(request_id, "BluePeak Technologies", "02_bluepeak_technologies.txt").json(),
    ]
    assert all(review_quote(request_id, quote).status_code == 200 for quote in quotes)
    assert client.post(f"/api/v1/purchase-requests/{request_id}/analyze").status_code == 200
    rejected = approve_request(request_id, "REJECTED")
    assert rejected.status_code == 200
    assert client.post(f"/api/v1/purchase-requests/{request_id}/analyze").status_code == 409
    assert upload(request_id, "Another Supplier", "01_nova_systems.txt").status_code == 409
    assert review_quote(request_id, quotes[0]).status_code == 409


def test_analytics_summarizes_reviewed_quotes_and_filters_request_dates():
    request_id = setup_request()
    with TestingSessionLocal() as db:
        request = db.query(models.PurchaseRequest).filter_by(id=request_id).one()
        request.created_at = datetime(2024, 6, 15, 12, 0, tzinfo=timezone.utc)
        db.commit()
    quotes = [
        upload(request_id, "Nova Systems", "01_nova_systems.txt").json(),
        upload(request_id, "BluePeak Technologies", "02_bluepeak_technologies.txt").json(),
    ]
    for quote in quotes:
        assert review_quote(request_id, quote).status_code == 200
    analysis = client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    assert analysis.status_code == 200

    filtered = client.get("/api/v1/analytics", params={
        "start_date": "2024-06-15",
        "end_date": "2024-06-15",
    })
    assert filtered.status_code == 200
    result = filtered.json()
    assert result["requests"]["total"] == 1
    assert {"status": "PENDING_APPROVAL", "count": 1} in result["requests"]["by_status"]
    assert result["spend_by_currency"] == [{
        "currency": "INR",
        "request_count": 1,
        "budget_total": 1350000,
        "recommended_total": next(
            quote["total_amount"]
            for quote in quotes
            if quote["id"] == analysis.json()["recommendation"]["recommended_quote_id"]
        ),
        "recommended_count": 1,
        "without_recommendation_count": 0,
    }]
    assert result["average_potential_savings_percent"] == 1.2
    assert result["requests_with_savings_comparison"] == 1
    assert result["supplier_performance"]["review_count"] == 0

    invalid_range = client.get("/api/v1/analytics", params={
        "start_date": "2024-06-16",
        "end_date": "2024-06-15",
    })
    assert invalid_range.status_code == 422


def test_analytics_requires_authentication():
    unauthenticated = TestClient(app)
    assert unauthenticated.get("/api/v1/analytics").status_code == 401


def test_request_location_and_supplier_reported_gst_breakdown():
    response = client.post("/api/v1/purchase-requests", json={
        "title": "GST breakdown check",
        "quantity": 1,
        "budget_amount": 2000000,
        "currency": "INR",
        "delivery_state": "Maharashtra",
        "delivery_pincode": "400001",
    })
    assert response.status_code == 200
    request_id = response.json()["id"]
    assert response.json()["delivery_state"] == "Maharashtra"
    assert response.json()["delivery_pincode"] == "400001"

    path = Path(__file__).parents[2] / "sample_data" / "quotations" / "01_nova_systems.txt"
    with path.open("rb") as file:
        uploaded = client.post(
            f"/api/v1/purchase-requests/{request_id}/quotes",
            data={
                "vendor_name": "GST Test Supplier",
                "supplier_gstin": "27ABCDE1234F1Z5",
                "gst_type": "CGST_SGST",
                "tax_amount_override": "200000",
                "shipping_amount_override": "10000",
            },
            files={"file": (path.name, file, "text/plain")},
        )
    assert uploaded.status_code == 200
    quote = uploaded.json()
    assert quote["supplier_gstin"] == "27ABCDE1234F1Z5"
    assert quote["gst_type"] == "CGST_SGST"
    assert quote["subtotal"] == 1080000
    assert quote["subtotal_reported"] is True
    assert quote["tax_amount"] == 200000
    assert quote["tax_amount_reported"] is True
    assert quote["shipping_amount"] == 10000
    assert quote["shipping_amount_reported"] is True
    assert quote["total_amount"] == 1274400
    assert quote["total_amount_reported"] is True
    assert quote["components_match_total"] is False

    invalid_gstin_path = Path(__file__).parents[2] / "sample_data" / "quotations" / "01_nova_systems.txt"
    with invalid_gstin_path.open("rb") as file:
        invalid_gstin = client.post(
            f"/api/v1/purchase-requests/{request_id}/quotes",
            data={"vendor_name": "GST Invalid", "supplier_gstin": "NOT-A-GSTIN"},
            files={"file": (invalid_gstin_path.name, file, "text/plain")},
        )
    assert invalid_gstin.status_code == 422

    invalid_pin = client.post("/api/v1/purchase-requests", json={
        "title": "Invalid PIN check",
        "quantity": 1,
        "budget_amount": 1000,
        "delivery_pincode": "12345",
    })
    assert invalid_pin.status_code == 422


def test_missing_supplier_cost_components_are_flagged(tmp_path):
    request_id = setup_request()
    path = tmp_path / "quote.txt"
    path.write_text(
        "SUBTOTAL: 100000\nTOTAL: 100000\nDELIVERY: 5 days\nWARRANTY: 12 months\nSPECIFICATION MATCH: 90%",
        encoding="utf-8",
    )
    with path.open("rb") as file:
        uploaded = client.post(
            f"/api/v1/purchase-requests/{request_id}/quotes",
            data={"vendor_name": "Missing Tax Supplier", "gst_type": "UNSPECIFIED"},
            files={"file": (path.name, file, "text/plain")},
        )
    assert uploaded.status_code == 200
    quote = uploaded.json()
    assert quote["tax_amount_reported"] is False
    assert quote["shipping_amount_reported"] is False
    assert quote["total_amount"] == 100000
    assert quote["components_match_total"] is None
    assert "tax_amount" in quote["missing_fields"]
    assert "shipping_amount" in quote["missing_fields"]
    assert quote["needs_review"] is True


def test_health_endpoint():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_bootstrap_admin_comes_from_backend_settings(monkeypatch):
    bootstrap_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=bootstrap_engine)
    bootstrap_session = sessionmaker(bind=bootstrap_engine)()
    monkeypatch.setattr(settings, "auth_secret", "bootstrap-test-secret-with-at-least-32-bytes")
    monkeypatch.setattr(settings, "auth_bootstrap_admin_email", "first.admin@example.test")
    monkeypatch.setattr(settings, "auth_bootstrap_admin_name", "Initial Administrator")
    monkeypatch.setattr(settings, "auth_bootstrap_admin_password", "secure-initial-password")
    try:
        initialize_bootstrap_admin(bootstrap_session)
        initialize_bootstrap_admin(bootstrap_session)
        admin = bootstrap_session.query(models.User).one()
        assert admin.email == "first.admin@example.test"
        assert admin.role == "ADMIN"
        assert verify_password("secure-initial-password", admin.password_hash)
    finally:
        bootstrap_session.close()
        bootstrap_engine.dispose()


def test_auth_migration_preserves_existing_users_and_maps_legacy_roles(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy.sqlite"
    legacy_engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    with legacy_engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email VARCHAR(254) NOT NULL, "
            "password_hash VARCHAR(256) NOT NULL, role VARCHAR(24) NOT NULL)"
        ))
        connection.execute(text(
            "INSERT INTO users (id, email, password_hash, role) "
            "VALUES (1, 'legacy@example.test', 'existing-hash', 'REVIEWER')"
        ))

    monkeypatch.setattr(settings, "database_url", f"sqlite:///{database_path.as_posix()}")
    alembic_config = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    command.upgrade(alembic_config, "head")

    with legacy_engine.connect() as connection:
        user = connection.execute(text(
            "SELECT email, password_hash, role, full_name, is_active, token_version, created_at "
            "FROM users WHERE id = 1"
        )).one()
        assert user.email == "legacy@example.test"
        assert user.password_hash == "existing-hash"
        assert user.role == "REQUESTER"
        assert user.full_name == "Legacy user"
        assert bool(user.is_active)
        assert user.token_version == 0
        assert user.created_at is not None
    assert inspect(legacy_engine).has_table("procurement_settings")


def test_login_rate_limit_blocks_repeated_bad_passwords():
    login_rate_limiter.clear()
    endpoint = "/api/v1/auth/login"
    payload = {"email": "admin@example.test", "password": "wrong-password"}

    responses = [client.post(endpoint, json=payload) for _ in range(settings.auth_login_rate_limit_attempts - 1)]
    assert all(response.status_code == 401 for response in responses)

    limited = client.post(endpoint, json=payload)
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0

    valid_password_while_limited = client.post(endpoint, json={
        "email": "admin@example.test",
        "password": "test-admin-password-123",
    })
    assert valid_password_while_limited.status_code == 429
    login_rate_limiter.clear()


def test_authentication_and_role_permissions_are_enforced():
    unauthenticated = TestClient(app)
    assert unauthenticated.get("/api/v1/purchase-requests").status_code == 401
    assert unauthenticated.get("/api/v1/health").status_code == 200
    assert client.post("/api/v1/auth/login", json={
        "email": "admin@example.test",
        "password": "incorrect-password",
    }).status_code == 401

    requester_token = create_account(f"requester-{uuid.uuid4().hex}@example.test", "REQUESTER")
    second_requester_token = create_account(f"second-requester-{uuid.uuid4().hex}@example.test", "REQUESTER")
    approver_token = create_account(f"approver-{uuid.uuid4().hex}@example.test", "APPROVER")

    request_result = client.post(
        "/api/v1/purchase-requests",
        headers={"Authorization": f"Bearer {requester_token}"},
        json={
            "title": "Authorization check",
            "quantity": 1,
            "budget_amount": 2000000,
            "currency": "INR",
        },
    )
    assert request_result.status_code == 200
    request_id = request_result.json()["id"]

    assert client.post(
        "/api/v1/purchase-requests",
        headers={"Authorization": f"Bearer {approver_token}"},
        json={"title": "Forbidden request", "quantity": 1, "budget_amount": 1000},
    ).status_code == 403
    assert client.get(
        f"/api/v1/purchase-requests/{request_id}",
        headers={"Authorization": f"Bearer {second_requester_token}"},
    ).status_code == 404
    assert client.get(
        "/api/v1/purchase-requests",
        headers={"Authorization": f"Bearer {second_requester_token}"},
    ).json() == []
    assert client.post(
        f"/api/v1/purchase-requests/{request_id}/analyze",
        headers={"Authorization": f"Bearer {approver_token}"},
    ).status_code == 403
    assert client.post(
        f"/api/v1/purchase-requests/{request_id}/approval",
        headers={"Authorization": f"Bearer {requester_token}"},
        json={"decision": "APPROVED", "approver": "forged@example.test"},
    ).status_code == 403
    assert client.get(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {requester_token}"},
    ).status_code == 403
    assert client.get(
        "/api/v1/procurement-settings",
        headers={"Authorization": f"Bearer {requester_token}"},
    ).status_code == 403
    assert client.post(
        "/api/v1/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": f"invalid-role-{uuid.uuid4().hex}@example.test",
            "full_name": "Invalid Role",
            "password": "secure-test-password-123",
            "role": "REVIEWER",
        },
    ).status_code == 422
    assert client.put(
        "/api/v1/procurement-settings",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"minimum_supplier_count": 3},
    ).json()["minimum_supplier_count"] == 3
    assert client.put(
        "/api/v1/procurement-settings",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"minimum_supplier_count": 2},
    ).status_code == 200

    quotes = [
        upload(request_id, "Nova Systems", "01_nova_systems.txt", requester_token).json(),
        upload(request_id, "BluePeak Technologies", "02_bluepeak_technologies.txt", requester_token).json(),
    ]
    assert client.get(
        f"/api/v1/purchase-requests/{request_id}/quotes/{quotes[0]['id']}/document",
        headers={"Authorization": f"Bearer {second_requester_token}"},
    ).status_code == 404
    assert client.get(
        f"/api/v1/purchase-requests/{request_id}/audit",
        headers={"Authorization": f"Bearer {second_requester_token}"},
    ).status_code == 404
    assert all(
        review_quote(request_id, quote, requester_token).status_code == 200
        for quote in quotes
    )
    analysis = client.post(
        f"/api/v1/purchase-requests/{request_id}/analyze",
        headers={"Authorization": f"Bearer {requester_token}"},
    )
    assert analysis.status_code == 200
    approval = client.post(
        f"/api/v1/purchase-requests/{request_id}/approval",
        headers={"Authorization": f"Bearer {approver_token}"},
        json={"decision": "APPROVED", "approver": "forged@example.test"},
    )
    assert approval.status_code == 200
    events = client.get(
        f"/api/v1/purchase-requests/{request_id}/audit",
        headers={"Authorization": f"Bearer {approver_token}"},
    ).json()
    assert any(event["event_type"] == "APPROVAL_GRANTED" and event["actor"].startswith("approver-") for event in events)

    requester_email = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {requester_token}"},
    ).json()["email"]
    assert client.post(
        "/api/v1/auth/password",
        headers={"Authorization": f"Bearer {requester_token}"},
        json={"current_password": "wrong-password", "new_password": "another-secure-password"},
    ).status_code == 400
    password_change = client.post(
        "/api/v1/auth/password",
        headers={"Authorization": f"Bearer {requester_token}"},
        json={"current_password": "secure-test-password-123", "new_password": "another-secure-password"},
    )
    assert password_change.status_code == 200
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {requester_token}"},
    ).status_code == 401
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {password_change.json()['access_token']}"},
    ).json()["email"] == requester_email
    logout = client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {password_change.json()['access_token']}"},
    )
    assert logout.status_code == 200
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {password_change.json()['access_token']}"},
    ).status_code == 401


def test_creator_cannot_self_approve_even_with_admin_permissions():
    request_id = setup_request()
    response = client.post(
        f"/api/v1/purchase-requests/{request_id}/approval",
        json={"decision": "APPROVED"},
    )
    assert response.status_code == 403


def test_supplier_directory_includes_profiles_without_performance_reviews():
    response = client.get("/api/v1/suppliers")
    assert response.status_code == 200
    assert len(response.json()) >= 2
    assert all(supplier["order_count"] == 0 for supplier in response.json())


def test_supplier_profile_links_quote_across_name_variants_and_rename():
    created = client.post("/api/v1/suppliers", json={
        "name": "Northwind Traders",
        "contact_name": "A. Buyer",
        "email": "buyer@example.com",
        "phone": "+1 555 0100",
        "notes": "Preferred supplier",
    })
    assert created.status_code == 200
    supplier = created.json()

    duplicate = client.post("/api/v1/suppliers", json={"name": "  NORTHWIND   TRADERS "})
    assert duplicate.status_code == 409
    invalid_email = client.post("/api/v1/suppliers", json={"name": "Another Supplier", "email": "not-an-email"})
    assert invalid_email.status_code == 422

    request_id = setup_request()
    path = Path(__file__).parents[2] / "sample_data" / "quotations" / "01_nova_systems.txt"
    with path.open("rb") as file:
        uploaded = client.post(
            f"/api/v1/purchase-requests/{request_id}/quotes",
            data={"supplier_id": str(supplier["id"]), "vendor_name": "Northwind Trading Group"},
            files={"file": (path.name, file, "text/plain")},
        )
    assert uploaded.status_code == 200
    assert uploaded.json()["supplier_id"] == supplier["id"]
    assert uploaded.json()["vendor_name"] == "Northwind Traders"

    updated = client.patch(f"/api/v1/suppliers/{supplier['id']}", json={
        "name": "Northwind Group",
        "contact_name": "A. Buyer",
        "email": "buyer@example.com",
        "phone": "+1 555 0100",
        "notes": "Updated profile",
    })
    assert updated.status_code == 200
    assert updated.json()["id"] == supplier["id"]
    assert updated.json()["name"] == "Northwind Group"
    quote = client.get(f"/api/v1/purchase-requests/{request_id}").json()["quotes"][0]
    assert quote["supplier_id"] == supplier["id"]
    assert quote["vendor_name"] == "Northwind Group"
    assert client.get(f"/api/v1/suppliers/{supplier['id']}").json()["notes"] == "Updated profile"
    history = client.get(f"/api/v1/suppliers/{supplier['id']}/performance")
    assert history.status_code == 200
    assert history.json()["id"] == supplier["id"]
    assert history.json()["order_count"] == 0


def test_supplier_performance_is_recorded_once_and_summarized():
    request_id = setup_request()
    quotes = [
        upload(request_id, "Nova Systems", "01_nova_systems.txt").json(),
        upload(request_id, "BluePeak Technologies", "02_bluepeak_technologies.txt").json(),
    ]
    for quote in quotes:
        assert review_quote(request_id, quote).status_code == 200
    assert client.post(f"/api/v1/purchase-requests/{request_id}/analyze").status_code == 200
    assert approve_request(request_id, "APPROVED").status_code == 200
    po = client.post(f"/api/v1/purchase-requests/{request_id}/purchase-order").json()

    payload = {
        "order_fulfilled": True,
        "on_time": True,
        "specification_matched": False,
        "quality_rating": 4,
        "notes": "One item needed replacement.",
    }
    recorded = client.post(f"/api/v1/purchase-orders/{po['id']}/performance", json=payload)
    assert recorded.status_code == 200
    assert recorded.json()["vendor_name"] == po["vendor_name"]
    assert client.post(f"/api/v1/purchase-orders/{po['id']}/performance", json=payload).status_code == 409

    summary = client.get("/api/v1/suppliers/performance", params={"vendor_name": po["vendor_name"]})
    assert summary.status_code == 200
    assert summary.json()["order_count"] == 1
    assert summary.json()["on_time_rate"] == 100
    assert summary.json()["specification_match_rate"] == 0
    assert summary.json()["average_quality_rating"] == 4
    assert len(summary.json()["reviews"]) == 1
    profile_history = client.get(f"/api/v1/suppliers/{po['supplier_id']}/performance")
    assert profile_history.status_code == 200
    assert profile_history.json()["reviews"][0]["supplier_id"] == po["supplier_id"]

    second_request = setup_request()
    second_quotes = [
        upload(second_request, po["vendor_name"].swapcase(), "01_nova_systems.txt").json(),
        upload(second_request, "Second distinct supplier", "02_bluepeak_technologies.txt").json(),
    ]
    for quote in second_quotes:
        assert review_quote(second_request, quote).status_code == 200
    assert client.post(f"/api/v1/purchase-requests/{second_request}/analyze").status_code == 200
    assert approve_request(second_request, "APPROVED").status_code == 200
    second_po = client.post(f"/api/v1/purchase-requests/{second_request}/purchase-order").json()
    assert second_po["vendor_name"].casefold() == po["vendor_name"].casefold()
    second_payload = {**payload, "on_time": False, "specification_matched": True, "quality_rating": 2}
    assert client.post(f"/api/v1/purchase-orders/{second_po['id']}/performance", json=second_payload).status_code == 200

    directory = client.get("/api/v1/suppliers")
    assert directory.status_code == 200
    vendor_entries = [item for item in directory.json() if item["vendor_name"].casefold() == po["vendor_name"].casefold()]
    assert len(vendor_entries) == 1
    assert vendor_entries[0]["order_count"] == 2
    assert vendor_entries[0]["on_time_rate"] == 50
    assert vendor_entries[0]["specification_match_rate"] == 50
    assert vendor_entries[0]["average_quality_rating"] == 3
def test_supplier_performance_requires_fulfillment_and_valid_rating():
    request_id = setup_request()
    quotes = [
        upload(request_id, "Nova Systems", "01_nova_systems.txt").json(),
        upload(request_id, "BluePeak Technologies", "02_bluepeak_technologies.txt").json(),
    ]
    for quote in quotes:
        assert review_quote(request_id, quote).status_code == 200
    client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    approve_request(request_id, "APPROVED")
    po = client.post(f"/api/v1/purchase-requests/{request_id}/purchase-order").json()

    base_payload = {"order_fulfilled": True, "on_time": True, "specification_matched": True}
    not_fulfilled = client.post(f"/api/v1/purchase-orders/{po['id']}/performance", json={**base_payload, "order_fulfilled": False})
    invalid_rating = client.post(f"/api/v1/purchase-orders/{po['id']}/performance", json={**base_payload, "quality_rating": 6})
    missing_order = client.post("/api/v1/purchase-orders/99999/performance", json=base_payload)
    assert not_fulfilled.status_code == 422
    assert invalid_rating.status_code == 422
    assert missing_order.status_code == 404


def test_purchase_request_update_filters_cancel_delete_and_audit():
    request_id = setup_request()
    payload = {
        "title": "Updated laptop request", "description": "Updated requirements",
        "category": "IT Equipment", "quantity": 22, "unit": "laptops",
        "budget_amount": 1400000, "currency": "INR", "required_by": None,
        "delivery_state": None, "delivery_pincode": None,
    }
    updated = client.patch(f"/api/v1/purchase-requests/{request_id}", json=payload)
    assert updated.status_code == 200
    assert updated.json()["title"] == payload["title"]
    assert client.get("/api/v1/purchase-requests", params={"search": "Updated laptop", "category": "IT Equipment"}).json()[0]["id"] == request_id
    assert all(item["id"] != request_id for item in client.get("/api/v1/purchase-requests", params={"status": "NEEDS_REVIEW"}).json())
    events = client.get(f"/api/v1/purchase-requests/{request_id}/audit").json()
    assert any(event["event_type"] == "REQUEST_UPDATED" and event["actor"] == "admin@example.test" for event in events)

    cancelled = client.post(f"/api/v1/purchase-requests/{request_id}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "CANCELLED"
    assert client.patch(f"/api/v1/purchase-requests/{request_id}", json=payload).status_code == 409
    assert client.post(f"/api/v1/purchase-requests/{request_id}/archive").status_code == 409
    assert any(event["event_type"] == "REQUEST_CANCELLED" for event in client.get(f"/api/v1/purchase-requests/{request_id}/audit").json())

    unused_id = setup_request()
    assert client.delete(f"/api/v1/purchase-requests/{unused_id}").status_code == 204
    assert client.get(f"/api/v1/purchase-requests/{unused_id}").status_code == 404


def test_quote_text_delete_and_recommendation_invalidation_history():
    request_id = setup_request()
    quote_response = upload(request_id, "Nova Systems", "01_nova_systems.txt")
    assert quote_response.status_code == 200
    quote = quote_response.json()
    details = client.get(f"/api/v1/purchase-requests/{request_id}").json()
    assert "Nova Systems" in details["quotes"][0]["extracted_text"]
    zero_subtotal_review = review_quote(request_id, quote, subtotal=0)
    assert zero_subtotal_review.status_code == 200
    assert zero_subtotal_review.json()["needs_review"] is True
    removed = client.delete(f"/api/v1/purchase-requests/{request_id}/quotes/{quote['id']}")
    assert removed.status_code == 204
    assert client.get(f"/api/v1/purchase-requests/{request_id}").json()["quotes"] == []
    assert any(event["event_type"] == "QUOTE_DELETED" for event in client.get(f"/api/v1/purchase-requests/{request_id}/audit").json())
    assert client.delete(f"/api/v1/purchase-requests/{request_id}").status_code == 409

    first = upload(request_id, "Nova Systems", "01_nova_systems.txt").json()
    second = upload(request_id, "BluePeak Technologies", "02_bluepeak_technologies.txt").json()
    assert review_quote(request_id, first).json()["needs_review"] is False
    assert review_quote(request_id, second).json()["needs_review"] is False
    analysis = client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    assert analysis.status_code == 200
    updated = client.patch(f"/api/v1/purchase-requests/{request_id}", json={
        "title": "Updated after analysis", "description": "requirements",
        "category": "IT Equipment", "quantity": 20, "unit": "laptops",
        "budget_amount": 1350000, "currency": "INR", "required_by": None,
        "delivery_state": None, "delivery_pincode": None,
    })
    assert updated.status_code == 200
    assert updated.json()["recommendation"]["is_stale"] is True
    events = client.get(f"/api/v1/purchase-requests/{request_id}/audit").json()
    invalidation = next(event for event in events if event["event_type"] == "RECOMMENDATION_INVALIDATED")
    assert invalidation["details"]["recommendation"]["recommended_quote_id"] is not None
    assert invalidation["actor"] == "admin@example.test"


def test_historical_decisions_can_be_archived_without_deleting_approval_history():
    request_id = setup_request()
    quotes = [
        upload(request_id, "Nova Systems", "01_nova_systems.txt").json(),
        upload(request_id, "BluePeak Technologies", "02_bluepeak_technologies.txt").json(),
    ]
    assert all(review_quote(request_id, quote).status_code == 200 for quote in quotes)
    analysis = client.post(f"/api/v1/purchase-requests/{request_id}/analyze")
    assert analysis.status_code == 200
    assert approve_request(request_id, "REJECTED", "Budget review").status_code == 200
    archived = client.post(f"/api/v1/purchase-requests/{request_id}/archive")
    assert archived.status_code == 200 and archived.json()["status"] == "ARCHIVED"
    detail = client.get(f"/api/v1/purchase-requests/{request_id}").json()
    assert detail["approvals"][0]["status"] == "REJECTED"
    assert any(event["event_type"] == "REQUEST_ARCHIVED" for event in client.get(f"/api/v1/purchase-requests/{request_id}/audit").json())
    assert client.post(f"/api/v1/purchase-requests/{request_id}/analyze").status_code == 409


def test_login_distinguishes_invalid_and_inactive_accounts_and_returns_usable_token():
    login_rate_limiter.clear()
    invalid = client.post("/api/v1/auth/login", json={
        "email": "admin@example.test", "password": "incorrect-password",
    })
    assert invalid.status_code == 401

    valid = client.post("/api/v1/auth/login", json={
        "email": "admin@example.test", "password": "test-admin-password-123",
    })
    assert valid.status_code == 200
    body = valid.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["role"] == "ADMIN"
    authenticated = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert authenticated.status_code == 200
    assert authenticated.json()["role"] == "ADMIN"

    inactive_email = f"inactive-{uuid.uuid4().hex}@example.test"
    with TestingSessionLocal() as db:
        db.add(models.User(
            email=inactive_email,
            full_name="Inactive Test User",
            password_hash=hash_password("secure-test-password-123"),
            role="REQUESTER",
            is_active=False,
        ))
        db.commit()
    inactive = client.post("/api/v1/auth/login", json={
        "email": inactive_email, "password": "secure-test-password-123",
    })
    assert inactive.status_code == 403
    assert "account is inactive" in inactive.json()["detail"].lower()


def test_login_preflight_allows_localhost_and_ipv4_frontend_origins():
    for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
        response = client.options("/api/v1/auth/login", headers={
            "Origin": origin,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        })
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
        assert "POST" in response.headers["access-control-allow-methods"]
        assert "content-type" in response.headers["access-control-allow-headers"].lower()


def test_vendor_directory_fields_search_history_deactivation_and_audit():
    payload = {
        "name": "  Alpine  Office Supply ", "email": "sales@alpine.example", "phone": "+1 555 0112",
        "address": "42 Market Street", "tax_identifier": "gstin123", "category": "Office",
    }
    created = client.post("/api/v1/suppliers", json=payload)
    assert created.status_code == 200
    vendor = created.json()
    assert vendor["name"] == "Alpine Office Supply"
    assert vendor["tax_identifier"] == "GSTIN123"
    assert vendor["is_active"] is True
    assert client.post("/api/v1/suppliers", json={**payload, "name": "ALPINE OFFICE SUPPLY"}).status_code == 409
    assert [v["id"] for v in client.get("/api/v1/suppliers", params={"search": "alpine", "category": "office"}).json()] == [vendor["id"]]

    request_id = setup_request()
    path = Path(__file__).parents[2] / "sample_data" / "quotations" / "01_nova_systems.txt"
    with path.open("rb") as file:
        quote_response = client.post(
            f"/api/v1/purchase-requests/{request_id}/quotes",
            data={"supplier_id": str(vendor["id"])},
            files={"file": (path.name, file, "text/plain")},
        )
    assert quote_response.status_code == 200
    assert quote_response.json()["vendor_id"] == vendor["id"]
    assert quote_response.json()["supplier_id"] == vendor["id"]
    history = client.get(f"/api/v1/suppliers/{vendor['id']}/history").json()
    assert history["quotes"][0]["request_id"] == request_id
    assert history["requests"][0]["id"] == request_id

    changed = client.patch(f"/api/v1/suppliers/{vendor['id']}", json={**payload, "name": "Alpine Office Supply", "category": "Facilities"})
    assert changed.status_code == 200
    assert any(event["event_type"] == "VENDOR_UPDATED" for event in client.get(f"/api/v1/suppliers/{vendor['id']}/history").json()["audit_events"])
    inactive = client.post(f"/api/v1/suppliers/{vendor['id']}/deactivate")
    assert inactive.status_code == 200 and inactive.json()["is_active"] is False
    with path.open("rb") as file:
        rejected = client.post(
            f"/api/v1/purchase-requests/{request_id}/quotes",
            data={"supplier_id": str(vendor["id"])},
            files={"file": (path.name, file, "text/plain")},
        )
    assert rejected.status_code == 409
    assert any(event["event_type"] == "VENDOR_DEACTIVATED" for event in client.get(f"/api/v1/suppliers/{vendor['id']}/history").json()["audit_events"])


def test_vendor_deactivation_and_edit_enforce_existing_roles():
    request_id = setup_request()
    vendor = client.post("/api/v1/suppliers", json={"name": "Role Restricted Vendor"}).json()
    approver_token = create_account(f"vendor-approver-{uuid.uuid4().hex}@example.test", "APPROVER")
    headers = {"Authorization": f"Bearer {approver_token}"}
    assert client.patch(f"/api/v1/suppliers/{vendor['id']}", headers=headers, json={"name": vendor["name"]}).status_code == 403
    assert client.post(f"/api/v1/suppliers/{vendor['id']}/deactivate", headers=headers).status_code == 403
    assert client.get(f"/api/v1/suppliers/{vendor['id']}/history", headers=headers).status_code == 200


def test_vendor_directory_migration_preserves_existing_supplier_names(tmp_path, monkeypatch):
    database_path = tmp_path / "legacy-vendor.sqlite"
    legacy_engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    with legacy_engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE suppliers (id INTEGER PRIMARY KEY, name VARCHAR(160) NOT NULL, "
            "normalized_name VARCHAR(160) NOT NULL UNIQUE, contact_name VARCHAR(120) NOT NULL DEFAULT '', "
            "email VARCHAR(254) NOT NULL DEFAULT '', phone VARCHAR(40) NOT NULL DEFAULT '', "
            "notes TEXT NOT NULL DEFAULT '', created_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
        ))
        connection.execute(text(
            "INSERT INTO suppliers (id,name,normalized_name,created_at,updated_at) "
            "VALUES (1,'Legacy & Sons','legacy & sons','2026-01-01','2026-01-01')"
        ))
        connection.execute(text("CREATE TABLE quotes (id INTEGER PRIMARY KEY, supplier_id INTEGER, vendor_name VARCHAR(160) NOT NULL)"))
        connection.execute(text("INSERT INTO quotes (id,supplier_id,vendor_name) VALUES (5,1,'Legacy & Sons Trading')"))
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{database_path.as_posix()}")
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    with legacy_engine.connect() as connection:
        supplier = connection.execute(text("SELECT id,name,normalized_name,category,is_active,tax_identifier FROM suppliers WHERE id=1")).one()
        assert supplier.id == 1
        assert supplier.name == "Legacy & Sons"
        assert supplier.normalized_name == "legacy & sons"
        assert supplier.category == "General"
        assert bool(supplier.is_active)
        assert supplier.tax_identifier == ""
        quote = connection.execute(text("SELECT vendor_id,vendor_name FROM quotes WHERE id=5")).one()
        assert quote.vendor_id == 1
        assert quote.vendor_name == "Legacy & Sons Trading"
        assert inspect(legacy_engine).has_table("supplier_audit_events")
