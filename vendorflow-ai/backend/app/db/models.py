from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class PurchaseRequest(Base):
    __tablename__ = "purchase_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    request_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(80), default="General")
    quantity: Mapped[int] = mapped_column(Integer)
    unit: Mapped[str] = mapped_column(String(32), default="unit")
    budget_amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    required_by: Mapped[str | None] = mapped_column(String(32), nullable=True)
    delivery_state: Mapped[str | None] = mapped_column(String(80), nullable=True)
    delivery_pincode: Mapped[str | None] = mapped_column(String(6), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="DRAFT")
    created_by: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    quotes: Mapped[list["Quote"]] = relationship(back_populates="purchase_request", cascade="all, delete-orphan")
    recommendation: Mapped["Recommendation | None"] = relationship(back_populates="purchase_request", uselist=False, cascade="all, delete-orphan")
    approvals: Mapped[list["Approval"]] = relationship(back_populates="purchase_request", cascade="all, delete-orphan")
    purchase_order: Mapped["PurchaseOrder | None"] = relationship(back_populates="purchase_request", uselist=False)


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(160))
    normalized_name: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    contact_name: Mapped[str] = mapped_column(String(120), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    tax_identifier: Mapped[str] = mapped_column(String(32), default="")
    category: Mapped[str] = mapped_column(String(80), default="General")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    quotes: Mapped[list["Quote"]] = relationship(back_populates="supplier", foreign_keys="Quote.supplier_id")
    performance_records: Mapped[list["SupplierPerformance"]] = relationship(back_populates="supplier")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(24))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ProcurementSettings(Base):
    __tablename__ = "procurement_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    minimum_supplier_count: Mapped[int] = mapped_column(Integer, default=2)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Quote(Base):
    __tablename__ = "quotes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    purchase_request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"))
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True, index=True)
    vendor_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True, index=True)
    vendor_name: Mapped[str] = mapped_column(String(160))
    original_filename: Mapped[str] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(500))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    subtotal: Mapped[float] = mapped_column(Float)
    subtotal_reported: Mapped[bool] = mapped_column(Boolean, default=False)
    tax_amount: Mapped[float] = mapped_column(Float, default=0)
    tax_amount_reported: Mapped[bool] = mapped_column(Boolean, default=False)
    gst_type: Mapped[str] = mapped_column(String(16), default="UNSPECIFIED")
    supplier_gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    shipping_amount: Mapped[float] = mapped_column(Float, default=0)
    shipping_amount_reported: Mapped[bool] = mapped_column(Boolean, default=False)
    total_amount: Mapped[float] = mapped_column(Float)
    total_amount_reported: Mapped[bool] = mapped_column(Boolean, default=False)
    delivery_days: Mapped[int] = mapped_column(Integer)
    warranty_months: Mapped[int] = mapped_column(Integer, default=0)
    specification_match: Mapped[float] = mapped_column(Float, default=80)
    extraction_method: Mapped[str] = mapped_column(String(32), default="RULE_BASED")
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    field_sources: Mapped[dict] = mapped_column(JSON, default=dict)
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    source_document_checked: Mapped[bool] = mapped_column(Boolean, default=False)
    source_checked_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    purchase_request: Mapped[PurchaseRequest] = relationship(back_populates="quotes")
    supplier: Mapped[Supplier | None] = relationship(back_populates="quotes", foreign_keys=[supplier_id])


class Recommendation(Base):
    __tablename__ = "recommendations"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    purchase_request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"), unique=True)
    recommended_quote_id: Mapped[int | None] = mapped_column(ForeignKey("quotes.id"), nullable=True)
    score_total: Mapped[float] = mapped_column(Float, default=0)
    score_breakdown: Mapped[dict] = mapped_column(JSON, default=dict)
    explanation: Mapped[str] = mapped_column(Text, default="")
    risks: Mapped[list] = mapped_column(JSON, default=list)
    risk_findings: Mapped[list] = mapped_column(JSON, default=list)
    policy_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    is_stale: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    purchase_request: Mapped[PurchaseRequest] = relationship(back_populates="recommendation")


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    purchase_request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"))
    recommendation_id: Mapped[int] = mapped_column(ForeignKey("recommendations.id"))
    approver: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(32))
    comment: Mapped[str] = mapped_column(Text, default="")
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    purchase_request: Mapped[PurchaseRequest] = relationship(back_populates="approvals")


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    po_number: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    purchase_request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"), unique=True)
    quote_id: Mapped[int] = mapped_column(ForeignKey("quotes.id"))
    vendor_name: Mapped[str] = mapped_column(String(160))
    total_amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(32), default="DRAFT")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    purchase_request: Mapped[PurchaseRequest] = relationship(back_populates="purchase_order")
    quote: Mapped[Quote] = relationship()


class SupplierPerformance(Base):
    __tablename__ = "supplier_performance"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    purchase_order_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), unique=True, index=True)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"), nullable=True, index=True)
    vendor_name: Mapped[str] = mapped_column(String(160), index=True)
    on_time: Mapped[bool] = mapped_column(Boolean)
    specification_matched: Mapped[bool] = mapped_column(Boolean)
    quality_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    purchase_order: Mapped[PurchaseOrder] = relationship()
    supplier: Mapped[Supplier | None] = relationship(back_populates="performance_records")


class SupplierAuditEvent(Base):
    __tablename__ = "supplier_audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), index=True)
    actor: Mapped[str] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    purchase_request_id: Mapped[int] = mapped_column(ForeignKey("purchase_requests.id"), index=True)
    actor: Mapped[str] = mapped_column(String(120), default="system")
    event_type: Mapped[str] = mapped_column(String(80))
    message: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
