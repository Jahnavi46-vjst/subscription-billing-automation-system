
from sqlalchemy import (
    Column, Integer, String, Numeric, DateTime, Date,
    JSON, ForeignKey, CheckConstraint, Boolean
)
from sqlalchemy.sql import func
from uuid import uuid4
from app.database import Base


# -------------------------------
# 1. PLANS TABLE
# -------------------------------
class Plan(Base):
    __tablename__ = "plans"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    billing_interval = Column(String(20), nullable=False)
    trial_days = Column(Integer, nullable=False, default=0, server_default="0")
    features = Column(JSON, nullable=True)
    is_archived = Column(Boolean, nullable=False, default=False, server_default="false")

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )


# -------------------------------
# 2. CUSTOMERS TABLE
# -------------------------------
class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, unique=True)
    name = Column(String(150), nullable=False)
    email = Column(String(255), nullable=False, unique=True, index=True)
    phone = Column(String(20), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )


# -------------------------------
# 3. USERS TABLE
# -------------------------------
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    email = Column(String(255), nullable=False, unique=True, index=True)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False, default="user", server_default="user")

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )


# -------------------------------
# 4. SUBSCRIPTIONS TABLE
# -------------------------------
class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    plan_id = Column(Integer, ForeignKey("plans.id"), nullable=False)

    # Subscription lifecycle
    status = Column(String(20), nullable=False, default="trial")
    start_date = Column(DateTime(timezone=True), nullable=False)
    end_date = Column(DateTime(timezone=True), nullable=True)

    # Pause/resume
    is_paused = Column(Boolean, nullable=False, default=False, server_default="false")
    paused_at = Column(DateTime(timezone=True), nullable=True)

    # Scheduled plan change
    scheduled_plan_id = Column(
        Integer,
        ForeignKey("plans.id"),
        nullable=True
    )

    # End-of-cycle cancellation
    cancel_at_period_end = Column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false"
    )

    status_changed_at = Column(DateTime(timezone=True), server_default=func.now())

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('trial', 'active', 'past_due', 'cancelled')",
            name="check_subscription_status"
        ),
    )


# -------------------------------
# 5. BILLING CYCLES TABLE
# -------------------------------
class BillingCycle(Base):
    __tablename__ = "billing_cycles"

    id = Column(Integer, primary_key=True, index=True)

    subscription_id = Column(
        Integer, ForeignKey("subscriptions.id"), nullable=False
    )
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)

    cycle_start_date = Column(Date, nullable=False)
    cycle_end_date = Column(Date, nullable=False)
    renewal_date = Column(Date, nullable=False)

    invoice_number = Column(String(50), nullable=True)
    status = Column(String(20), nullable=False, default="pending")

    # Scheduler idempotency tracking
    invoice_job_triggered_at = Column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'completed')",
            name="check_billing_cycle_status"
        ),
    )


# -------------------------------
# 6. INVOICES TABLE
# -------------------------------
def generate_invoice_number():
    return f"INV-{uuid4().hex[:12].upper()}"


class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    invoice_number = Column(
        String(50),
        unique=True,
        nullable=False,
        default=generate_invoice_number
    )

    subscription_id = Column(
        Integer, ForeignKey("subscriptions.id"), nullable=False
    )
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    customer_name = Column(String(150), nullable=True)
    customer_email = Column(String(255), nullable=True)
    customer_phone = Column(String(20), nullable=True)
    plan_name = Column(String(100), nullable=True)
    plan_billing_interval = Column(String(20), nullable=True)

    invoice_date = Column(DateTime(timezone=True), nullable=False)
    due_date = Column(DateTime(timezone=True), nullable=False)

    subtotal = Column(Numeric(10, 2), nullable=False)
    tax_amount = Column(Numeric(10, 2), nullable=False, default=0)
    credit_applied = Column(
    Numeric(10, 2),
    nullable=False,
    default=0,
    server_default="0"
)
    total_amount = Column(Numeric(10, 2), nullable=False)

    status = Column(
        String(20),
        nullable=False,
        default="unpaid",
        server_default="unpaid"
    )

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'paid', 'unpaid', 'void', 'failed')",
            name="check_invoice_status"
        ),
    )

# -------------------------------
# CUSTOMER CREDIT LEDGER
# -------------------------------
class CustomerCredit(Base):
    __tablename__ = "customer_credits"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(
        Integer,
        ForeignKey("customers.id"),
        nullable=False
    )
    subscription_id = Column(
        Integer,
        ForeignKey("subscriptions.id"),
        nullable=False
    )

    original_amount = Column(Numeric(10, 2), nullable=False)
    remaining_amount = Column(
        Numeric(10, 2),
        nullable=False
    )

    source = Column(String(100), nullable=False)
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "original_amount > 0 AND remaining_amount >= 0 "
            "AND remaining_amount <= original_amount",
            name="check_customer_credit_amounts"
        ),
    )

# -------------------------------
# CREDIT APPLICATION HISTORY
# -------------------------------
class CreditApplication(Base):
    __tablename__ = "credit_applications"

    id = Column(Integer, primary_key=True, index=True)

    customer_credit_id = Column(
        Integer,
        ForeignKey("customer_credits.id"),
        nullable=False
    )
    invoice_id = Column(
        Integer,
        ForeignKey("invoices.id"),
        nullable=False
    )

    applied_amount = Column(Numeric(10, 2), nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "applied_amount > 0",
            name="check_credit_application_amount"
        ),
    )


# -------------------------------
# 7. PAYMENTS TABLE
# -------------------------------
class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id"), nullable=False)

    payment_reference = Column(String(100), unique=True, nullable=True)
    amount = Column(Numeric(10, 2), nullable=False)
    payment_method = Column(String(50), nullable=False)

    status = Column(String(20), nullable=False, default="pending")
    payment_date = Column(DateTime(timezone=True), nullable=True)

        # Retry tracking
    attempt_count = Column(
        Integer,
        nullable=False,
        default=0,
        server_default="0"
    )
    next_retry_at = Column(DateTime(timezone=True), nullable=True)
    last_failure_reason = Column(String(255), nullable=True)
    retry_exhausted_at = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'success', 'failed', 'refunded')",
            name="check_payment_status"
        ),
    )


# -------------------------------
# 8. PAYMENT ATTEMPTS TABLE
# -------------------------------
class PaymentAttempt(Base):
    __tablename__ = "payment_attempts"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(
        Integer,
        ForeignKey("payments.id"),
        nullable=False
    )
    attempt_number = Column(Integer, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    status = Column(String(20), nullable=False)
    transaction_id = Column(String(100), unique=True, nullable=False)
    failure_reason = Column(String(255), nullable=True)

    attempted_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now()
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "status IN ('success', 'failed')",
            name="check_payment_attempt_status"
        ),
        CheckConstraint(
            "attempt_number >= 1",
            name="check_payment_attempt_number"
        ),
    )


# -------------------------------
# 9. REFUNDS TABLE
# -------------------------------
class Refund(Base):
    __tablename__ = "refunds"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(
        Integer,
        ForeignKey("payments.id"),
        nullable=False
    )
    invoice_id = Column(
        Integer,
        ForeignKey("invoices.id"),
        nullable=False
    )

    refund_reference = Column(
        String(100),
        unique=True,
        nullable=False
    )
    amount = Column(Numeric(10, 2), nullable=False)
    reason = Column(String(255), nullable=True)
    status = Column(
        String(20),
        nullable=False,
        default="processed"
    )

    processed_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )
    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    __table_args__ = (
        CheckConstraint(
            "amount > 0",
            name="check_refund_amount"
        ),
        CheckConstraint(
            "status IN ('pending', 'processed', 'failed')",
            name="check_refund_status"
        ),
    )


# -------------------------------
# 10. WEBHOOK EVENTS TABLE
# -------------------------------
class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id = Column(Integer, primary_key=True, index=True)
    payment_id = Column(
        Integer,
        ForeignKey("payments.id"),
        nullable=False
    )

    event_type = Column(String(50), nullable=False)
    payload = Column(JSON, nullable=True)
    status = Column(
        String(20),
        nullable=False,
        default="pending"
    )
    processing_attempts = Column(
        Integer,
        nullable=False,
        default=0
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )
    processed_at = Column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "event_type IN "
            "('payment_success', 'payment_failed', 'payment_refunded')",
            name="check_webhook_event_type"
        ),
        CheckConstraint(
            "status IN ('pending', 'processed', 'failed')",
            name="check_webhook_event_status"
        ),
    )

# -------------------------------
# 8. AUDIT LOGS TABLE
# -------------------------------
class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)

    entity_type = Column(String(30), nullable=False)
    entity_id = Column(Integer, nullable=False)
    action = Column(String(100), nullable=False)

    old_value = Column(JSON, nullable=True)
    new_value = Column(JSON, nullable=True)

    performed_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint(
            "entity_type IN ('plan', 'customer', 'subscription', 'invoice', 'payment')",
            name="check_audit_entity_type"
        ),
    )
