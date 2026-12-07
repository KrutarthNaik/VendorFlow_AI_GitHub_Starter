import re
import tempfile
import uuid
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import quote as quote_url
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from app.core.config import settings
from app.db.database import get_db
from app.db import models
from app.schemas.procurement import (
    PurchaseRequestCreate,
    PurchaseRequestUpdate,
    ApprovalCreate,
    LoginRequest,
    PasswordChange,
    ProcurementSettingsUpdate,
    QuoteReview,
    UserActiveUpdate,
    UserCreate,
    SupplierPerformanceCreate,
    SupplierProfileCreate,
    SupplierProfileUpdate,
)
from app.agents.extraction import QuoteExtractionAgent
from app.agents.policy import distinct_supplier_count, eligible_quotes
from app.services.document_parser import extract_text
from app.services.document_storage import (
    DocumentStorageError,
    content_type_for_suffix,
    get_document_storage,
)
from app.services.audit import log_event
from app.services.workflow import ProcurementWorkflow
from app.db.migrations import normalize_supplier_name
from app.services.authentication import (
    create_user_access_token,
    get_current_user,
    hash_password,
    login_rate_limiter,
    require_roles,
    verify_password,
)

router = APIRouter()
extractor = QuoteExtractionAgent()
workflow = ProcurementWorkflow()


def request_dict(obj):
    return {"id": obj.id, "request_number": obj.request_number, "title": obj.title, "description": obj.description, "category": obj.category, "quantity": obj.quantity, "unit": obj.unit, "budget_amount": obj.budget_amount, "currency": obj.currency, "required_by": obj.required_by, "delivery_state": obj.delivery_state, "delivery_pincode": obj.delivery_pincode, "status": obj.status, "created_by": obj.created_by, "created_at": obj.created_at.isoformat() if obj.created_at else None, "quotes_count": len(obj.quotes), "approvals_count": len(obj.approvals), "recommendation": recommendation_dict(obj.recommendation) if obj.recommendation else None, "purchase_order": po_dict(obj.purchase_order) if obj.purchase_order else None}


def quote_dict(q):
    components_match_total = None
    if q.total_amount_reported and q.subtotal_reported and q.tax_amount_reported and q.shipping_amount_reported:
        component_total = q.subtotal + q.tax_amount + q.shipping_amount
        components_match_total = abs(component_total - q.total_amount) < 0.01
    return {"id": q.id, "purchase_request_id": q.purchase_request_id, "vendor_id": q.vendor_id or q.supplier_id, "supplier_id": q.supplier_id or q.vendor_id, "vendor_name": q.vendor_name, "original_filename": q.original_filename, "currency": q.currency, "subtotal": q.subtotal, "subtotal_reported": q.subtotal_reported, "tax_amount": q.tax_amount, "tax_amount_reported": q.tax_amount_reported, "gst_type": q.gst_type, "supplier_gstin": q.supplier_gstin, "shipping_amount": q.shipping_amount, "shipping_amount_reported": q.shipping_amount_reported, "total_amount": q.total_amount, "total_amount_reported": q.total_amount_reported, "components_match_total": components_match_total, "delivery_days": q.delivery_days, "warranty_months": q.warranty_months, "specification_match": q.specification_match, "extraction_method": q.extraction_method, "needs_review": q.needs_review, "field_sources": q.field_sources or {}, "extracted_text": q.extracted_text or "", "source_document_checked": q.source_document_checked, "source_checked_by": q.source_checked_by, "source_checked_at": q.source_checked_at.isoformat() if q.source_checked_at else None}


def recommendation_dict(r):
    return {"id": r.id, "recommended_quote_id": r.recommended_quote_id, "score_total": r.score_total, "score_breakdown": r.score_breakdown, "explanation": r.explanation, "risks": r.risks, "risk_findings": r.risk_findings or [], "policy_passed": r.policy_passed, "is_stale": r.is_stale, "created_at": r.created_at.isoformat() if r.created_at else None}


def invalidate_recommendation(db: Session, request: models.PurchaseRequest, user: models.User, reason: str):
    recommendation = request.recommendation
    if recommendation is None or recommendation.is_stale:
        return
    snapshot = recommendation_dict(recommendation)
    recommendation.is_stale = True
    log_event(db, request.id, "RECOMMENDATION_INVALIDATED", "Recommendation invalidated by a procurement change.", actor=user.email, details={"reason": reason, "recommendation": snapshot})


def po_dict(po):
    return {"id": po.id, "po_number": po.po_number, "supplier_id": po.quote.supplier_id if po.quote else None, "vendor_name": po.vendor_name, "total_amount": po.total_amount, "currency": po.currency, "status": po.status, "created_at": po.created_at.isoformat() if po.created_at else None}


def performance_dict(performance):
    return {"id": performance.id, "purchase_order_id": performance.purchase_order_id, "supplier_id": performance.supplier_id, "vendor_name": performance.supplier.name if performance.supplier else performance.vendor_name, "on_time": performance.on_time, "specification_matched": performance.specification_matched, "quality_rating": performance.quality_rating, "notes": performance.notes, "created_at": performance.created_at.isoformat() if performance.created_at else None}


def supplier_dict(supplier):
    return {
        "id": supplier.id,
        "name": supplier.name,
        "vendor_name": supplier.name,
        "contact_name": supplier.contact_name,
        "email": supplier.email,
        "phone": supplier.phone,
        "address": supplier.address,
        "tax_identifier": supplier.tax_identifier,
        "category": supplier.category,
        "is_active": supplier.is_active,
        "notes": supplier.notes,
        "quote_count": len(supplier.quotes),
        "created_at": supplier.created_at.isoformat() if supplier.created_at else None,
        "updated_at": supplier.updated_at.isoformat() if supplier.updated_at else None,
    }


def log_supplier_event(db: Session, supplier: models.Supplier, user: models.User, event_type: str, details: dict | None = None):
    db.add(models.SupplierAuditEvent(supplier_id=supplier.id, actor=user.email, event_type=event_type, details=details or {}))


def get_or_create_supplier(db: Session, name: str):
    cleaned_name = " ".join(name.split())
    normalized_name = normalize_supplier_name(cleaned_name)
    if not normalized_name:
        raise HTTPException(400, "Supplier name is required")
    supplier = db.query(models.Supplier).filter_by(normalized_name=normalized_name).first()
    if supplier is None:
        supplier = models.Supplier(name=cleaned_name, normalized_name=normalized_name)
        db.add(supplier)
        db.flush()
    return supplier


def get_purchase_request_for_user(db: Session, request_id: int, user: models.User):
    request = db.query(models.PurchaseRequest).filter_by(id=request_id).first()
    if request is None:
        raise HTTPException(404, "Purchase request not found")
    if user.role == "REQUESTER" and request.created_by.casefold() != user.email.casefold():
        raise HTTPException(404, "Purchase request not found")
    return request


def procurement_settings_dict(db: Session) -> dict:
    config = db.query(models.ProcurementSettings).filter_by(id=1).first()
    return {"minimum_supplier_count": config.minimum_supplier_count if config else 2}


def supplier_performance_records(
    db: Session,
    user: models.User,
    supplier_id: int | None = None,
    vendor_key: str | None = None,
):
    query = db.query(models.SupplierPerformance)
    if supplier_id is not None:
        query = query.filter_by(supplier_id=supplier_id)
    elif vendor_key is not None:
        query = query.filter(
            models.SupplierPerformance.supplier_id.is_(None),
            func.lower(models.SupplierPerformance.vendor_name) == vendor_key,
        )
    if user.role == "REQUESTER":
        query = query.join(
            models.PurchaseOrder,
            models.PurchaseOrder.id == models.SupplierPerformance.purchase_order_id,
        ).join(
            models.PurchaseRequest,
            models.PurchaseRequest.id == models.PurchaseOrder.purchase_request_id,
        ).filter(models.PurchaseRequest.created_by == user.email)
    return query.order_by(models.SupplierPerformance.created_at.desc()).all()


def supplier_summary(supplier, records):
    ratings = [record.quality_rating for record in records if record.quality_rating is not None]
    count = len(records)
    return {
        **supplier_dict(supplier),
        "order_count": count,
        "on_time_rate": round(sum(record.on_time for record in records) * 100 / count, 1) if count else 0,
        "specification_match_rate": round(sum(record.specification_matched for record in records) * 100 / count, 1) if count else 0,
        "average_quality_rating": round(sum(ratings) / len(ratings), 1) if ratings else None,
        "reviews": [performance_dict(record) for record in records],
    }


@router.get("/health")
def health():
    return {"status": "ok", "service": "VendorFlow AI"}


@router.get("/auth/status")
def auth_status(db: Session = Depends(get_db)):
    return {"initialized": db.query(models.User.id).first() is not None}


def user_dict(user: models.User):
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    if len(settings.auth_secret.encode("utf-8")) < 32:
        raise HTTPException(503, "Configure AUTH_SECRET with at least 32 characters before signing in")
    client_ip = request.client.host if request.client else "unknown"
    email_key = f"login:email-ip:{client_ip}:{payload.email}"
    ip_key = f"login:ip:{client_ip}"
    rate_keys = (email_key, ip_key)
    retry_after = login_rate_limiter.retry_after(rate_keys)
    if retry_after:
        raise HTTPException(
            429,
            "Too many unsuccessful sign-in attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    user = db.query(models.User).filter_by(email=payload.email).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        retry_after = login_rate_limiter.record_failure(
            rate_keys,
            (
                settings.auth_login_rate_limit_attempts,
                settings.auth_login_ip_rate_limit_attempts,
            ),
        )
        if retry_after:
            raise HTTPException(
                429,
                "Too many unsuccessful sign-in attempts. Try again later.",
                headers={"Retry-After": str(retry_after)},
            )
        raise HTTPException(401, "Invalid email or password", headers={"WWW-Authenticate": "Bearer"})
    if not user.is_active:
        raise HTTPException(403, "This account is inactive. Contact your workspace administrator.")
    login_rate_limiter.clear_keys((email_key,))
    return {"user": user_dict(user), "access_token": create_user_access_token(user), "token_type": "bearer"}


@router.get("/auth/me")
def current_account(user: models.User = Depends(get_current_user)):
    return user_dict(user)


@router.post("/auth/logout")
def logout(
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    user.token_version += 1
    db.commit()
    return {"status": "logged_out"}


@router.post("/auth/password")
def change_password(
    payload: PasswordChange,
    user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1
    db.commit()
    db.refresh(user)
    return {"status": "password_updated", "access_token": create_user_access_token(user), "token_type": "bearer"}


@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("ADMIN")),
):
    return [user_dict(user) for user in db.query(models.User).order_by(models.User.created_at).all()]


@router.post("/users", status_code=201)
def create_user(
    payload: UserCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("ADMIN")),
):
    user = models.User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "An account with this email already exists") from exc
    db.refresh(user)
    return user_dict(user)


@router.patch("/users/{user_id}/active")
def set_user_active(
    user_id: int,
    payload: UserActiveUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_roles("ADMIN")),
):
    user = db.query(models.User).filter_by(id=user_id).first()
    if user is None:
        raise HTTPException(404, "User not found")
    if user.id == current_user.id and not payload.is_active:
        raise HTTPException(409, "You cannot deactivate your own account")
    if user.role == "ADMIN" and user.is_active and not payload.is_active:
        active_admins = db.query(models.User).filter_by(role="ADMIN", is_active=True).count()
        if active_admins <= 1:
            raise HTTPException(409, "At least one active administrator must remain")
    user.is_active = payload.is_active
    user.token_version += 1
    db.commit()
    db.refresh(user)
    return user_dict(user)


@router.get("/procurement-settings")
def get_procurement_settings(
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("ADMIN")),
):
    return procurement_settings_dict(db)


@router.put("/procurement-settings")
def update_procurement_settings(
    payload: ProcurementSettingsUpdate,
    db: Session = Depends(get_db),
    _: models.User = Depends(require_roles("ADMIN")),
):
    config = db.query(models.ProcurementSettings).filter_by(id=1).first()
    if config is None:
        config = models.ProcurementSettings(id=1)
        db.add(config)
    config.minimum_supplier_count = payload.minimum_supplier_count
    db.commit()
    db.refresh(config)
    return procurement_settings_dict(db)


@router.post("/purchase-requests")
def create_request(
    payload: PurchaseRequestCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_roles("REQUESTER")),
):
    obj = models.PurchaseRequest(
        request_number=f"VR-{datetime.now(timezone.utc):%y%m%d}-{uuid.uuid4().hex[:5].upper()}",
        title=payload.title, description=payload.description, category=payload.category,
        quantity=payload.quantity, unit=payload.unit, budget_amount=payload.budget_amount,
        currency=payload.currency, required_by=payload.required_by.isoformat() if payload.required_by else None,
        delivery_state=payload.delivery_state, delivery_pincode=payload.delivery_pincode,
        status="COLLECTING_QUOTES", created_by=user.email,
    )
    db.add(obj)
    db.flush()
    log_event(db, obj.id, "REQUEST_CREATED", f"Purchase request {obj.request_number} created.", actor=user.email)
    db.commit()
    db.refresh(obj)
    return request_dict(obj)


@router.get("/purchase-requests")
def list_requests(
    search: str = "",
    status: str = "",
    category: str = "",
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    query = db.query(models.PurchaseRequest)
    if user.role == "REQUESTER":
        query = query.filter(models.PurchaseRequest.created_by == user.email)
    if search.strip():
        term = f"%{search.strip()}%"
        query = query.filter((models.PurchaseRequest.title.ilike(term)) | (models.PurchaseRequest.request_number.ilike(term)) | (models.PurchaseRequest.description.ilike(term)))
    if status.strip():
        query = query.filter(models.PurchaseRequest.status == status.strip().upper())
    if category.strip():
        query = query.filter(models.PurchaseRequest.category.ilike(category.strip()))
    items = query.order_by(models.PurchaseRequest.created_at.desc()).all()
    return [request_dict(item) for item in items]


@router.patch("/purchase-requests/{request_id}")
def update_request(request_id: int, payload: PurchaseRequestUpdate, db: Session = Depends(get_db), user: models.User = Depends(require_roles("REQUESTER"))):
    req = get_purchase_request_for_user(db, request_id, user)
    if req.status in {"APPROVED", "REJECTED", "PO_DRAFTED", "CANCELLED", "ARCHIVED"}:
        raise HTTPException(409, "Purchase requests cannot be edited after approval or closure")
    before = {key: getattr(req, key) for key in ("title", "description", "category", "quantity", "unit", "budget_amount", "currency", "required_by", "delivery_state", "delivery_pincode")}
    values = payload.model_dump()
    values["required_by"] = payload.required_by.isoformat() if payload.required_by else None
    changed = [key for key, value in values.items() if before[key] != value]
    for key, value in values.items():
        setattr(req, key, value)
    if changed:
        invalidate_recommendation(db, req, user, "purchase_request_updated")
        req.status = "COLLECTING_QUOTES"
        log_event(db, request_id, "REQUEST_UPDATED", "Purchase request details updated.", actor=user.email, details={"changed_fields": changed})
    db.commit()
    db.refresh(req)
    return request_dict(req)


@router.post("/purchase-requests/{request_id}/cancel")
def cancel_request(request_id: int, db: Session = Depends(get_db), user: models.User = Depends(require_roles("REQUESTER"))):
    req = get_purchase_request_for_user(db, request_id, user)
    if req.status in {"APPROVED", "REJECTED", "PO_DRAFTED", "CANCELLED", "ARCHIVED"}:
        raise HTTPException(409, "This purchase request cannot be cancelled")
    invalidate_recommendation(db, req, user, "purchase_request_cancelled")
    req.status = "CANCELLED"
    log_event(db, request_id, "REQUEST_CANCELLED", "Purchase request cancelled before approval.", actor=user.email)
    db.commit()
    return {"status": req.status}


@router.post("/purchase-requests/{request_id}/archive")
def archive_request(request_id: int, db: Session = Depends(get_db), user: models.User = Depends(require_roles("REQUESTER"))):
    req = get_purchase_request_for_user(db, request_id, user)
    if req.status not in {"REJECTED", "CANCELLED", "PO_DRAFTED"} or not req.approvals:
        raise HTTPException(409, "Only requests with a historical decision can be archived")
    req.status = "ARCHIVED"
    log_event(db, request_id, "REQUEST_ARCHIVED", "Purchase request archived with its decision history preserved.", actor=user.email)
    db.commit()
    return {"status": req.status}


@router.delete("/purchase-requests/{request_id}", status_code=204)
def delete_request(request_id: int, db: Session = Depends(get_db), user: models.User = Depends(require_roles("REQUESTER"))):
    req = get_purchase_request_for_user(db, request_id, user)
    has_history = db.query(models.AuditEvent.id).filter_by(purchase_request_id=request_id).filter(models.AuditEvent.event_type != "REQUEST_CREATED").first() is not None
    if req.quotes or req.approvals or req.purchase_order or has_history or req.status in {"APPROVED", "REJECTED", "PO_DRAFTED", "CANCELLED", "ARCHIVED"}:
        raise HTTPException(409, "Only unused purchase requests with no quotations or decisions can be deleted")
    for event in db.query(models.AuditEvent).filter_by(purchase_request_id=request_id).all():
        db.delete(event)
    db.delete(req)
    db.commit()
    return None


@router.get("/analytics")
def get_analytics(
    start_date: date | None = None,
    end_date: date | None = None,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    if start_date and end_date and end_date < start_date:
        raise HTTPException(422, "end_date must be on or after start_date")

    requests_query = db.query(models.PurchaseRequest)
    if user.role == "REQUESTER":
        requests_query = requests_query.filter(models.PurchaseRequest.created_by == user.email)
    if start_date:
        requests_query = requests_query.filter(
            models.PurchaseRequest.created_at >= datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        )
    if end_date:
        requests_query = requests_query.filter(
            models.PurchaseRequest.created_at < datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
        )
    requests = requests_query.order_by(models.PurchaseRequest.created_at.desc()).all()
    request_ids = [request.id for request in requests]
    quote_groups: dict[int, list[models.Quote]] = {request_id: [] for request_id in request_ids}
    if request_ids:
        for quote in db.query(models.Quote).filter(models.Quote.purchase_request_id.in_(request_ids)).all():
            quote_groups[quote.purchase_request_id].append(quote)

    status_counts: dict[str, int] = {}
    spend_by_currency: dict[str, dict] = {}
    savings_percentages: list[float] = []
    for request in requests:
        status_counts[request.status] = status_counts.get(request.status, 0) + 1
        currency = request.currency
        spend = spend_by_currency.setdefault(currency, {
            "currency": currency,
            "request_count": 0,
            "budget_total": 0.0,
            "recommended_total": 0.0,
            "recommended_count": 0,
        })
        spend["request_count"] += 1
        spend["budget_total"] += request.budget_amount

        recommendation = request.recommendation
        if recommendation and recommendation.policy_passed and recommendation.recommended_quote_id:
            recommended = next(
                (quote for quote in quote_groups[request.id] if quote.id == recommendation.recommended_quote_id),
                None,
            )
            if (
                recommended
                and recommended.source_document_checked
                and not recommended.needs_review
                and recommended.currency == request.currency
                and 0 < recommended.total_amount <= request.budget_amount
            ):
                spend["recommended_total"] += recommended.total_amount
                spend["recommended_count"] += 1

        comparable_quotes = [
            quote.total_amount
            for quote in quote_groups[request.id]
            if quote.source_document_checked
            and not quote.needs_review
            and quote.currency == request.currency
            and quote.total_amount > 0
        ]
        if len(comparable_quotes) >= 2:
            average_quote = sum(comparable_quotes) / len(comparable_quotes)
            if average_quote > 0:
                savings_percentages.append(
                    (average_quote - min(comparable_quotes)) / average_quote * 100
                )

    performance_query = db.query(models.SupplierPerformance)
    if user.role == "REQUESTER":
        performance_query = performance_query.join(models.PurchaseOrder).join(
            models.PurchaseRequest,
            models.PurchaseRequest.id == models.PurchaseOrder.purchase_request_id,
        ).filter(models.PurchaseRequest.created_by == user.email)
    if start_date:
        performance_query = performance_query.filter(
            models.SupplierPerformance.created_at >= datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        )
    if end_date:
        performance_query = performance_query.filter(
            models.SupplierPerformance.created_at < datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
        )
    performance_records = performance_query.order_by(models.SupplierPerformance.created_at.desc()).all()
    by_supplier: dict[str, dict] = {}
    for record in performance_records:
        supplier_name = record.supplier.name if record.supplier else record.vendor_name
        entry = by_supplier.setdefault(supplier_name, {
            "supplier_name": supplier_name,
            "review_count": 0,
            "on_time_count": 0,
            "specification_match_count": 0,
            "quality_ratings": [],
        })
        entry["review_count"] += 1
        entry["on_time_count"] += int(record.on_time)
        entry["specification_match_count"] += int(record.specification_matched)
        if record.quality_rating is not None:
            entry["quality_ratings"].append(record.quality_rating)

    suppliers = []
    for entry in by_supplier.values():
        count = entry["review_count"]
        ratings = entry.pop("quality_ratings")
        suppliers.append({
            **entry,
            "on_time_rate": round(entry["on_time_count"] * 100 / count, 1),
            "specification_match_rate": round(entry["specification_match_count"] * 100 / count, 1),
            "average_quality_rating": round(sum(ratings) / len(ratings), 1) if ratings else None,
        })
    suppliers.sort(key=lambda supplier: (supplier["review_count"], supplier["on_time_rate"]), reverse=True)

    status_order = [
        "COLLECTING_QUOTES",
        "NEEDS_REVIEW",
        "PENDING_APPROVAL",
        "APPROVED",
        "REJECTED",
        "PO_DRAFTED",
    ]
    return {
        "period": {
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
        },
        "requests": {
            "total": len(requests),
            "by_status": [
                {"status": status, "count": status_counts.pop(status, 0)}
                for status in status_order
                if status in status_counts or status in {
                    "COLLECTING_QUOTES", "NEEDS_REVIEW", "PENDING_APPROVAL",
                    "APPROVED", "REJECTED", "PO_DRAFTED",
                }
            ] + [
                {"status": status, "count": count}
                for status, count in sorted(status_counts.items())
            ],
        },
        "spend_by_currency": [
            {
                **summary,
                "budget_total": round(summary["budget_total"], 2),
                "recommended_total": round(summary["recommended_total"], 2),
                "without_recommendation_count": summary["request_count"] - summary["recommended_count"],
            }
            for summary in sorted(spend_by_currency.values(), key=lambda row: row["currency"])
        ],
        "average_potential_savings_percent": round(
            sum(savings_percentages) / len(savings_percentages), 1
        ) if savings_percentages else None,
        "requests_with_savings_comparison": len(savings_percentages),
        "supplier_performance": {
            "review_count": len(performance_records),
            "on_time_count": sum(record.on_time for record in performance_records),
            "on_time_rate": round(
                sum(record.on_time for record in performance_records) * 100 / len(performance_records),
                1,
            ) if performance_records else None,
            "suppliers": suppliers,
        },
    }


@router.get("/purchase-requests/{request_id}")
def get_request(
    request_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    obj = get_purchase_request_for_user(db, request_id, user)
    return {**request_dict(obj), "quotes": [quote_dict(q) for q in obj.quotes], "approvals": [{"id": a.id, "approver": a.approver, "status": a.status, "comment": a.comment, "decided_at": a.decided_at.isoformat()} for a in obj.approvals]}


@router.post("/purchase-requests/{request_id}/quotes")
async def upload_quote(
    request_id: int,
    file: UploadFile = File(...),
    vendor_name: str = Form(default=""),
    supplier_id: int | None = Form(default=None),
    supplier_gstin: str = Form(default=""),
    gst_type: str = Form(default="UNSPECIFIED"),
    tax_amount_override: float | None = Form(default=None, ge=0),
    shipping_amount_override: float | None = Form(default=None, ge=0),
    user: models.User = Depends(require_roles("REQUESTER")),
    db: Session = Depends(get_db),
):
    req = get_purchase_request_for_user(db, request_id, user)
    if req.status in {"APPROVED", "REJECTED", "PO_DRAFTED", "CANCELLED", "ARCHIVED"}:
        raise HTTPException(409, "Quotes cannot be changed after the request is closed or approved")
    if gst_type not in {"IGST", "CGST_SGST", "UNSPECIFIED"}:
        raise HTTPException(422, "GST type must be IGST, CGST_SGST or UNSPECIFIED")
    cleaned_gstin = supplier_gstin.strip().upper()
    if cleaned_gstin and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]", cleaned_gstin):
        raise HTTPException(422, "GSTIN format is invalid; enter the 15-character GSTIN exactly as shown on the supplier quote")
    if supplier_id is None and not normalize_supplier_name(vendor_name):
        raise HTTPException(422, "Select a supplier profile or provide a supplier name")
    supplier = db.query(models.Supplier).filter_by(id=supplier_id).first() if supplier_id is not None else None
    if supplier_id is not None and supplier is None:
        raise HTTPException(404, "Supplier profile not found")
    if supplier is not None and not supplier.is_active:
        raise HTTPException(409, "Inactive vendors cannot receive new quotations")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in {".pdf", ".txt", ".csv"}:
        raise HTTPException(400, "Only PDF, TXT or CSV quotation files are supported")
    content = await file.read()
    if not content:
        raise HTTPException(400, "Uploaded file is empty")
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB limit")
    safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_", Path(file.filename or "quote").name)
    try:
        with tempfile.TemporaryDirectory(prefix="vendorflow-upload-") as staging_directory:
            staged_document = Path(staging_directory) / f"{uuid.uuid4().hex}{suffix}"
            staged_document.write_bytes(content)
            extracted_text = extract_text(staged_document)
    except Exception as exc:
        raise HTTPException(422, f"Could not read document: {exc}") from exc
    data = extractor.run(extracted_text, req.quantity)
    if supplier is None:
        supplier = get_or_create_supplier(db, vendor_name)
    quote_tax = tax_amount_override if tax_amount_override is not None else data.tax_amount
    quote_shipping = shipping_amount_override if shipping_amount_override is not None else data.shipping_amount
    subtotal_reported = "subtotal" not in data.missing_fields
    tax_reported = "tax_amount" not in data.missing_fields or tax_amount_override is not None
    shipping_reported = "shipping_amount" not in data.missing_fields or shipping_amount_override is not None
    total_reported = "total_amount" not in data.missing_fields
    quote_total = data.total_amount if total_reported else data.subtotal + quote_tax + quote_shipping
    quote_missing_fields = [
        field for field in data.missing_fields
        if not (field == "tax_amount" and tax_amount_override is not None)
        and not (field == "shipping_amount" and shipping_amount_override is not None)
    ]
    field_sources = {}
    for field in ("subtotal", "tax_amount", "shipping_amount", "total_amount", "delivery_days", "warranty_months", "specification_match", "currency"):
        if field == "tax_amount" and tax_amount_override is not None:
            field_sources[field] = "ENTERED"
        elif field == "shipping_amount" and shipping_amount_override is not None:
            field_sources[field] = "ENTERED"
        elif field == "total_amount" and not total_reported:
            field_sources[field] = "ESTIMATED"
        elif field in quote_missing_fields:
            field_sources[field] = "MISSING"
        else:
            field_sources[field] = "EXTRACTED"
    field_sources["gst_type"] = "ENTERED" if gst_type != "UNSPECIFIED" else "MISSING"
    field_sources["supplier_gstin"] = "ENTERED" if cleaned_gstin else "MISSING"
    document_storage = get_document_storage()
    try:
        storage_path = document_storage.store(
            content,
            request_id,
            suffix,
            content_type_for_suffix(suffix),
        )
    except DocumentStorageError as exc:
        raise HTTPException(503, str(exc)) from exc
    quote = models.Quote(
        purchase_request_id=request_id, supplier_id=supplier.id, vendor_id=supplier.id, vendor_name=supplier.name, original_filename=safe_name,
        storage_path=str(storage_path), currency=data.currency, subtotal=data.subtotal,
        subtotal_reported=subtotal_reported, tax_amount=quote_tax,
        tax_amount_reported=tax_reported,
        gst_type=gst_type, supplier_gstin=cleaned_gstin or None,
        shipping_amount=quote_shipping, shipping_amount_reported=shipping_reported,
        total_amount=quote_total, total_amount_reported=total_reported,
        delivery_days=data.delivery_days, warranty_months=data.warranty_months,
        specification_match=data.specification_match, extraction_method=data.method,
        needs_review=bool(quote_missing_fields) or data.subtotal <= 0 or quote_total <= 0,
        field_sources=field_sources,
        extracted_text=extracted_text,
    )
    db.add(quote)
    invalidate_recommendation(db, req, user, "quotation_uploaded")
    req.status = "COLLECTING_QUOTES"
    log_event(db, request_id, "QUOTE_UPLOADED", f"Quotation uploaded for {supplier.name}.", actor=user.email, details={"filename": safe_name, "supplier_id": supplier.id, "missing_fields": quote_missing_fields})
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        try:
            document_storage.delete(storage_path)
        except (DocumentStorageError, OSError) as exc:
            raise DocumentStorageError(
                "The quote was not saved and its uploaded document could not be removed"
            ) from exc
        raise
    db.refresh(quote)
    return {**quote_dict(quote), "missing_fields": quote_missing_fields, "extracted_preview": extracted_text[:1500]}


@router.patch("/purchase-requests/{request_id}/quotes/{quote_id}/review")
def review_quote(
    request_id: int,
    quote_id: int,
    payload: QuoteReview,
    user: models.User = Depends(require_roles("REQUESTER")),
    db: Session = Depends(get_db),
):
    req = get_purchase_request_for_user(db, request_id, user)
    if req.status in {"APPROVED", "REJECTED", "PO_DRAFTED", "CANCELLED", "ARCHIVED"}:
        raise HTTPException(409, "Quotes cannot be reviewed after the request is closed or approved")
    quote = db.query(models.Quote).filter_by(id=quote_id, purchase_request_id=request_id).first()
    if not quote:
        raise HTTPException(404, "Quote not found for this purchase request")
    if payload.supplier_gstin and not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9]", payload.supplier_gstin):
        raise HTTPException(422, "GSTIN format is invalid; enter the 15-character GSTIN exactly as shown on the supplier quote")

    previous_values = {
        "currency": quote.currency,
        "subtotal": quote.subtotal,
        "tax_amount": quote.tax_amount,
        "shipping_amount": quote.shipping_amount,
        "total_amount": quote.total_amount,
        "delivery_days": quote.delivery_days,
        "warranty_months": quote.warranty_months,
        "specification_match": quote.specification_match,
        "gst_type": quote.gst_type,
        "supplier_gstin": quote.supplier_gstin or "",
    }
    new_values = {
        "currency": payload.currency,
        "subtotal": payload.subtotal,
        "tax_amount": payload.tax_amount,
        "shipping_amount": payload.shipping_amount,
        "total_amount": payload.total_amount,
        "delivery_days": payload.delivery_days,
        "warranty_months": payload.warranty_months,
        "specification_match": payload.specification_match,
        "gst_type": payload.gst_type,
        "supplier_gstin": payload.supplier_gstin or None,
    }
    field_sources = dict(quote.field_sources or {})
    for field, value in new_values.items():
        old_value = previous_values[field]
        changed = value != old_value
        was_missing = field_sources.get(field) in {"MISSING", "ESTIMATED"}
        field_sources[field] = "MANUAL" if changed or was_missing else field_sources.get(field, "EXTRACTED")
        setattr(quote, field, value)

    quote.subtotal_reported = True
    quote.tax_amount_reported = True
    quote.shipping_amount_reported = True
    quote.total_amount_reported = True
    quote.field_sources = field_sources
    quote.needs_review = quote.subtotal <= 0 or quote.total_amount <= 0 or not payload.source_document_checked
    quote.source_document_checked = True
    quote.source_checked_by = user.email
    quote.source_checked_at = datetime.now(timezone.utc)

    invalidate_recommendation(db, req, user, "quotation_reviewed")
    req.status = "COLLECTING_QUOTES"
    log_event(
        db,
        request_id,
        "QUOTE_REVIEWED",
        f"Quotation from {quote.vendor_name} checked against its source document by {user.email}.",
        actor=user.email,
        details={"quote_id": quote.id, "corrected_fields": [field for field in new_values if new_values[field] != previous_values[field]]},
    )
    db.commit()
    db.refresh(quote)
    return quote_dict(quote)


@router.delete("/purchase-requests/{request_id}/quotes/{quote_id}", status_code=204)
def delete_quote(request_id: int, quote_id: int, db: Session = Depends(get_db), user: models.User = Depends(require_roles("REQUESTER"))):
    req = get_purchase_request_for_user(db, request_id, user)
    if req.status in {"APPROVED", "REJECTED", "PO_DRAFTED", "CANCELLED", "ARCHIVED"}:
        raise HTTPException(409, "Quotes cannot be changed after the request is closed or approved")
    quote = db.query(models.Quote).filter_by(id=quote_id, purchase_request_id=request_id).first()
    if not quote:
        raise HTTPException(404, "Quote not found for this purchase request")
    if db.query(models.PurchaseOrder).filter_by(quote_id=quote.id).first():
        raise HTTPException(409, "A quotation used by a purchase order cannot be deleted")
    invalidate_recommendation(db, req, user, "quotation_deleted")
    if req.recommendation and req.recommendation.recommended_quote_id == quote.id:
        req.recommendation.recommended_quote_id = None
    document_storage = get_document_storage(quote.storage_path)
    try:
        document_storage.delete(quote.storage_path)
    except (DocumentStorageError, OSError) as exc:
        raise HTTPException(503, str(exc)) from exc
    log_event(db, request_id, "QUOTE_DELETED", f"Quotation from {quote.vendor_name} deleted.", actor=user.email, details={"quote_id": quote.id, "filename": quote.original_filename})
    db.delete(quote)
    req.status = "COLLECTING_QUOTES"
    db.commit()
    return None


@router.get("/purchase-requests/{request_id}/quotes/{quote_id}/document")
def quote_document(
    request_id: int,
    quote_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    get_purchase_request_for_user(db, request_id, user)
    quote = db.query(models.Quote).filter_by(id=quote_id, purchase_request_id=request_id).first()
    if not quote:
        raise HTTPException(404, "Quote not found for this purchase request")
    try:
        document = get_document_storage(quote.storage_path).open(quote.storage_path)
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except DocumentStorageError as exc:
        raise HTTPException(503, str(exc)) from exc
    media_type = content_type_for_suffix(Path(quote.original_filename).suffix)
    if document.local_path:
        return FileResponse(
            document.local_path,
            media_type=media_type,
            filename=quote.original_filename,
            content_disposition_type="inline",
        )
    body = document.body

    def stream_document():
        try:
            yield from body.iter_chunks(chunk_size=64 * 1024)
        finally:
            body.close()

    return StreamingResponse(
        stream_document(),
        media_type=media_type,
        headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote_url(quote.original_filename)}"},
    )


@router.post("/purchase-requests/{request_id}/analyze")
def analyze_request(
    request_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_roles("REQUESTER")),
):
    req = get_purchase_request_for_user(db, request_id, user)
    if req.status in {"APPROVED", "REJECTED", "PO_DRAFTED", "CANCELLED", "ARCHIVED"}:
        raise HTTPException(409, "This request is rejected or finalized and cannot be analyzed")
    if len(req.quotes) < 2:
        raise HTTPException(400, "Upload at least two supplier quotations before analysis")
    minimum_supplier_count = procurement_settings_dict(db)["minimum_supplier_count"]
    result = workflow.run(req, req.quotes, minimum_supplier_count=minimum_supplier_count)
    recommended = result["ranked_quotes"][0] if result["ranked_quotes"] else None
    rec = req.recommendation
    if rec and not rec.is_stale:
        invalidate_recommendation(db, req, user, "analysis_rerun")
    if rec is None:
        rec = models.Recommendation(purchase_request_id=request_id)
        db.add(rec)
    rec.recommended_quote_id = recommended["quote_id"] if recommended else None
    rec.score_total = recommended["score"] if recommended else 0
    rec.score_breakdown = recommended["score_breakdown"] if recommended else {}
    rec.explanation = result["explanation"]
    rec.risks = result["risks"]
    rec.risk_findings = result["risk_findings"]
    rec.policy_passed = result["policy_passed"]
    rec.is_stale = False
    req.status = "PENDING_APPROVAL" if result["policy_passed"] and recommended else "NEEDS_REVIEW"
    log_event(db, request_id, "ANALYSIS_COMPLETED", "Procurement analysis completed.", actor=user.email, details={"policy_passed": result["policy_passed"], "risk_findings": result["risk_findings"], "ranked_quotes": result["ranked_quotes"]})
    db.commit()
    db.refresh(rec)
    return {"request_id": request_id, "status": req.status, "policy_passed": result["policy_passed"], "policy_checks": result["policy_checks"], "risk_findings": result["risk_findings"], "recommendation": recommendation_dict(rec), "quotes": result["ranked_quotes"]}


@router.post("/purchase-requests/{request_id}/approval")
def decide_approval(
    request_id: int,
    payload: ApprovalCreate,
    user: models.User = Depends(require_roles("APPROVER")),
    db: Session = Depends(get_db),
):
    req = get_purchase_request_for_user(db, request_id, user)
    if req.created_by.casefold() == user.email.casefold():
        raise HTTPException(403, "You cannot approve or reject a purchase request you created")
    if req.status != "PENDING_APPROVAL" or not req.recommendation or not req.recommendation.policy_passed:
        raise HTTPException(409, "Request is not eligible for approval. Complete analysis and resolve policy checks first.")
    minimum_supplier_count = procurement_settings_dict(db)["minimum_supplier_count"]
    if distinct_supplier_count(eligible_quotes(req, req.quotes)) < minimum_supplier_count:
        raise HTTPException(409, f"At least {minimum_supplier_count} distinct eligible suppliers are required before approval")
    approval = models.Approval(purchase_request_id=request_id, recommendation_id=req.recommendation.id, approver=user.email, status=payload.decision, comment=payload.comment)
    db.add(approval)
    if payload.decision == "APPROVED":
        req.status = "APPROVED"
        log_event(db, request_id, "APPROVAL_GRANTED", f"Recommendation approved by {user.email}.", actor=user.email, details={"comment": payload.comment})
    elif payload.decision == "REJECTED":
        req.status = "REJECTED"
        log_event(db, request_id, "APPROVAL_REJECTED", f"Recommendation rejected by {user.email}.", actor=user.email, details={"comment": payload.comment})
    else:
        req.status = "NEEDS_REVIEW"
        log_event(db, request_id, "CHANGES_REQUESTED", f"Changes requested by {user.email}.", actor=user.email, details={"comment": payload.comment})
    db.commit()
    db.refresh(approval)
    return {"approval_id": approval.id, "status": approval.status, "request_status": req.status}


@router.post("/purchase-requests/{request_id}/purchase-order")
def create_draft_po(
    request_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_roles("APPROVER")),
):
    req = get_purchase_request_for_user(db, request_id, user)
    existing = db.query(models.PurchaseOrder).filter_by(purchase_request_id=request_id).first()
    if existing:
        return po_dict(existing)
    if req.status != "APPROVED" or not req.recommendation or not req.recommendation.recommended_quote_id:
        raise HTTPException(409, "A draft PO can only be generated after an authorized human approval")
    quote = db.query(models.Quote).filter_by(id=req.recommendation.recommended_quote_id).first()
    po = models.PurchaseOrder(po_number=f"DRAFT-PO-{uuid.uuid4().hex[:8].upper()}", purchase_request_id=request_id, quote_id=quote.id, vendor_name=quote.vendor_name, total_amount=quote.total_amount, currency=quote.currency, status="DRAFT")
    db.add(po)
    req.status = "PO_DRAFTED"
    log_event(db, request_id, "DRAFT_PO_CREATED", f"Draft purchase order {po.po_number} created. It has not been sent to the supplier.", actor=user.email, details={"po_number": po.po_number, "vendor_name": po.vendor_name, "total_amount": po.total_amount})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(models.PurchaseOrder).filter_by(purchase_request_id=request_id).first()
        if existing:
            return po_dict(existing)
        raise
    db.refresh(po)
    return po_dict(po)


@router.post("/purchase-orders/{purchase_order_id}/performance")
def record_supplier_performance(
    purchase_order_id: int,
    payload: SupplierPerformanceCreate,
    user: models.User = Depends(require_roles("REQUESTER")),
    db: Session = Depends(get_db),
):
    po = db.query(models.PurchaseOrder).filter_by(id=purchase_order_id).first()
    if not po:
        raise HTTPException(404, "Purchase order not found")
    request = db.query(models.PurchaseRequest).filter_by(id=po.purchase_request_id).first()
    if user.role == "REQUESTER" and request and request.created_by.casefold() != user.email.casefold():
        raise HTTPException(404, "Purchase order not found")
    existing = db.query(models.SupplierPerformance).filter_by(purchase_order_id=purchase_order_id).first()
    if existing:
        raise HTTPException(409, "Supplier performance has already been recorded for this purchase order")
    quote = db.query(models.Quote).filter_by(id=po.quote_id).first()
    supplier = quote.supplier if quote and quote.supplier else get_or_create_supplier(db, po.vendor_name)
    if quote and quote.supplier_id is None:
        quote.supplier_id = supplier.id
    performance = models.SupplierPerformance(
        purchase_order_id=po.id,
        supplier_id=supplier.id,
        vendor_name=supplier.name,
        on_time=payload.on_time,
        specification_matched=payload.specification_matched,
        quality_rating=payload.quality_rating,
        notes=payload.notes.strip(),
    )
    db.add(performance)
    log_event(db, po.purchase_request_id, "SUPPLIER_PERFORMANCE_RECORDED", f"Supplier performance recorded for {po.vendor_name}.", actor=user.email, details={"po_number": po.po_number, "on_time": payload.on_time, "specification_matched": payload.specification_matched, "quality_rating": payload.quality_rating})
    db.commit()
    db.refresh(performance)
    return performance_dict(performance)


@router.get("/suppliers/performance")
def get_supplier_performance(
    vendor_name: str,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    vendor_key = normalize_supplier_name(vendor_name)
    if not vendor_key:
        raise HTTPException(400, "Vendor name must not be empty")
    supplier = db.query(models.Supplier).filter_by(normalized_name=vendor_key).first()
    if supplier:
        records = supplier_performance_records(db, user, supplier_id=supplier.id)
    else:
        records = supplier_performance_records(db, user, vendor_key=vendor_key)
        if records:
            supplier = get_or_create_supplier(db, vendor_name)
            for record in records:
                record.supplier_id = supplier.id
                record.vendor_name = supplier.name
            db.commit()
            records = supplier_performance_records(db, user, supplier_id=supplier.id)
        else:
            return {
                "id": None,
                "supplier_id": None,
                "name": vendor_name.strip(),
                "vendor_name": vendor_name.strip(),
                "contact_name": "",
                "email": "",
                "phone": "",
                "notes": "",
                "quote_count": 0,
                "created_at": None,
                "updated_at": None,
                "order_count": 0,
                "on_time_rate": 0,
                "specification_match_rate": 0,
                "average_quality_rating": None,
                "reviews": [],
            }
    return supplier_summary(supplier, records)


@router.get("/suppliers")
def list_suppliers(
    search: str = "",
    category: str = "",
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    query = db.query(models.Supplier)
    if search.strip():
        pattern = f"%{search.strip()}%"
        query = query.filter(models.Supplier.name.ilike(pattern) | models.Supplier.email.ilike(pattern) | models.Supplier.category.ilike(pattern))
    if category.strip():
        query = query.filter(func.lower(models.Supplier.category) == category.strip().casefold())
    suppliers = query.order_by(models.Supplier.name.asc()).all()
    records = supplier_performance_records(db, user)
    records_by_supplier = {}
    for record in records:
        if record.supplier_id is not None:
            records_by_supplier.setdefault(record.supplier_id, []).append(record)
    result = []
    for supplier in suppliers:
        summary = supplier_summary(supplier, records_by_supplier.get(supplier.id, []))
        summary.pop("reviews")
        result.append(summary)
    return result


@router.post("/suppliers")
def create_supplier(
    payload: SupplierProfileCreate,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_roles("REQUESTER")),
):
    name = " ".join(payload.name.split())
    normalized_name = normalize_supplier_name(name)
    if db.query(models.Supplier).filter_by(normalized_name=normalized_name).first():
        raise HTTPException(409, "A supplier profile with this name already exists")
    supplier = models.Supplier(
        name=name,
        normalized_name=normalized_name,
        contact_name=payload.contact_name.strip(),
        email=payload.email.strip(),
        phone=payload.phone.strip(),
        address=payload.address.strip(),
        tax_identifier=payload.tax_identifier.strip().upper(),
        category=payload.category.strip(),
        notes=payload.notes.strip(),
    )
    db.add(supplier)
    db.flush()
    log_supplier_event(db, supplier, user, "VENDOR_CREATED", {"name": name})
    db.commit()
    db.refresh(supplier)
    return supplier_dict(supplier)


@router.get("/suppliers/{supplier_id}")
def get_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(get_current_user),
):
    supplier = db.query(models.Supplier).filter_by(id=supplier_id).first()
    if not supplier:
        raise HTTPException(404, "Supplier profile not found")
    return supplier_dict(supplier)


@router.patch("/suppliers/{supplier_id}")
def update_supplier(
    supplier_id: int,
    payload: SupplierProfileUpdate,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_roles("REQUESTER")),
):
    supplier = db.query(models.Supplier).filter_by(id=supplier_id).first()
    if not supplier:
        raise HTTPException(404, "Supplier profile not found")
    name = " ".join(payload.name.split())
    normalized_name = normalize_supplier_name(name)
    duplicate = db.query(models.Supplier).filter(
        models.Supplier.normalized_name == normalized_name,
        models.Supplier.id != supplier_id,
    ).first()
    if duplicate:
        raise HTTPException(409, "A supplier profile with this name already exists")
    supplier.name = name
    supplier.normalized_name = normalized_name
    supplier.contact_name = payload.contact_name.strip()
    supplier.email = payload.email.strip()
    supplier.phone = payload.phone.strip()
    supplier.address = payload.address.strip()
    supplier.tax_identifier = payload.tax_identifier.strip().upper()
    supplier.category = payload.category.strip()
    supplier.notes = payload.notes.strip()
    db.query(models.Quote).filter_by(supplier_id=supplier.id).update(
        {models.Quote.vendor_name: name}, synchronize_session=False
    )
    db.query(models.SupplierPerformance).filter_by(supplier_id=supplier.id).update(
        {models.SupplierPerformance.vendor_name: name}, synchronize_session=False
    )
    db.query(models.PurchaseOrder).filter(
        models.PurchaseOrder.quote_id.in_(
            db.query(models.Quote.id).filter_by(supplier_id=supplier.id)
        )
    ).update({models.PurchaseOrder.vendor_name: name}, synchronize_session=False)
    log_supplier_event(db, supplier, user, "VENDOR_UPDATED", {"name": name})
    db.commit()
    db.refresh(supplier)
    return supplier_dict(supplier)


@router.post("/suppliers/{supplier_id}/deactivate")
def deactivate_supplier(
    supplier_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(require_roles("REQUESTER")),
):
    supplier = db.query(models.Supplier).filter_by(id=supplier_id).first()
    if supplier is None:
        raise HTTPException(404, "Supplier profile not found")
    if supplier.is_active:
        supplier.is_active = False
        log_supplier_event(db, supplier, user, "VENDOR_DEACTIVATED", {"name": supplier.name})
        db.commit()
        db.refresh(supplier)
    return supplier_dict(supplier)


@router.get("/suppliers/{supplier_id}/history")
def get_supplier_history(
    supplier_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    supplier = db.query(models.Supplier).filter_by(id=supplier_id).first()
    if supplier is None:
        raise HTTPException(404, "Supplier profile not found")
    quote_query = db.query(models.Quote).filter(models.Quote.vendor_id == supplier_id)
    if user.role == "REQUESTER":
        quote_query = quote_query.join(models.PurchaseRequest).filter(models.PurchaseRequest.created_by == user.email)
    quotes = quote_query.order_by(models.Quote.created_at.desc()).all()
    request_ids = sorted({quote.purchase_request_id for quote in quotes})
    requests = db.query(models.PurchaseRequest).filter(models.PurchaseRequest.id.in_(request_ids)).all() if request_ids else []
    purchase_orders = db.query(models.PurchaseOrder).filter(models.PurchaseOrder.quote_id.in_([quote.id for quote in quotes])).all() if quotes else []
    audit_events = db.query(models.SupplierAuditEvent).filter_by(supplier_id=supplier_id).order_by(models.SupplierAuditEvent.created_at.desc()).all()
    return {
        **supplier_dict(supplier),
        "quotes": [{"id": q.id, "vendor_name": q.vendor_name, "request_id": q.purchase_request_id, "request_number": q.purchase_request.request_number, "filename": q.original_filename, "total_amount": q.total_amount, "currency": q.currency, "created_at": q.created_at.isoformat() if q.created_at else None} for q in quotes],
        "requests": [{"id": r.id, "request_number": r.request_number, "title": r.title, "status": r.status} for r in requests],
        "purchase_orders": [{"id": po.id, "po_number": po.po_number, "request_id": po.purchase_request_id, "total_amount": po.total_amount, "currency": po.currency, "status": po.status, "created_at": po.created_at.isoformat() if po.created_at else None} for po in purchase_orders],
        "audit_events": [{"id": event.id, "actor": event.actor, "event_type": event.event_type, "details": event.details, "created_at": event.created_at.isoformat() if event.created_at else None} for event in audit_events],
    }


@router.get("/suppliers/{supplier_id}/performance")
def get_supplier_performance_by_id(
    supplier_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    supplier = db.query(models.Supplier).filter_by(id=supplier_id).first()
    if not supplier:
        raise HTTPException(404, "Supplier profile not found")
    records = supplier_performance_records(db, user, supplier_id=supplier_id)
    return supplier_summary(supplier, records)


@router.get("/purchase-requests/{request_id}/audit")
def get_audit(
    request_id: int,
    db: Session = Depends(get_db),
    user: models.User = Depends(get_current_user),
):
    get_purchase_request_for_user(db, request_id, user)
    events = db.query(models.AuditEvent).filter_by(purchase_request_id=request_id).order_by(models.AuditEvent.created_at.asc()).all()
    return [{"id": e.id, "actor": e.actor, "event_type": e.event_type, "message": e.message, "details": e.details, "created_at": e.created_at.isoformat()} for e in events]
