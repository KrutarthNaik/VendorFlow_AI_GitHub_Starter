from datetime import date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator


def normalized_account_email(value: str) -> str:
    email = value.strip().casefold()
    local, separator, domain = email.partition("@")
    if not separator or not local or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise ValueError("Enter a valid email address")
    return email


class PurchaseRequestCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(default="", max_length=3000)
    category: str = Field(default="General", max_length=80)
    quantity: int = Field(gt=0, le=100000)
    unit: str = Field(default="unit", max_length=32)
    budget_amount: float = Field(gt=0)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    required_by: date | None = None
    delivery_state: str | None = Field(default=None, max_length=80)
    delivery_pincode: str | None = Field(default=None, pattern=r"^\d{6}$")

    @field_validator("currency")
    @classmethod
    def currency_upper(cls, value: str) -> str:
        currency = value.upper()
        if currency not in {"INR", "USD", "EUR"}:
            raise ValueError("Currency must be INR, USD or EUR")
        return currency

    @field_validator("delivery_state", "delivery_pincode")
    @classmethod
    def strip_delivery_location(cls, value: str | None) -> str | None:
        return value.strip() or None if value else None


class PurchaseRequestUpdate(PurchaseRequestCreate):
    pass


class PurchaseRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    request_number: str
    title: str
    description: str
    category: str
    quantity: int
    unit: str
    budget_amount: float
    currency: str
    required_by: str | None
    delivery_state: str | None = None
    delivery_pincode: str | None = None
    status: str
    created_by: str
    created_at: str | None = None


class QuoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    purchase_request_id: int
    vendor_name: str
    original_filename: str
    currency: str
    subtotal: float
    subtotal_reported: bool = False
    tax_amount: float
    tax_amount_reported: bool = False
    gst_type: str = "UNSPECIFIED"
    supplier_gstin: str | None = None
    shipping_amount: float
    shipping_amount_reported: bool = False
    total_amount: float
    total_amount_reported: bool = False
    components_match_total: bool | None = None
    delivery_days: int
    warranty_months: int
    specification_match: float
    extraction_method: str
    needs_review: bool
    field_sources: dict[str, str] = Field(default_factory=dict)
    source_document_checked: bool = False
    source_checked_by: str | None = None
    source_checked_at: str | None = None


class QuoteReview(BaseModel):
    source_document_checked: Literal[True]
    currency: Literal["INR", "USD", "EUR"]
    subtotal: float = Field(ge=0)
    tax_amount: float = Field(ge=0)
    shipping_amount: float = Field(ge=0)
    total_amount: float = Field(gt=0)
    delivery_days: int = Field(gt=0, le=3650)
    warranty_months: int = Field(ge=0, le=1200)
    specification_match: float = Field(ge=0, le=100)
    gst_type: str = Field(pattern="^(IGST|CGST_SGST|UNSPECIFIED)$")
    supplier_gstin: str = Field(default="", max_length=15)

    @field_validator("supplier_gstin")
    @classmethod
    def normalize_gstin(cls, value: str) -> str:
        return value.strip().upper()


class AnalysisOut(BaseModel):
    request_id: int
    status: str
    policy_passed: bool
    policy_checks: list[dict]
    risk_findings: list[dict] = Field(default_factory=list)
    recommendation: dict | None
    quotes: list[dict]


class ApprovalCreate(BaseModel):
    decision: str = Field(pattern="^(APPROVED|REJECTED|CHANGES_REQUESTED)$")
    comment: str = Field(default="", max_length=1000)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return normalized_account_email(value)


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(pattern="^(ADMIN|REQUESTER|APPROVER)$")

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return normalized_account_email(value)

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Name must contain at least two non-space characters")
        return value


class UserActiveUpdate(BaseModel):
    is_active: bool


class ProcurementSettingsUpdate(BaseModel):
    minimum_supplier_count: int = Field(ge=2, le=100)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=12, max_length=256)


class AuditEventOut(BaseModel):
    id: int
    actor: str
    event_type: str
    message: str
    details: dict
    created_at: str


class SupplierPerformanceCreate(BaseModel):
    order_fulfilled: bool
    on_time: bool
    specification_matched: bool
    quality_rating: int | None = Field(default=None, ge=1, le=5)
    notes: str = Field(default="", max_length=1000)

    @field_validator("order_fulfilled")
    @classmethod
    def require_fulfilled_order(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Supplier performance can only be recorded after order fulfillment")
        return value


class SupplierProfileCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    contact_name: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)
    address: str = Field(default="", max_length=1000)
    tax_identifier: str = Field(default="", max_length=32)
    category: str = Field(default="General", min_length=1, max_length=80)
    notes: str = Field(default="", max_length=2000)

    @field_validator("name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Supplier name must contain at least two non-space characters")
        return value

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        value = value.strip()
        if value and ("@" not in value or value.startswith("@") or value.endswith("@")):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("category")
    @classmethod
    def valid_category(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Category must not be empty")
        return value.strip()


class SupplierProfileUpdate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    contact_name: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=254)
    phone: str = Field(default="", max_length=40)
    address: str = Field(default="", max_length=1000)
    tax_identifier: str = Field(default="", max_length=32)
    category: str = Field(default="General", min_length=1, max_length=80)
    notes: str = Field(default="", max_length=2000)

    @field_validator("email")
    @classmethod
    def valid_email(cls, value: str) -> str:
        value = value.strip()
        if value and ("@" not in value or value.startswith("@") or value.endswith("@")):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("name")
    @classmethod
    def non_whitespace_name(cls, value: str) -> str:
        if len(value.strip()) < 2:
            raise ValueError("Supplier name must contain at least two non-space characters")
        return value.strip()

    @field_validator("category")
    @classmethod
    def valid_category(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Category must not be empty")
        return value.strip()
