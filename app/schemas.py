
from pydantic import BaseModel, ConfigDict, Field, EmailStr
from typing import Optional, Literal
from decimal import Decimal
from datetime import datetime, date


# -------------------------------
# PLAN SCHEMAS
# -------------------------------

class PlanCreate(BaseModel):
    name: str
    price: Decimal = Field(gt=0)
    billing_interval: str
    trial_days: int = Field(default=0, ge=0)
    features: Optional[dict] = None


class PlanUpdate(BaseModel):
    name: Optional[str] = None
    price: Optional[Decimal] = Field(default=None, gt=0)
    billing_interval: Optional[str] = None
    trial_days: Optional[int] = Field(default=None, ge=0)
    features: Optional[dict] = None


class PlanResponse(BaseModel):
    id: int
    name: str
    price: Decimal
    billing_interval: str
    trial_days: int
    features: Optional[dict]
    is_archived: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# -------------------------------
# CUSTOMER SCHEMAS
# -------------------------------

class CustomerCreate(BaseModel):
    name: str
    email: str
    company_name: Optional[str] = None
    phone: Optional[str] = None


class CustomerUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    company_name: Optional[str] = None
    phone: Optional[str] = None


class CustomerResponse(BaseModel):
    id: int
    name: str
    email: str
    phone: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


# -------------------------------
# SUBSCRIPTION SCHEMAS
# -------------------------------

class SubscriptionCreate(BaseModel):
    customer_id: int
    plan_id: int


class SubscriptionResponse(BaseModel):
    id: int
    customer_id: int
    plan_id: int
    status: str

    start_date: datetime
    end_date: Optional[datetime] = None

    is_paused: bool = False
    paused_at: Optional[datetime] = None

    scheduled_plan_id: Optional[int] = None
    cancel_at_period_end: bool = False

    status_changed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SubscriptionStatusUpdate(BaseModel):
    status: str


class SubscriptionPlanChange(BaseModel):
    plan_id: int = Field(gt=0)
    change_type: Literal["immediate", "next_cycle"] = "immediate"


class SubscriptionCancellation(BaseModel):
    cancel_at_period_end: bool = False


# -------------------------------
# BILLING CYCLE SCHEMAS
# -------------------------------

class BillingCycleCreate(BaseModel):
    subscription_id: int


class BillingCycleResponse(BaseModel):
    id: int
    subscription_id: int
    customer_id: int

    cycle_start_date: date
    cycle_end_date: date
    renewal_date: date

    invoice_number: Optional[str] = None
    status: str

    invoice_job_triggered_at: Optional[datetime] = None

    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BillingCycleStatusUpdate(BaseModel):
    status: str


# -------------------------------
# INVOICE SCHEMAS
# -------------------------------

class InvoiceCreate(BaseModel):
    subscription_id: int
    tax_rate_percent: Decimal = Field(default=18, ge=0, le=100)


class InvoiceResponse(BaseModel):
    id: int
    invoice_number: str
    subscription_id: int
    customer_id: int
    customer_name: Optional[str] = None
    customer_email: Optional[str] = None
    customer_phone: Optional[str] = None
    plan_name: Optional[str] = None
    plan_billing_interval: Optional[str] = None
    invoice_date: datetime
    due_date: datetime
    subtotal: Decimal
    tax_amount: Decimal
    credit_applied: Decimal
    total_amount: Decimal
    status: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class InvoiceStatusUpdate(BaseModel):
    status: str


# -------------------------------
# PAYMENT SCHEMAS
# -------------------------------

class PaymentCreate(BaseModel):
    invoice_id: int
    payment_method: str


class PaymentResponse(BaseModel):
    id: int
    invoice_id: int

    payment_reference: Optional[str] = None
    amount: Decimal
    payment_method: str
    status: str

    payment_date: Optional[datetime] = None

    created_at: datetime
    updated_at: datetime
    attempt_count: int = 0
    next_retry_at: Optional[datetime] = None
    last_failure_reason: Optional[str] = None
    retry_exhausted_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class PaymentDetailResponse(PaymentResponse):
    invoice_number: Optional[str] = None
    transaction_id: Optional[str] = None
    attempt_number: Optional[int] = None
    failure_reason: Optional[str] = None
    attempted_at: Optional[datetime] = None


class PaymentStatusUpdate(BaseModel):
    status: str


class PaymentWebhookRequest(BaseModel):
    payment_id: int
    transaction_id: str
    event_type: Literal[
        "payment_success",
        "payment_failed",
        "payment_refunded"
    ]
    payload: Optional[dict] = None


# -------------------------------
# AUDIT LOG SCHEMAS
# -------------------------------

class AuditLogCreate(BaseModel):
    entity_type: Literal[
        "plan",
        "customer",
        "subscription",
        "invoice",
        "payment"
    ]

    entity_id: int
    action: str

    old_value: Optional[dict] = None
    new_value: Optional[dict] = None

    performed_by: Optional[int] = None


class AuditLogResponse(BaseModel):
    id: int
    entity_type: str
    entity_id: int
    action: str

    old_value: Optional[dict] = None
    new_value: Optional[dict] = None

    performed_by: Optional[int] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# -------------------------------
# USER AUTHENTICATION SCHEMAS
# -------------------------------

class UserSignup(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    phone: Optional[str] = None


class UserSignin(BaseModel):
    email: EmailStr
    password: str


class UserPasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class UserResponse(BaseModel):
    id: int
    name: str
    email: EmailStr
    role: str

    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
