from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jwt.exceptions import InvalidTokenError
from app.tasks import scan_due_billing_cycles, invoice_generation_hook
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
import random
from typing import Optional
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timedelta, timezone, date
from uuid import uuid4
import calendar
import os
import hmac
import hashlib
import json
from app.database import engine, Base, test_connection, get_db
from app.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token
)
from app import models

from app.schemas import (
    PlanCreate, PlanUpdate, PlanResponse,
    CustomerCreate, CustomerUpdate, CustomerResponse,
    SubscriptionCreate, SubscriptionResponse,
    SubscriptionStatusUpdate, SubscriptionPlanChange, SubscriptionCancellation,
    BillingCycleCreate, BillingCycleResponse,
    BillingCycleStatusUpdate,
    InvoiceCreate, InvoiceResponse, InvoiceStatusUpdate,
    PaymentCreate, PaymentResponse, PaymentDetailResponse,
PaymentStatusUpdate, PaymentWebhookRequest,
    AuditLogCreate, AuditLogResponse,
    UserSignup, UserSignin, UserPasswordChange, UserResponse, TokenResponse
)

PAYMENT_WEBHOOK_SECRET = os.getenv("PAYMENT_WEBHOOK_SECRET")

if not PAYMENT_WEBHOOK_SECRET:
    raise RuntimeError("PAYMENT_WEBHOOK_SECRET is missing from environment")

app = FastAPI(
    title="Subscription Billing API",
    description="Backend API for Subscription Billing Automation",
    version="1.0.0",
    openapi_tags=[
        {"name": "System", "description": "System and database health APIs"},
        {"name": "Plan Management", "description": "Create, retrieve, update and archive plans"},
        {"name": "Customer Management", "description": "Customer management APIs"},
        {"name": "Subscription Management", "description": "Subscription lifecycle and plan management"},
        {"name": "Billing Cycle Management", "description": "Billing cycle management APIs"},
        {"name": "Invoice Management", "description": "Invoice generation and management"},
        {"name": "Payment Management", "description": "Payment record management"},
        {"name": "Payment Processing", "description": "Mock payment gateway and retry processing"},
        {"name": "Payment Webhooks", "description": "Payment webhook event handling"},
        {"name": "Refund Management", "description": "Refund calculation and processing"},
        {"name": "Billing Automation", "description": "Automated billing cycle scanning"},
        {"name": "Audit Logs", "description": "Audit log management"},
        {"name": "Authentication", "description": "User signup, signin and profile APIs"}
    ]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://localhost:5174",
        "http://localhost:5176",
        "http://localhost:5178",
        "http://localhost:5179",
        "http://localhost:5180",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(bind=engine)


# =====================================================
# COMMON HELPERS
# =====================================================

def utc_now():
    return datetime.now(timezone.utc)


def add_audit_log(
    db: Session,
    entity_type: str,
    entity_id: int,
    action: str,
    old_value: dict = None,
    new_value: dict = None,
    performed_by: int = None
):
    entry = models.AuditLog(
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        old_value=old_value,
        new_value=new_value,
        performed_by=performed_by
    )
    db.add(entry)


def calculate_next_cycle_date(
    start_date: date,
    billing_interval: str
):
    interval = billing_interval.lower()

    if interval == "monthly":
        month = start_date.month + 1
        year = start_date.year

        if month > 12:
            month = 1
            year += 1

        day = min(
            start_date.day,
            calendar.monthrange(year, month)[1]
        )

        return date(year, month, day)

    if interval in ("yearly", "annual", "annually"):
        year = start_date.year + 1

        day = min(
            start_date.day,
            calendar.monthrange(year, start_date.month)[1]
        )

        return date(year, start_date.month, day)

    return None


def create_subscription_billing_cycle(
    db: Session,
    subscription: models.Subscription,
    plan: models.Plan,
    cycle_start: date = None
):
    cycle_start = cycle_start or date.today()

    cycle_end = calculate_next_cycle_date(
        cycle_start,
        plan.billing_interval
    )

    if cycle_end is None:
        raise HTTPException(
            status_code=400,
            detail="Unsupported billing interval"
        )

    existing = db.query(models.BillingCycle).filter(
        models.BillingCycle.subscription_id == subscription.id,
        models.BillingCycle.cycle_start_date == cycle_start,
        models.BillingCycle.cycle_end_date == cycle_end
    ).first()

    if existing:
        return existing

    cycle = models.BillingCycle(
        subscription_id=subscription.id,
        customer_id=subscription.customer_id,
        cycle_start_date=cycle_start,
        cycle_end_date=cycle_end,
        renewal_date=cycle_end,
        status="pending"
    )

    db.add(cycle)
    return cycle


def commit_changes(db: Session):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Database constraint violation"
        )
    except Exception:
        db.rollback()
        raise


# =====================================================
# JWT AUTHENTICATION
# =====================================================

bearer_scheme = HTTPBearer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db)
):
    token = credentials.credentials

    try:
        payload = decode_access_token(token)
        user_id = payload.get("sub")

        if user_id is None:
            raise HTTPException(
                401,
                "Invalid authentication token",
                headers={"WWW-Authenticate": "Bearer"}
            )

        user_id = int(user_id)

    except HTTPException:
        raise

    except (InvalidTokenError, TypeError, ValueError):
        raise HTTPException(
            401,
            "Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"}
        )

    current_user = db.query(models.User).filter(
        models.User.id == user_id
    ).first()

    if current_user is None:
        raise HTTPException(
            401,
            "User not found",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return current_user

def require_admin(
    current_user: models.User = Depends(get_current_user)
):
    if (current_user.role or "").lower() != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )

    return current_user

def get_current_customer(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    customer = db.query(models.Customer).filter(
        models.Customer.user_id == current_user.id
    ).first()

    if customer is None:
        raise HTTPException(
            status_code=404,
            detail="Customer profile not found"
        )

    return customer


# GET LOGGED-IN USER
@app.get(
    "/auth/me",
    response_model=UserResponse
)
def read_current_user(
    current_user: models.User = Depends(get_current_user)
):
    return current_user



# =====================================================
# HOME AND DATABASE HEALTH
# =====================================================

@app.get("/")
def home():
    return {
        "message": "Subscription Billing API is running!"
    }


@app.get("/db-health")
def database_health():
    try:
        version = test_connection()

        return {
            "status": "connected",
            "database": "subscription_db",
            "postgresql_version": version
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Database connection failed: {str(e)}"
        )


# =====================================================
# PLAN APIs
# =====================================================

# CREATE PLAN
@app.post(
    "/plans",
    response_model=PlanResponse,
    status_code=201
)
def create_plan(
    plan: PlanCreate,
    db: Session = Depends(get_db)
):
    new_plan = models.Plan(**plan.model_dump())

    try:
        db.add(new_plan)
        db.flush()

        add_audit_log(
            db,
            "plan",
            new_plan.id,
            "plan_created",
            new_value={
                "name": new_plan.name,
                "price": float(new_plan.price),
                "billing_interval": new_plan.billing_interval,
                "trial_days": new_plan.trial_days,
                "features": new_plan.features
            }
        )

        db.commit()
        db.refresh(new_plan)
        return new_plan

    except Exception:
        db.rollback()
        raise


# GET ALL PLANS
@app.get(
    "/plans",
    response_model=list[PlanResponse]
)
def get_plans(
    include_archived: bool = False,
    db: Session = Depends(get_db)
):
    query = db.query(models.Plan)

    if not include_archived:
        query = query.filter(
            models.Plan.is_archived.is_(False)
        )

    return query.order_by(models.Plan.id).all()


# GET PLAN BY ID
@app.get(
    "/plans/{plan_id}",
    response_model=PlanResponse
)
def get_plan(
    plan_id: int,
    db: Session = Depends(get_db)
):
    plan = db.query(models.Plan).filter(
        models.Plan.id == plan_id
    ).first()

    if not plan:
        raise HTTPException(404, "Plan not found")

    return plan


# UPDATE PLAN
@app.put(
    "/plans/{plan_id}",
    response_model=PlanResponse
)
def update_plan(
    plan_id: int,
    plan_data: PlanCreate,
    db: Session = Depends(get_db)
):
    plan = db.query(models.Plan).filter(
        models.Plan.id == plan_id
    ).first()

    if not plan:
        raise HTTPException(404, "Plan not found")

    old_values = {
        "name": plan.name,
        "price": float(plan.price),
        "billing_interval": plan.billing_interval,
        "trial_days": plan.trial_days,
        "features": plan.features
    }

    try:
        for key, value in plan_data.model_dump().items():
            setattr(plan, key, value)

        add_audit_log(
            db,
            "plan",
            plan.id,
            "plan_updated",
            old_value=old_values,
            new_value=plan_data.model_dump(mode="json")
        )

        db.commit()
        db.refresh(plan)
        return plan

    except Exception:
        db.rollback()
        raise


# PARTIAL UPDATE PLAN
@app.patch(
    "/plans/{plan_id}",
    response_model=PlanResponse
)
def partial_update_plan(
    plan_id: int,
    plan_data: PlanUpdate,
    db: Session = Depends(get_db)
):
    plan = db.query(models.Plan).filter(
        models.Plan.id == plan_id
    ).first()

    if not plan:
        raise HTTPException(404, "Plan not found")

    updates = plan_data.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            400,
            "No fields provided for update"
        )

    old_values = {
        key: getattr(plan, key)
        for key in updates
    }

    try:
        for key, value in updates.items():
            setattr(plan, key, value)

        add_audit_log(
            db,
            "plan",
            plan.id,
            "plan_partially_updated",
            old_value=old_values,
            new_value=updates
        )

        db.commit()
        db.refresh(plan)
        return plan

    except Exception:
        db.rollback()
        raise


# ARCHIVE PLAN
@app.patch(
    "/plans/{plan_id}/archive",
    response_model=PlanResponse
)
def archive_plan(
    plan_id: int,
    db: Session = Depends(get_db)
):
    plan = db.query(models.Plan).filter(
        models.Plan.id == plan_id
    ).first()

    if not plan:
        raise HTTPException(404, "Plan not found")

    if plan.is_archived:
        raise HTTPException(
            400,
            "Plan is already archived"
        )

    try:
        plan.is_archived = True

        add_audit_log(
            db,
            "plan",
            plan.id,
            "plan_archived",
            old_value={"is_archived": False},
            new_value={"is_archived": True}
        )

        db.commit()
        db.refresh(plan)
        return plan

    except Exception:
        db.rollback()
        raise


# DELETE PLAN
@app.delete("/plans/{plan_id}")
def delete_plan(
    plan_id: int,
    db: Session = Depends(get_db)
):
    plan = db.query(models.Plan).filter(
        models.Plan.id == plan_id
    ).first()

    if not plan:
        raise HTTPException(404, "Plan not found")

    try:
        add_audit_log(
            db,
            "plan",
            plan.id,
            "plan_deleted",
            old_value={
                "name": plan.name,
                "price": float(plan.price)
            }
        )

        db.delete(plan)
        db.commit()

        return {
            "message": "Plan deleted successfully"
        }

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Cannot delete this plan because it is linked to existing subscriptions"
        )

    except Exception:
        db.rollback()
        raise


# =====================================================
# CUSTOMER APIs
# =====================================================

# CREATE CUSTOMER
@app.post(
    "/customers",
    response_model=CustomerResponse,
    status_code=201
)
def create_customer(
    customer: CustomerCreate,
    db: Session = Depends(get_db)
):
    new_customer = models.Customer(
        name=customer.name,
        email=customer.email,
        phone=customer.phone
    )

    try:
        db.add(new_customer)
        db.flush()

        add_audit_log(
            db,
            "customer",
            new_customer.id,
            "customer_created",
            new_value={
                "name": new_customer.name,
                "email": new_customer.email,
                "phone": new_customer.phone
            }
        )

        db.commit()
        db.refresh(new_customer)
        return new_customer

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Customer with this email already exists"
        )

    except Exception:
        db.rollback()
        raise

# GET ALL CUSTOMERS
@app.get(
    "/customers",
    response_model=list[CustomerResponse]
)
def get_customers(db: Session = Depends(get_db)):
    return db.query(models.Customer).order_by(
        models.Customer.id
    ).all()


# GET CUSTOMER BY ID
@app.get(
    "/customers/{customer_id}",
    response_model=CustomerResponse
)
def get_customer(
    customer_id: int,
    db: Session = Depends(get_db)
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()

    if not customer:
        raise HTTPException(404, "Customer not found")

    return customer


# UPDATE CUSTOMER
@app.put(
    "/customers/{customer_id}",
    response_model=CustomerResponse
)
def update_customer(
    customer_id: int,
    customer_data: CustomerCreate,
    db: Session = Depends(get_db)
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()

    if not customer:
        raise HTTPException(404, "Customer not found")

    old_values = {
        "name": customer.name,
        "email": customer.email,
        "phone": customer.phone
    }

    try:
        customer.name = customer_data.name
        customer.email = customer_data.email
        customer.phone = customer_data.phone

        add_audit_log(
            db,
            "customer",
            customer.id,
            "customer_updated",
            old_value=old_values,
            new_value={
                "name": customer.name,
                "email": customer.email,
                "phone": customer.phone
            }
        )

        db.commit()
        db.refresh(customer)
        return customer

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Customer with this email already exists"
        )

    except Exception:
        db.rollback()
        raise

# PARTIAL UPDATE CUSTOMER
@app.patch(
    "/customers/{customer_id}",
    response_model=CustomerResponse
)
def partial_update_customer(
    customer_id: int,
    customer_data: CustomerUpdate,
    db: Session = Depends(get_db)
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()

    if not customer:
        raise HTTPException(404, "Customer not found")

    updates = customer_data.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            400,
            "No fields provided for update"
        )

    allowed_fields = {"name", "email", "phone"}

    invalid_fields = set(updates) - allowed_fields
    if invalid_fields:
        raise HTTPException(
            422,
            f"Unsupported customer fields: {', '.join(invalid_fields)}"
        )

    old_values = {
        key: getattr(customer, key)
        for key in updates
    }

    try:
        for key, value in updates.items():
            setattr(customer, key, value)

        add_audit_log(
            db,
            "customer",
            customer.id,
            "customer_partially_updated",
            old_value=old_values,
            new_value=updates
        )

        db.commit()
        db.refresh(customer)
        return customer

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Customer with this email already exists"
        )

    except Exception:
        db.rollback()
        raise


# DELETE CUSTOMER
@app.delete("/customers/{customer_id}")
def delete_customer(
    customer_id: int,
    db: Session = Depends(get_db)
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == customer_id
    ).first()

    if not customer:
        raise HTTPException(404, "Customer not found")

    try:
        add_audit_log(
            db,
            "customer",
            customer.id,
            "customer_deleted",
            old_value={
                "name": customer.name,
                "email": customer.email,
                "phone": customer.phone
            }
        )

        db.delete(customer)
        db.commit()

        return {
            "message": "Customer deleted successfully"
        }

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            409,
            "Cannot delete customer because related records exist"
        )

    except Exception:
        db.rollback()
        raise

# =====================================================
# SUBSCRIPTION APIs
# =====================================================

# CREATE SUBSCRIPTION
@app.post(
    "/subscriptions",
    response_model=SubscriptionResponse,
    status_code=201
)
def create_subscription(
    subscription_data: SubscriptionCreate,
    db: Session = Depends(get_db)
):
    customer = db.query(models.Customer).filter(
        models.Customer.id == subscription_data.customer_id
    ).first()

    if not customer:
        raise HTTPException(404, "Customer not found")

    plan = db.query(models.Plan).filter(
        models.Plan.id == subscription_data.plan_id
    ).first()

    if not plan:
        raise HTTPException(404, "Plan not found")

    if plan.is_archived:
        raise HTTPException(
            400,
            "Cannot subscribe to an archived plan"
        )

    now = utc_now()
    trial_days = plan.trial_days or 0

    status = "trial" if trial_days > 0 else "active"

    end_date = (
        now + timedelta(days=trial_days)
        if trial_days > 0 else None
    )

    subscription = models.Subscription(
        customer_id=customer.id,
        plan_id=plan.id,
        status=status,
        start_date=now,
        end_date=end_date,
        status_changed_at=now
    )

    try:
        db.add(subscription)
        db.flush()

        add_audit_log(
            db,
            "subscription",
            subscription.id,
            "subscription_created",
            new_value={
                "customer_id": customer.id,
                "plan_id": plan.id,
                "status": status,
                "start_date": now.isoformat(),
                "end_date": end_date.isoformat() if end_date else None
            }
        )

        if status == "active":
            cycle = create_subscription_billing_cycle(
        db,
        subscription,
        plan,
        now.date()
    )
            invoice_generation_hook(
        db,
        cycle,
        subscription,
        now,
        tax_rate_percent=18
    )
            cycle.invoice_job_triggered_at = now

        db.commit()
        db.refresh(subscription)
        return subscription

    except Exception:
        db.rollback()
        raise


# GET LOGGED-IN CUSTOMER SUBSCRIPTIONS
@app.get(
    "/subscriptions",
    response_model=list[SubscriptionResponse]
)
def get_subscriptions(
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    return (
        db.query(models.Subscription)
        .filter(
            models.Subscription.customer_id == current_customer.id
        )
        .order_by(models.Subscription.id.desc())
        .all()
    )

# GET LOGGED-IN CUSTOMER SUBSCRIPTION
@app.get(
    "/subscriptions/{subscription_id}",
    response_model=SubscriptionResponse
)
def get_subscription(
    subscription_id: int,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == subscription_id,
        models.Subscription.customer_id == current_customer.id
    ).first()

    if not subscription:
        raise HTTPException(
            status_code=404,
            detail="Subscription not found"
        )

    return subscription



# GET LOGGED-IN CUSTOMER SUBSCRIPTION
@app.get(
    "/subscriptions/{subscription_id}",
    response_model=SubscriptionResponse
)
def get_subscription(
    subscription_id: int,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == subscription_id,
        models.Subscription.customer_id == current_customer.id
    ).first()

    if not subscription:
        raise HTTPException(
            status_code=404,
            detail="Subscription not found"
        )

    return subscription


# UPDATE SUBSCRIPTION STATUS
@app.patch(
    "/subscriptions/{subscription_id}/status",
    response_model=SubscriptionResponse
)
@app.patch(
    "/subscriptions/{subscription_id}/transition",
    response_model=SubscriptionResponse
)
def update_subscription_status(
    subscription_id: int,
    status_data: SubscriptionStatusUpdate,
    db: Session = Depends(get_db)
):
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == subscription_id
    ).first()

    if not subscription:
        raise HTTPException(404, "Subscription not found")

    allowed = {
        "trial": ["active", "cancelled"],
        "active": ["past_due", "cancelled"],
        "past_due": ["active", "cancelled"],
        "cancelled": []
    }

    old_status = subscription.status
    new_status = status_data.status.lower()

    if new_status not in allowed.get(old_status, []):
        raise HTTPException(
            400,
            f"Cannot change subscription from {old_status} to {new_status}"
        )

    now = utc_now()

    try:
        subscription.status = new_status
        subscription.status_changed_at = now
        subscription.updated_at = now

        if new_status == "cancelled":
            subscription.is_paused = False
            subscription.paused_at = None
            subscription.cancel_at_period_end = False
            subscription.scheduled_plan_id = None

        if old_status == "trial" and new_status == "active":
            plan = db.query(models.Plan).filter(
                models.Plan.id == subscription.plan_id
            ).first()

            if not plan:
                raise HTTPException(404, "Plan not found")

            create_subscription_billing_cycle(
                db,
                subscription,
                plan,
                now.date()
            )

        add_audit_log(
            db,
            "subscription",
            subscription.id,
            "subscription_status_changed",
            old_value={"status": old_status},
            new_value={"status": new_status}
        )

        db.commit()
        db.refresh(subscription)
        return subscription

    except Exception:
        db.rollback()
        raise


# CHANGE SUBSCRIPTION PLAN


@app.post(
    "/subscriptions/{subscription_id}/change-plan",
    response_model=SubscriptionResponse
)
def change_subscription_plan(
    subscription_id: int,
    plan_data: SubscriptionPlanChange,
    db: Session = Depends(get_db)
):
    try:
        subscription = db.query(models.Subscription).filter(
            models.Subscription.id == subscription_id
        ).with_for_update().first()

        if not subscription:
            raise HTTPException(404, "Subscription not found")

        if subscription.status != "active" or subscription.is_paused:
            raise HTTPException(
                400,
                "Plan can only be changed for active, unpaused subscriptions"
            )

        new_plan = db.query(models.Plan).filter(
            models.Plan.id == plan_data.plan_id
        ).first()

        if not new_plan:
            raise HTTPException(404, "Plan not found")

        if new_plan.is_archived:
            raise HTTPException(400, "Cannot change to an archived plan")

        if subscription.plan_id == new_plan.id:
            raise HTTPException(400, "Subscription is already using this plan")

        old_plan = db.query(models.Plan).filter(
            models.Plan.id == subscription.plan_id
        ).first()

        if not old_plan:
            raise HTTPException(404, "Current plan not found")

        if plan_data.change_type == "next_cycle":
            if subscription.cancel_at_period_end:
                raise HTTPException(
                    400,
                    "Cannot schedule a plan change for a cancelling subscription"
                )

            old_scheduled = subscription.scheduled_plan_id
            subscription.scheduled_plan_id = new_plan.id

            add_audit_log(
                db, "subscription", subscription.id,
                "subscription_plan_change_scheduled",
                old_value={"scheduled_plan_id": old_scheduled},
                new_value={"scheduled_plan_id": new_plan.id}
            )

        else:
            if old_plan.billing_interval.lower() != new_plan.billing_interval.lower():
                raise HTTPException(
                    400,
                    "Immediate plan changes require matching billing intervals"
                )

            today = date.today()

            current_cycle = (
                db.query(models.BillingCycle)
                .filter(
                    models.BillingCycle.subscription_id == subscription.id,
                    models.BillingCycle.cycle_start_date <= today,
                    models.BillingCycle.cycle_end_date > today
                )
                .order_by(
                    models.BillingCycle.cycle_start_date.desc()
                )
                .with_for_update()
                .first()
            )

            if not current_cycle:
                raise HTTPException(
                    409,
                    "No valid current billing cycle found for proration"
                )

            total_days = (
                current_cycle.cycle_end_date -
                current_cycle.cycle_start_date
            ).days

            remaining_days = (
                current_cycle.cycle_end_date - today
            ).days

            if total_days <= 0 or remaining_days <= 0:
                raise HTTPException(
                    409,
                    "Current billing cycle has invalid dates"
                )

            old_price = Decimal(str(old_plan.price))
            new_price = Decimal(str(new_plan.price))

            credit = (
                old_price * Decimal(remaining_days) /
                Decimal(total_days)
            ).quantize(Decimal("0.01"))

            charge = (
                new_price * Decimal(remaining_days) /
                Decimal(total_days)
            ).quantize(Decimal("0.01"))

            amount_due = charge - credit

            customer = db.query(models.Customer).filter(
                models.Customer.id == subscription.customer_id
            ).first()

            if not customer:
                raise HTTPException(404, "Customer not found")

            now = utc_now()
            invoice_number = None

            credit_earned = max(
                credit - charge,
                Decimal("0.00")
            )

            if credit_earned > Decimal("0.00"):
                credit_entry = models.CustomerCredit(
                    customer_id=customer.id,
                    subscription_id=subscription.id,
                    original_amount=credit_earned,
                    remaining_amount=credit_earned,
                    source="immediate_plan_downgrade"
                )

                db.add(credit_entry)
                db.flush()

                add_audit_log(
                    db,
                    "subscription",
                    subscription.id,
                    "subscription_credit_earned",
                    new_value={
                        "customer_credit_id": credit_entry.id,
                        "customer_id": customer.id,
                        "amount": str(credit_earned),
                        "remaining_amount": str(credit_earned),
                        "source": "immediate_plan_downgrade"
                    }
                )

            if amount_due > Decimal("0.00"):
                gross_amount = Decimal(str(amount_due)).quantize(
                    Decimal("0.01")
                )

                invoice_subtotal = (
                    gross_amount * Decimal("100") /
                    Decimal("118")
                ).quantize(Decimal("0.01"))

                invoice_tax = (
                    gross_amount - invoice_subtotal
                ).quantize(Decimal("0.01"))

                invoice = models.Invoice(
                    subscription_id=subscription.id,
                    customer_id=customer.id,
                    customer_name=customer.name,
                    customer_email=customer.email,
                    customer_phone=customer.phone,
                    plan_name=new_plan.name,
                    plan_billing_interval=new_plan.billing_interval,
                    invoice_date=now,
                    due_date=now + timedelta(days=7),
                    subtotal=invoice_subtotal,
                    tax_amount=invoice_tax,
                    total_amount=gross_amount,
                    status="unpaid"
                )

                db.add(invoice)
                db.flush()
                invoice_number = invoice.invoice_number

            old_plan_id = subscription.plan_id
            subscription.plan_id = new_plan.id
            subscription.scheduled_plan_id = None

            add_audit_log(
                db,
                "subscription",
                subscription.id,
                "subscription_plan_changed_prorated",
                old_value={
                    "plan_id": old_plan_id,
                    "plan_name": old_plan.name
                },
                new_value={
                    "plan_id": new_plan.id,
                    "plan_name": new_plan.name,
                    "total_cycle_days": total_days,
                    "remaining_days": remaining_days,
                    "credit": str(credit),
                    "charge": str(charge),
                    "amount_due": str(amount_due),
                    "invoice_number": invoice_number
                }
            )

        subscription.updated_at = utc_now()

        db.commit()
        db.refresh(subscription)
        return subscription

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise



# PAUSE SUBSCRIPTION
@app.post(
    "/subscriptions/{subscription_id}/pause",
    response_model=SubscriptionResponse
)
def pause_subscription(
    subscription_id: int,
    db: Session = Depends(get_db)
):
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == subscription_id
    ).first()

    if not subscription:
        raise HTTPException(404, "Subscription not found")

    if subscription.status != "active":
        raise HTTPException(
            400,
            "Only active subscriptions can be paused"
        )

    if subscription.is_paused:
        raise HTTPException(
            400,
            "Subscription is already paused"
        )

    now = utc_now()

    try:
        result = db.query(models.Subscription).filter(
            models.Subscription.id == subscription_id,
            models.Subscription.status == "active",
            models.Subscription.is_paused.is_(False)
        ).update(
            {
                models.Subscription.is_paused: True,
                models.Subscription.paused_at: now,
                models.Subscription.updated_at: now
            },
            synchronize_session=False
        )

        if result != 1:
            db.rollback()
            raise HTTPException(
                409,
                "Subscription pause operation could not be completed"
            )

        add_audit_log(
            db,
            "subscription",
            subscription_id,
            "subscription_paused",
            old_value={"is_paused": False},
            new_value={
                "is_paused": True,
                "paused_at": now.isoformat()
            }
        )

        db.commit()

        db.refresh(subscription)

        return subscription

    except Exception:
        db.rollback()
        raise


# RESUME SUBSCRIPTION
@app.post(
    "/subscriptions/{subscription_id}/resume",
    response_model=SubscriptionResponse
)
def resume_subscription(
    subscription_id: int,
    db: Session = Depends(get_db)
):
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == subscription_id
    ).first()

    if not subscription:
        raise HTTPException(404, "Subscription not found")

    if subscription.status != "active" or not subscription.is_paused:
        raise HTTPException(
            400,
            "Only paused active subscriptions can be resumed"
        )

    if not subscription.paused_at:
        raise HTTPException(
            400,
            "Pause timestamp is missing"
        )

    now = utc_now()
    paused_at = subscription.paused_at

    if paused_at.tzinfo is None:
        paused_at = paused_at.replace(tzinfo=timezone.utc)

    paused_duration = now - paused_at
    paused_seconds = max(
        0,
        int(paused_duration.total_seconds())
    )
    paused_days = (paused_seconds + 86399) // 86400

    try:
        if subscription.end_date:
            subscription.end_date += paused_duration

        cycle = db.query(models.BillingCycle).filter(
            models.BillingCycle.subscription_id == subscription.id,
            models.BillingCycle.status == "pending"
        ).order_by(
            models.BillingCycle.cycle_end_date.desc()
        ).first()

        if cycle and paused_days > 0:
            cycle.cycle_end_date += timedelta(days=paused_days)
            cycle.renewal_date += timedelta(days=paused_days)

        subscription.is_paused = False
        subscription.paused_at = None
        subscription.updated_at = now

        add_audit_log(
            db,
            "subscription",
            subscription.id,
            "subscription_resumed",
            old_value={
                "is_paused": True,
                "paused_at": paused_at.isoformat()
            },
            new_value={
                "is_paused": False,
                "paused_duration_seconds": paused_seconds
            }
        )

        db.commit()
        db.refresh(subscription)
        return subscription

    except Exception:
        db.rollback()
        raise


# CANCEL SUBSCRIPTION - IMMEDIATE
@app.post(
    "/subscriptions/{subscription_id}/cancel",
    response_model=SubscriptionResponse
)
def cancel_subscription(
    subscription_id: int,
    db: Session = Depends(get_db)
):
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == subscription_id
    ).first()

    if not subscription:
        raise HTTPException(404, "Subscription not found")

    if subscription.status == "cancelled":
        raise HTTPException(
            400,
            "Subscription is already cancelled"
        )

    old_status = subscription.status
    now = utc_now()

    try:
        subscription.status = "cancelled"
        subscription.status_changed_at = now
        subscription.updated_at = now
        subscription.is_paused = False
        subscription.paused_at = None
        subscription.cancel_at_period_end = False
        subscription.scheduled_plan_id = None

        add_audit_log(
            db,
            "subscription",
            subscription.id,
            "subscription_cancelled",
            old_value={"status": old_status},
            new_value={"status": "cancelled"}
        )

        db.commit()
        db.refresh(subscription)
        return subscription

    except Exception:
        db.rollback()
        raise

@app.post(
    "/subscriptions/{subscription_id}/cancel-at-period-end",
    response_model=SubscriptionResponse
)
def cancel_at_period_end(
    subscription_id: int,
    db: Session = Depends(get_db)
):
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == subscription_id
    ).first()

    if not subscription:
        raise HTTPException(404, "Subscription not found")

    if subscription.status == "cancelled":
        raise HTTPException(400, "Subscription is already cancelled")

    if subscription.cancel_at_period_end:
        raise HTTPException(400, "Cancellation is already scheduled")

    if subscription.status != "active":
        raise HTTPException(
            400,
            "End-of-cycle cancellation requires an active subscription"
        )

    try:
        subscription.cancel_at_period_end = True
        subscription.scheduled_plan_id = None
        subscription.updated_at = utc_now()

        add_audit_log(
            db,
            "subscription",
            subscription.id,
            "subscription_cancellation_scheduled",
            new_value={"cancel_at_period_end": True}
        )

        db.commit()
        db.refresh(subscription)
        return subscription

    except Exception:
        db.rollback()
        raise


# =====================================================
# TASK 3 - PAYMENT WEBHOOK
# =====================================================

@app.post("/webhooks/payment")
def process_payment_webhook(
    webhook_data: PaymentWebhookRequest,
    x_webhook_signature: str = Header(...),
    db: Session = Depends(get_db)
):
    # Verify webhook signature before processing anything.
    payload_string = json.dumps(
        webhook_data.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":")
    )

    expected_signature = hmac.new(
        PAYMENT_WEBHOOK_SECRET.encode("utf-8"),
        payload_string.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    provided_signature = x_webhook_signature.removeprefix(
        "sha256="
    ).strip()

    if not hmac.compare_digest(
        expected_signature,
        provided_signature
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid webhook signature"
        )

    now = utc_now()

    try:
        payment = db.query(models.Payment).filter(
            models.Payment.id == webhook_data.payment_id
        ).with_for_update().first()

        if not payment:
            raise HTTPException(
                status_code=404,
                detail="Payment not found"
            )

        # Verify that the transaction belongs to this payment.
        attempt = db.query(models.PaymentAttempt).filter(
            models.PaymentAttempt.payment_id == payment.id,
            models.PaymentAttempt.transaction_id
            == webhook_data.transaction_id
        ).first()

        if not attempt:
            raise HTTPException(
                status_code=404,
                detail="Payment transaction not found"
            )

        # Prevent duplicate webhook processing.
        existing_events = db.query(
            models.WebhookEvent
        ).filter(
            models.WebhookEvent.payment_id == payment.id,
            models.WebhookEvent.event_type == webhook_data.event_type
        ).all()

        for existing_event in existing_events:
            if (
                existing_event.payload
                and existing_event.payload.get("transaction_id")
                == webhook_data.transaction_id
            ):
                return {
                    "message": "Webhook already processed",
                    "event_id": existing_event.id,
                    "status": existing_event.status
                }

        # Validate event against the recorded transaction result.
        expected_status = (
            "failed"
            if webhook_data.event_type == "payment_failed"
            else "success"
        )

        if attempt.status != expected_status:
            raise HTTPException(
                status_code=400,
                detail="Webhook event does not match transaction result"
            )

        # Validate the current payment state.
        if webhook_data.event_type == "payment_success":
            if payment.status != "success":
                raise HTTPException(
                    status_code=409,
                    detail="Payment is not in successful state"
                )

        elif webhook_data.event_type == "payment_failed":
            if payment.status != "failed":
                raise HTTPException(
                    status_code=409,
                    detail="Payment is not in failed state"
                )

        elif webhook_data.event_type == "payment_refunded":
            if payment.status not in ["success", "refunded"]:
                raise HTTPException(
                    status_code=409,
                    detail="Only successful payments can be refunded"
                )

        event_payload = {
            **(webhook_data.payload or {}),
            "payment_id": payment.id,
            "transaction_id": webhook_data.transaction_id,
            "attempt_number": attempt.attempt_number,
            "amount": str(attempt.amount)
        }

        event = models.WebhookEvent(
            payment_id=payment.id,
            event_type=webhook_data.event_type,
            payload=event_payload,
            status="processed",
            processing_attempts=1,
            processed_at=now
        )

        db.add(event)

        add_audit_log(
            db,
            "payment",
            payment.id,
            "payment_webhook_processed",
            new_value={
                "event_type": webhook_data.event_type,
                "transaction_id": webhook_data.transaction_id,
                "event_status": "processed"
            }
        )

        db.commit()
        db.refresh(event)

        return {
            "message": "Webhook processed successfully",
            "event_id": event.id,
            "payment_id": payment.id,
            "event_type": event.event_type,
            "status": event.status
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


@app.get("/refunds/calculate/{invoice_id}")
def calculate_refund(
    invoice_id: int,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    # 1. Find invoice
    invoice = db.query(models.Invoice).filter(
    models.Invoice.id == invoice_id,
    models.Invoice.customer_id == current_customer.id
).first()

    if not invoice:
        raise HTTPException(
            status_code=404,
            detail="Invoice not found"
        )

    # 2. Find successful payment
    payment = db.query(models.Payment).filter(
        models.Payment.invoice_id == invoice_id,
        models.Payment.status.in_(["success", "refunded"])
    ).order_by(
        models.Payment.id.desc()
    ).first()

    if not payment:
        raise HTTPException(
            status_code=404,
            detail="No successful payment found for this invoice"
        )

    # 3. Check subscription cancellation
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == invoice.subscription_id
    ).first()

    if not subscription:
        raise HTTPException(
            status_code=404,
            detail="Subscription not found"
        )

    if subscription.status != "cancelled":
        raise HTTPException(
            status_code=400,
            detail="Refund calculation is available after subscription cancellation"
        )

    # 4. Find the billing cycle associated with this invoice
    billing_cycle = db.query(models.BillingCycle).filter(
        models.BillingCycle.subscription_id == invoice.subscription_id,
        models.BillingCycle.invoice_number == invoice.invoice_number
    ).first()

    if not billing_cycle:
        raise HTTPException(
            status_code=404,
            detail="Billing cycle associated with this invoice was not found"
        )

    # 5. Calculate remaining days
    start_date = billing_cycle.cycle_start_date
    end_date = billing_cycle.cycle_end_date
    today = date.today()

    total_days = (end_date - start_date).days
    remaining_days = max(
        0,
        min(total_days, (end_date - today).days)
    )

    if total_days <= 0:
        raise HTTPException(
            status_code=400,
            detail="Invalid billing cycle dates"
        )

    # 6. Calculate prorated refund
    payment_amount = Decimal(str(payment.amount))

    calculated_refund = (
        payment_amount * Decimal(remaining_days)
        / Decimal(total_days)
    ).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )

    # 7. Subtract refunds already processed
    previous_refunds = db.query(models.Refund).filter(
        models.Refund.invoice_id == invoice_id,
        models.Refund.status == "processed"
    ).all()

    already_refunded = sum(
        (Decimal(str(refund.amount)) for refund in previous_refunds),
        Decimal("0.00")
    )

    refundable_amount = max(
        Decimal("0.00"),
        calculated_refund - already_refunded
    )

    return {
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "payment_id": payment.id,
        "payment_amount": str(payment_amount),
        "subscription_status": subscription.status,
        "cycle_start_date": str(start_date),
        "cycle_end_date": str(end_date),
        "total_days": total_days,
        "remaining_days": remaining_days,
        "already_refunded": str(already_refunded),
        "calculated_refund": str(calculated_refund),
        "refundable_amount": str(refundable_amount)
    }


@app.post("/refunds/process")
def process_refund(
    invoice_id: int,
    reason: Optional[str] = None,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    try:
        # 1. Calculate the refundable amount
        calculation = calculate_refund(invoice_id, current_customer, db)

        refund_amount = Decimal(
            calculation["refundable_amount"]
        )

        if refund_amount <= Decimal("0.00"):
            raise HTTPException(
                status_code=400,
                detail="No refundable amount available"
            )

        # 2. Lock the payment record
        payment = db.query(models.Payment).filter(
            models.Payment.id == calculation["payment_id"]
        ).with_for_update().first()

        if not payment:
            raise HTTPException(
                status_code=404,
                detail="Payment not found"
            )

        # 3. Verify the payment is eligible
        if payment.status not in ["success", "refunded"]:
            raise HTTPException(
                status_code=400,
                detail="Payment is not eligible for refund"
            )

        # 4. Verify the cumulative refund amount
        previous_refunds = db.query(models.Refund).filter(
            models.Refund.invoice_id == invoice_id,
            models.Refund.status == "processed"
        ).all()

        already_refunded = sum(
            (
                Decimal(str(refund.amount))
                for refund in previous_refunds
            ),
            Decimal("0.00")
        )

        total_after_refund = already_refunded + refund_amount

        if total_after_refund > Decimal(str(payment.amount)):
            raise HTTPException(
                status_code=400,
                detail="Refund exceeds the original payment amount"
            )

        # 5. Create the mock refund record
        now = utc_now()

        refund = models.Refund(
            payment_id=payment.id,
            invoice_id=invoice_id,
            refund_reference=f"REF-{uuid4().hex[:12].upper()}",
            amount=refund_amount,
            reason=reason or "Prorated subscription cancellation refund",
            status="processed",
            processed_at=now
        )

        db.add(refund)
        db.flush()

        # 6. Mark payment refunded only when fully refunded
        if total_after_refund >= Decimal(str(payment.amount)):
            payment.status = "refunded"

        # 7. Record the refund webhook event
        successful_attempt = db.query(
            models.PaymentAttempt
        ).filter(
            models.PaymentAttempt.payment_id == payment.id,
            models.PaymentAttempt.status == "success"
        ).order_by(
            models.PaymentAttempt.attempt_number.desc()
        ).first()

        if successful_attempt:
            db.add(
                models.WebhookEvent(
                    payment_id=payment.id,
                    event_type="payment_refunded",
                    payload={
                        "payment_id": payment.id,
                        "invoice_id": invoice_id,
                        "refund_id": refund.id,
                        "refund_reference": refund.refund_reference,
                        "transaction_id": successful_attempt.transaction_id,
                        "refund_amount": str(refund_amount)
                    },
                    status="processed",
                    processing_attempts=1,
                    processed_at=now
                )
            )

        # 8. Add audit log
        add_audit_log(
            db,
            "payment",
            payment.id,
            "refund_processed",
            new_value={
                "refund_id": refund.id,
                "refund_reference": refund.refund_reference,
                "refund_amount": str(refund_amount),
                "payment_status": payment.status
            }
        )

        db.commit()
        db.refresh(refund)

        return {
            "message": "Mock refund processed successfully",
            "refund_id": refund.id,
            "refund_reference": refund.refund_reference,
            "invoice_id": invoice_id,
            "payment_id": payment.id,
            "refund_amount": str(refund.amount),
            "refund_status": refund.status,
            "payment_status": payment.status,
            "processed_at": refund.processed_at
        }

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


# =====================================================
# GET REFUND DETAILS
# =====================================================

@app.get("/refunds/{refund_id}")
def get_refund(
    refund_id: int,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    refund = db.query(models.Refund).join(
        models.Invoice,
        models.Refund.invoice_id == models.Invoice.id
    ).filter(
        models.Refund.id == refund_id,
        models.Invoice.customer_id == current_customer.id
    ).first()

    if not refund:
        raise HTTPException(
            status_code=404,
            detail="Refund not found"
        )

    return {
        "refund_id": refund.id,
        "payment_id": refund.payment_id,
        "invoice_id": refund.invoice_id,
        "refund_reference": refund.refund_reference,
        "amount": str(refund.amount),
        "reason": refund.reason,
        "status": refund.status,
        "processed_at": refund.processed_at,
        "created_at": refund.created_at
    }

# =====================================================
# GET ALL REFUNDS
# =====================================================

@app.get("/refunds")
def get_all_refunds(
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    refunds = db.query(models.Refund).join(
        models.Invoice,
        models.Refund.invoice_id == models.Invoice.id
    ).filter(
        models.Invoice.customer_id == current_customer.id
    ).order_by(
        models.Refund.created_at.desc()
    ).all()

    return {
        "total_refunds": len(refunds),
        "refunds": [
            {
                "refund_id": refund.id,
                "payment_id": refund.payment_id,
                "invoice_id": refund.invoice_id,
                "refund_reference": refund.refund_reference,
                "amount": str(refund.amount),
                "reason": refund.reason,
                "status": refund.status,
                "processed_at": refund.processed_at,
                "created_at": refund.created_at
            }
            for refund in refunds
        ]
    }

# =====================================================
# BILLING CYCLE APIs
# =====================================================

# CREATE BILLING CYCLE
@app.post(
    "/billing-cycles",
    response_model=BillingCycleResponse,
    status_code=201
)
def create_billing_cycle(
    cycle_data: BillingCycleCreate,
    db: Session = Depends(get_db)
):
    subscription = db.query(models.Subscription).filter(
        models.Subscription.id == cycle_data.subscription_id
    ).first()

    if not subscription:
        raise HTTPException(404, "Subscription not found")

    if subscription.status != "active":
        raise HTTPException(
            400,
            "Billing cycle can only be created for active subscriptions"
        )

    if subscription.is_paused:
        raise HTTPException(
            400,
            "Cannot create a billing cycle for a paused subscription"
        )

    plan = db.query(models.Plan).filter(
        models.Plan.id == subscription.plan_id
    ).first()

    if not plan:
        raise HTTPException(404, "Plan not found")

    try:
        cycle = create_subscription_billing_cycle(
            db,
            subscription,
            plan
        )

        db.commit()
        db.refresh(cycle)
        return cycle

    except Exception:
        db.rollback()
        raise


# GET ALL BILLING CYCLES
@app.get(
    "/billing-cycles",
    response_model=list[BillingCycleResponse]
)
def get_billing_cycles(db: Session = Depends(get_db)):
    return db.query(models.BillingCycle).order_by(
        models.BillingCycle.id
    ).all()


# GET BILLING CYCLE
@app.get(
    "/billing-cycles/{cycle_id}",
    response_model=BillingCycleResponse
)
def get_billing_cycle(
    cycle_id: int,
    db: Session = Depends(get_db)
):
    cycle = db.query(models.BillingCycle).filter(
        models.BillingCycle.id == cycle_id
    ).first()

    if not cycle:
        raise HTTPException(404, "Billing cycle not found")

    return cycle


# UPDATE BILLING CYCLE STATUS
@app.patch(
    "/billing-cycles/{cycle_id}/status",
    response_model=BillingCycleResponse
)
def update_billing_cycle_status(
    cycle_id: int,
    status_data: BillingCycleStatusUpdate,
    db: Session = Depends(get_db)
):
    cycle = db.query(models.BillingCycle).filter(
        models.BillingCycle.id == cycle_id
    ).first()

    if not cycle:
        raise HTTPException(404, "Billing cycle not found")

    new_status = status_data.status.lower()

    if cycle.status != "pending" or new_status != "completed":
        raise HTTPException(
            400,
            "Only pending to completed transition is allowed"
        )

    try:
        old_status = cycle.status
        cycle.status = new_status
        cycle.updated_at = utc_now()

        add_audit_log(
            db,
            "subscription",
            cycle.subscription_id,
            "billing_cycle_completed",
            old_value={
                "billing_cycle_id": cycle.id,
                "status": old_status
            },
            new_value={
                "billing_cycle_id": cycle.id,
                "status": new_status
            }
        )

        db.commit()
        db.refresh(cycle)
        return cycle

    except Exception:
        db.rollback()
        raise


# =====================================================
# INVOICE APIs
# =====================================================


# CREATE / GENERATE INVOICE

def get_current_customer(
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    customer = db.query(models.Customer).filter(
        models.Customer.user_id == current_user.id
    ).first()

    if customer is None:
        raise HTTPException(
            status_code=404,
            detail="Customer profile not found"
        )

    return customer
@app.post(
    "/invoices/generate",
    response_model=InvoiceResponse,
    status_code=201
)
def create_invoice(
    invoice_data: InvoiceCreate,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    try:
        # Verify that the subscription belongs to the logged-in customer.
        subscription = db.query(models.Subscription).filter(
            models.Subscription.id == invoice_data.subscription_id,
            models.Subscription.customer_id == current_customer.id
        ).first()

        if not subscription:
            raise HTTPException(404, "Subscription not found")

        if subscription.status != "active":
            raise HTTPException(
                400,
                "Invoice can only be generated for active subscriptions"
            )

        if subscription.is_paused:
            raise HTTPException(
                400,
                "Cannot generate an invoice for a paused subscription"
            )

        # Find the next eligible pending billing cycle.
        now = utc_now()

        cycle = (
            db.query(models.BillingCycle)
            .filter(
                models.BillingCycle.subscription_id == subscription.id,
                models.BillingCycle.customer_id == current_customer.id,
                models.BillingCycle.status == "pending",
                models.BillingCycle.invoice_number.is_(None),
                models.BillingCycle.cycle_start_date <= now.date()
            )
            .order_by(models.BillingCycle.cycle_start_date.asc())
            .with_for_update()
            .first()
        )

        if not cycle:
            raise HTTPException(
                409,
                "No eligible billing cycle found for invoice generation"
            )

        # Reuse the shared invoice-generation logic.
        invoice = invoice_generation_hook(
            db,
            cycle,
            subscription,
            now,
            tax_rate_percent=invoice_data.tax_rate_percent
        )

        db.commit()
        db.refresh(invoice)

        return invoice

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise



# GET LOGGED-IN CUSTOMER INVOICES WITH SEARCH AND FILTERS
@app.get(
    "/invoices",
    response_model=list[InvoiceResponse]
)
def get_invoices(
    invoice_number: str = None,
    invoice_date: date = None,
    status: str = None,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    query = db.query(models.Invoice).filter(
        models.Invoice.customer_id == current_customer.id
    )

    # Search by invoice number
    if invoice_number:
        query = query.filter(
            models.Invoice.invoice_number.ilike(
                f"%{invoice_number.strip()}%"
            )
        )

    # Filter by invoice date
    if invoice_date:
        start_datetime = datetime.combine(
            invoice_date,
            datetime.min.time()
        )
        end_datetime = start_datetime + timedelta(days=1)

        query = query.filter(
            models.Invoice.invoice_date >= start_datetime,
            models.Invoice.invoice_date < end_datetime
        )

    # Filter by payment status
    if status:
        status = status.lower().strip()

        if status not in ["paid", "unpaid", "draft", "void", "failed"]:
            raise HTTPException(
                status_code=400,
                detail="Invalid invoice status"
            )

        query = query.filter(
            models.Invoice.status == status
        )

    return query.order_by(
        models.Invoice.id.desc()
    ).all()


# GET CUSTOMER INVOICE BY ID
@app.get(
    "/invoices/{invoice_id}",
    response_model=InvoiceResponse
)
def get_invoice(
    invoice_id: int,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    invoice = db.query(models.Invoice).filter(
        models.Invoice.id == invoice_id,
        models.Invoice.customer_id == current_customer.id
    ).first()

    if not invoice:
        raise HTTPException(404, "Invoice not found")

    return invoice


# UPDATE CUSTOMER INVOICE STATUS
@app.patch(
    "/invoices/{invoice_id}/status",
    response_model=InvoiceResponse
)
def update_invoice_status(
    invoice_id: int,
    status_data: InvoiceStatusUpdate,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    invoice = db.query(models.Invoice).filter(
        models.Invoice.id == invoice_id,
        models.Invoice.customer_id == current_customer.id
    ).first()

    if not invoice:
        raise HTTPException(404, "Invoice not found")

    allowed = {
        "draft": ["unpaid", "void"],
        "unpaid": ["paid", "void"],
        "paid": [],
        "void": []
    }

    old_status = invoice.status
    new_status = status_data.status.lower()

    if new_status not in allowed.get(old_status, []):
        raise HTTPException(
            400,
            f"Cannot change invoice from {old_status} to {new_status}"
        )

    try:
        invoice.status = new_status
        invoice.updated_at = utc_now()

        add_audit_log(
            db,
            "invoice",
            invoice.id,
            "invoice_status_changed",
            old_value={"status": old_status},
            new_value={"status": new_status}
        )

        db.commit()
        db.refresh(invoice)
        return invoice

    except Exception:
        db.rollback()
        raise

# =====================================================
# PAYMENT APIs
# =====================================================

# CREATE PAYMENT
@app.post(
    "/payments",
    response_model=PaymentResponse,
    status_code=201,
    tags=["Payment Management"]
)

def create_payment(
    payment_data: PaymentCreate,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    invoice = db.query(models.Invoice).filter(
    models.Invoice.id == payment_data.invoice_id,
    models.Invoice.customer_id == current_customer.id
).first()

    if not invoice:
        raise HTTPException(404, "Invoice not found")

    if invoice.status != "unpaid":
        raise HTTPException(
            400,
            "Payment can only be created for unpaid invoices"
        )

    existing_payment = db.query(models.Payment).filter(
        models.Payment.invoice_id == invoice.id,
        models.Payment.status == "pending"
    ).first()

    if existing_payment:
        raise HTTPException(
            409,
            "A pending payment already exists for this invoice"
        )

    payment = models.Payment(
        invoice_id=invoice.id,
        payment_reference=f"PAY-{uuid4().hex[:12].upper()}",
        amount=invoice.total_amount,
        payment_method=payment_data.payment_method,
        status="pending"
    )

    try:
        db.add(payment)
        db.flush()

        add_audit_log(
            db,
            "payment",
            payment.id,
            "payment_created",
            new_value={
                "invoice_id": invoice.id,
                "payment_reference": payment.payment_reference,
                "amount": str(payment.amount),
                "payment_method": payment.payment_method,
                "status": "pending"
            }
        )

        db.commit()
        db.refresh(payment)
        return payment

    except Exception:
        db.rollback()
        raise


@app.get(
    "/payments",
    response_model=list[PaymentResponse]
)
def get_payments(
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    return db.query(models.Payment).join(
        models.Invoice,
        models.Payment.invoice_id == models.Invoice.id
    ).filter(
        models.Invoice.customer_id == current_customer.id
    ).order_by(
        models.Payment.id.desc()
    ).all()


# GET PAYMENT DETAILS
@app.get(
    "/payments/{payment_id}",
    response_model=PaymentDetailResponse
)

def get_payment(
    payment_id: int,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    payment = db.query(models.Payment).join(
        models.Invoice,
        models.Payment.invoice_id == models.Invoice.id
    ).filter(
        models.Payment.id == payment_id,
        models.Invoice.customer_id == current_customer.id
    ).first()

    if not payment:
        raise HTTPException(404, "Payment not found")

    # Get the latest payment attempt
    attempt = db.query(models.PaymentAttempt).filter(
        models.PaymentAttempt.payment_id == payment.id
    ).order_by(
        models.PaymentAttempt.attempt_number.desc()
    ).first()

    # Get invoice details
    invoice = db.query(models.Invoice).filter(
        models.Invoice.id == payment.invoice_id
    ).first()

    return {
        "id": payment.id,
        "invoice_id": payment.invoice_id,
        "invoice_number": invoice.invoice_number if invoice else None,
        "payment_reference": payment.payment_reference,
        "amount": payment.amount,
        "payment_method": payment.payment_method,
        "status": payment.status,
        "payment_date": payment.payment_date,
        "created_at": payment.created_at,
        "updated_at": payment.updated_at,
        "transaction_id": attempt.transaction_id if attempt else None,
        "attempt_number": attempt.attempt_number if attempt else None,
        "failure_reason": attempt.failure_reason if attempt else None,
        "attempted_at": attempt.attempted_at if attempt else None
    }


# UPDATE PAYMENT STATUS
@app.patch(
    "/payments/{payment_id}/status",
    response_model=PaymentResponse
)
def update_payment_status(
    payment_id: int,
    payment_data: PaymentStatusUpdate,
    db: Session = Depends(get_db)
):
    raise HTTPException(
        status_code=403,
        detail="Manual payment status updates are disabled. Use the payment processing API."
    )
    payment = db.query(models.Payment).filter(
        models.Payment.id == payment_id
    ).with_for_update().first()

    if not payment:
        raise HTTPException(404, "Payment not found")

    allowed = {
        "pending": ["success", "failed"],
        "success": ["refunded"],
        "failed": [],
        "refunded": []
    }

    old_status = payment.status
    new_status = payment_data.status.lower()

    if new_status not in allowed.get(old_status, []):
        raise HTTPException(
            400,
            f"Cannot change payment from {old_status} to {new_status}"
        )

    try:
        payment.status = new_status
        payment.updated_at = utc_now()

        if new_status == "success":
            payment.payment_date = utc_now()

            invoice = db.query(models.Invoice).filter(
                models.Invoice.id == payment.invoice_id
            ).with_for_update().first()

            if not invoice:
                raise HTTPException(
                    404,
                    "Linked invoice not found"
                )

            if invoice.status != "unpaid":
                raise HTTPException(
                    409,
                    "Invoice is no longer unpaid"
                )

            old_invoice_status = invoice.status
            invoice.status = "paid"
            invoice.updated_at = utc_now()

            add_audit_log(
                db,
                "invoice",
                invoice.id,
                "invoice_marked_paid",
                old_value={"status": old_invoice_status},
                new_value={"status": "paid"}
            )

            # Complete the billing cycle associated with this invoice.
            cycle = db.query(models.BillingCycle).filter(
                models.BillingCycle.subscription_id == invoice.subscription_id,
                models.BillingCycle.invoice_number == invoice.invoice_number
            ).first()

            if not cycle:
                cycle = db.query(models.BillingCycle).filter(
                    models.BillingCycle.subscription_id == invoice.subscription_id,
                    models.BillingCycle.invoice_number.is_(None),
                    models.BillingCycle.status == "pending"
                ).order_by(
                    models.BillingCycle.cycle_start_date.desc()
                ).first()

            if cycle:
                cycle.invoice_number = invoice.invoice_number
                cycle.status = "completed"
                cycle.updated_at = utc_now()

        add_audit_log(
            db,
            "payment",
            payment.id,
            "payment_status_changed",
            old_value={"status": old_status},
            new_value={"status": new_status}
        )

        db.commit()
        db.refresh(payment)
        return payment

    except Exception:
        db.rollback()
        raise


# =====================================================
# TASK 3 - MOCK PAYMENT PROCESSING
# =====================================================

@app.post(
    "/payments/process",
    response_model=PaymentResponse
)
def process_mock_payment(
    payment_data: PaymentCreate,
    current_customer: models.Customer = Depends(get_current_customer),
    db: Session = Depends(get_db)
):
    now = utc_now()

    try:
        invoice = db.query(models.Invoice).filter(
    models.Invoice.id == payment_data.invoice_id,
    models.Invoice.customer_id == current_customer.id
).with_for_update().first()

        if not invoice:
            raise HTTPException(404, "Invoice not found")

        if invoice.status not in ["unpaid", "failed"]:
            raise HTTPException(
                400,
                "Only unpaid or failed invoices can be processed"
            )

        payment = db.query(models.Payment).filter(
            models.Payment.invoice_id == invoice.id
        ).with_for_update().first()

        # Create the payment record for the initial attempt.
        if not payment:
            payment = models.Payment(
                invoice_id=invoice.id,
                payment_reference=f"PAY-{uuid4().hex[:12].upper()}",
                amount=invoice.total_amount,
                payment_method=payment_data.payment_method,
                status="pending",
                attempt_count=0
            )
            db.add(payment)
            db.flush()

        elif payment.status == "pending":
            raise HTTPException(
                409,
                "A payment is already pending"
            )

        elif payment.status == "success":
            raise HTTPException(
                409,
                "This invoice has already been paid"
            )

        elif payment.status in ["refunded"]:
            raise HTTPException(
                409,
                "This payment has already been refunded"
            )

        elif payment.status == "failed":
            if payment.retry_exhausted_at:
                raise HTTPException(
                    400,
                    "Payment retry limit has been exhausted"
                )

            if not payment.next_retry_at:
                raise HTTPException(
                    400,
                    "No further retry is scheduled"
                )

            retry_time = payment.next_retry_at

            if retry_time.tzinfo is None:
                retry_time = retry_time.replace(tzinfo=timezone.utc)

            if now < retry_time:
                raise HTTPException(
                    400,
                    f"Next retry is scheduled for {retry_time.isoformat()}"
                )

        # Initial attempt + maximum of three retries.
        attempt_number = (payment.attempt_count or 0) + 1

        if attempt_number > 4:
            raise HTTPException(
                400,
                "Maximum payment attempts exceeded"
            )

        # Mock gateway: 80% success and 20% failure.
        succeeded = random.random() < 0.80

        transaction_id = f"TXN-{uuid4().hex[:16].upper()}"

        attempt_status = "success" if succeeded else "failed"

        failure_reason = (
            None if succeeded else "Mock payment gateway declined the transaction"
        )

        attempt = models.PaymentAttempt(
            payment_id=payment.id,
            attempt_number=attempt_number,
            amount=payment.amount,
            status=attempt_status,
            transaction_id=transaction_id,
            failure_reason=failure_reason,
            attempted_at=now
        )

        db.add(attempt)

        payment.attempt_count = attempt_number
        payment.updated_at = now

        subscription = db.query(models.Subscription).filter(
            models.Subscription.id == invoice.subscription_id
        ).with_for_update().first()

        if not subscription:
            raise HTTPException(
                404,
                "Linked subscription not found"
            )

        if succeeded:
            payment.status = "success"
            payment.payment_date = now
            payment.next_retry_at = None
            payment.last_failure_reason = None
            payment.retry_exhausted_at = None

            old_invoice_status = invoice.status
            invoice.status = "paid"
            invoice.updated_at = now

            if subscription.status == "past_due":
                subscription.status = "active"
                subscription.status_changed_at = now
                subscription.updated_at = now

            # Complete the billing cycle.
            cycle = db.query(models.BillingCycle).filter(
                models.BillingCycle.subscription_id == invoice.subscription_id,
                models.BillingCycle.invoice_number == invoice.invoice_number
            ).first()

            if not cycle:
                cycle = db.query(models.BillingCycle).filter(
                    models.BillingCycle.subscription_id == invoice.subscription_id,
                    models.BillingCycle.invoice_number.is_(None),
                    models.BillingCycle.status == "pending"
                ).order_by(
                    models.BillingCycle.cycle_start_date.desc()
                ).first()

            if cycle:
                cycle.invoice_number = invoice.invoice_number
                cycle.status = "completed"
                cycle.updated_at = now

            add_audit_log(
                db,
                "invoice",
                invoice.id,
                "invoice_marked_paid",
                old_value={"status": old_invoice_status},
                new_value={"status": "paid"}
            )

        else:
            payment.status = "failed"
            payment.last_failure_reason = failure_reason

            old_invoice_status = invoice.status
            invoice.status = "failed"
            invoice.updated_at = now

            subscription.status = "past_due"
            subscription.status_changed_at = now
            subscription.updated_at = now

            if attempt_number == 4:
                # All four attempts have failed.
                payment.retry_exhausted_at = now
                payment.next_retry_at = None

                subscription.status = "cancelled"

            else:
                # Retry dates are relative to the initial failure.
                first_attempt = db.query(
                    models.PaymentAttempt
                ).filter(
                    models.PaymentAttempt.payment_id == payment.id,
                    models.PaymentAttempt.attempt_number == 1
                ).first()

                base_time = (
                    first_attempt.attempted_at
                    if first_attempt and first_attempt.attempted_at
                    else now
                )

                if base_time.tzinfo is None:
                    base_time = base_time.replace(
                        tzinfo=timezone.utc
                    )

                retry_days = {
                    1: 1,
                    2: 3,
                    3: 7
                }

                payment.next_retry_at = (
                    base_time + timedelta(days=retry_days[attempt_number])
                )

            add_audit_log(
                db,
                "invoice",
                invoice.id,
                "invoice_payment_failed",
                old_value={"status": old_invoice_status},
                new_value={"status": "failed"}
            )

        # Record the corresponding webhook event.
        webhook = models.WebhookEvent(
            payment_id=payment.id,
            event_type=(
                "payment_success" if succeeded else "payment_failed"
            ),
            payload={
                "payment_id": payment.id,
                "invoice_id": invoice.id,
                "transaction_id": transaction_id,
                "attempt_number": attempt_number,
                "amount": str(payment.amount),
                "status": attempt_status
            },
            status="processed",
            processing_attempts=1,
            processed_at=now
        )

        db.add(webhook)

        add_audit_log(
            db,
            "payment",
            payment.id,
            "mock_payment_processed",
            new_value={
                "status": payment.status,
                "attempt_number": attempt_number,
                "transaction_id": transaction_id
            }
        )

        db.commit()
        db.refresh(payment)

        return payment

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise

# =====================================================
# BILLING RUN SCAN API
# =====================================================

# =====================================================
# BILLING RUN SCAN API
# =====================================================

@app.post("/billing/run-scan")
def run_billing_scan(as_of: date | None = None):
    try:
        result = scan_due_billing_cycles(
            as_of.isoformat() if as_of else None
        )

        return {
            "message": "Billing scan completed successfully",
            **result
        }

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Billing scan failed: {str(e)}"
        )


# =====================================================
# AUDIT LOG APIs
# =====================================================

# CREATE AUDIT LOG
@app.post(
    "/audit-logs",
    response_model=AuditLogResponse,
    status_code=201
)
def create_audit_log(
    log_data: AuditLogCreate,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    new_log = models.AuditLog(
        entity_type=log_data.entity_type,
        entity_id=log_data.entity_id,
        action=log_data.action,
        old_value=log_data.old_value,
        new_value=log_data.new_value,
        performed_by=current_user.id
    )

    try:
        db.add(new_log)
        db.commit()
        db.refresh(new_log)
        return new_log

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            400,
            "Invalid audit log data. Check the entity type and entity ID."
        )

    except Exception:
        db.rollback()
        raise


# GET ALL AUDIT LOGS
@app.get(
    "/audit-logs",
    response_model=list[AuditLogResponse]
)
def get_audit_logs(
    subscription_id: int = None,
    entity_type: str = None,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    query = db.query(models.AuditLog)

    if subscription_id is not None:
        query = query.filter(
            models.AuditLog.entity_type == "subscription",
            models.AuditLog.entity_id == subscription_id
        )

    if entity_type is not None:
        query = query.filter(
            models.AuditLog.entity_type == entity_type.lower()
        )

    return query.order_by(
        models.AuditLog.created_at.desc()
    ).all()


# GET AUDIT LOG BY ID
@app.get(
    "/audit-logs/{log_id}",
    response_model=AuditLogResponse
)
def get_audit_log(
    log_id: int,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    log = db.query(models.AuditLog).filter(
        models.AuditLog.id == log_id
    ).first()

    if not log:
        raise HTTPException(404, "Audit log not found")

    return log



# =====================================================
# USER AUTHENTICATION APIs
# =====================================================


# SIGNUP
@app.post(
    "/auth/signup",
    response_model=UserResponse,
    status_code=201,
    tags = ["Authentication"]
)


def signup(
    user_data: UserSignup,
    db: Session = Depends(get_db)
):
    email = str(user_data.email).lower()

    existing = db.query(models.User).filter(
        models.User.email == email
    ).first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Email is already registered"
        )

    new_user = models.User(
        name=user_data.name,
        email=email,
        password_hash=hash_password(user_data.password)
    )

    try:
        db.add(new_user)
        db.flush()

        # Find an existing customer with the same email.
        customer = db.query(models.Customer).filter(
            models.Customer.email == email
        ).first()

        if customer:
            if customer.user_id is not None:
                raise HTTPException(
                    status_code=409,
                    detail="Customer email is already linked to another account"
                )

            customer.user_id = new_user.id

            if user_data.phone is not None:
                customer.phone = user_data.phone

        else:
            customer = models.Customer(
                user_id=new_user.id,
                name=user_data.name,
                email=email,
                phone=user_data.phone
            )
            db.add(customer)

        db.commit()
        db.refresh(new_user)

        return new_user

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Email is already registered or linked to another account"
        )

    except Exception:
        db.rollback()
        raise




# SIGNIN
@app.post(
    "/auth/signin",
    response_model=TokenResponse
)
def signin(
    user_data: UserSignin,
    db: Session = Depends(get_db)
):
    user = db.query(models.User).filter(
        models.User.email == str(user_data.email)
    ).first()

    if not user or not verify_password(
        user_data.password,
        user.password_hash
    ):
        raise HTTPException(
            401,
            "Invalid email or password"
        )

    token = create_access_token(
        data={
            "sub": str(user.id),
            "role": user.role
        }
    )

    return {
        "access_token": token,
        "token_type": "bearer"
    }


# CHANGE PASSWORD
@app.post("/auth/change-password")
def change_password(
    password_data: UserPasswordChange,
    current_user: models.User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if not verify_password(
        password_data.current_password,
        current_user.password_hash
    ):
        raise HTTPException(
            status_code=400,
            detail="Current password is incorrect"
        )

    if verify_password(
        password_data.new_password,
        current_user.password_hash
    ):
        raise HTTPException(
            status_code=400,
            detail="New password must be different from the current password"
        )

    try:
        current_user.password_hash = hash_password(
            password_data.new_password
        )
        db.commit()
        return {"message": "Password changed successfully"}

    except Exception:
        db.rollback()
        raise


def get_my_profile(
    current_user: models.User = Depends(get_current_user)
):
    return current_user

# =====================================================
# SWAGGER API TAG ORGANIZATION
# =====================================================

def assign_api_tags():

    tag_mapping = {
        "/": "System",
        "/db-health": "System",

        "/plans": "Plan Management",

        "/customers": "Customer Management",

        "/subscriptions": "Subscription Management",

        "/billing-cycles": "Billing Cycle Management",

        "/invoices": "Invoice Management",

        "/payments": "Payment Management",

        "/payments/process": "Payment Processing",

        "/webhooks/payment": "Payment Webhooks",

        "/refunds": "Refund Management",
        "/refunds/calculate/": "Refund Management",
        "/refunds/process": "Refund Management",

        "/billing/run-scan": "Billing Automation",

        "/audit-logs": "Audit Logs",

        "/auth/signup": "Authentication",
        "/auth/signin": "Authentication",
        "/auth/me": "Authentication",
        "/auth/change-password": "Authentication"
    }

    for route in app.routes:

        path = getattr(route, "path", None)

        if not path:
            continue

        if path in tag_mapping:
            route.tags = [tag_mapping[path]]

        elif path.startswith("/plans/"):
            route.tags = ["Plan Management"]

        elif path.startswith("/customers/"):
            route.tags = ["Customer Management"]

        elif path.startswith("/subscriptions/"):
            route.tags = ["Subscription Management"]

        elif path.startswith("/billing-cycles/"):
            route.tags = ["Billing Cycle Management"]

        elif path.startswith("/invoices/"):
            route.tags = ["Invoice Management"]

        elif path.startswith("/payments/"):
            route.tags = ["Payment Management"]

        elif path.startswith("/refunds/"):
            route.tags = ["Refund Management"]

        elif path.startswith("/audit-logs/"):
            route.tags = ["Audit Logs"]


assign_api_tags()




# =====================================================
# MILESTONE 3 - ADMIN DASHBOARD APIs
# =====================================================

def calculate_monthly_revenue(plan):
    """Convert a plan price into its monthly recurring value."""
    price = Decimal(str(plan.price))
    interval = (plan.billing_interval or "").lower()

    if interval == "monthly":
        return price

    if interval in ("yearly", "annual", "annually"):
        return price / Decimal("12")

    return Decimal("0")


def get_trial_conversion_metrics(db: Session):
    """Calculate trial conversion using subscription audit history."""
    logs = db.query(models.AuditLog).filter(
        models.AuditLog.entity_type == "subscription"
    ).all()

    trial_subscription_ids = set()
    converted_subscription_ids = set()

    for log in logs:
        old_value = log.old_value or {}
        new_value = log.new_value or {}

        if not isinstance(old_value, dict):
            old_value = {}

        if not isinstance(new_value, dict):
            new_value = {}

        if (
            log.action == "subscription_created"
            and new_value.get("status") == "trial"
        ):
            trial_subscription_ids.add(log.entity_id)

        if (
            log.action == "subscription_status_changed"
            and old_value.get("status") == "trial"
            and new_value.get("status") == "active"
        ):
            converted_subscription_ids.add(log.entity_id)

    total_trials = len(trial_subscription_ids)
    converted_trials = len(
        trial_subscription_ids & converted_subscription_ids
    )

    conversion_rate = (
        converted_trials / total_trials * 100
        if total_trials else 0
    )

    return {
        "total_trials": total_trials,
        "converted_trials": converted_trials,
        "trial_conversion_rate": round(conversion_rate, 2)
    }


@app.get("/dashboard/summary", tags=["Admin Dashboard"])
def get_dashboard_summary(
    current_user: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    total_customers = db.query(models.Customer).count()

    active_subscriptions = db.query(
        models.Subscription
    ).filter(
        models.Subscription.status == "active"
    ).count()

    cancelled_subscriptions = db.query(
        models.Subscription
    ).filter(
        models.Subscription.status == "cancelled"
    ).count()

    total_subscriptions = db.query(
        models.Subscription
    ).count()

    # Calculate MRR from active subscriptions.
    active_records = db.query(
        models.Subscription,
        models.Plan
    ).join(
        models.Plan,
        models.Subscription.plan_id == models.Plan.id
    ).filter(
        models.Subscription.status == "active"
    ).all()

    mrr = sum(
        (
            calculate_monthly_revenue(plan)
            for subscription, plan in active_records
        ),
        Decimal("0")
    )

    churn_rate = (
        cancelled_subscriptions / total_subscriptions * 100
        if total_subscriptions else 0
    )

    trial_metrics = get_trial_conversion_metrics(db)

    return {
        "total_customers": total_customers,
        "active_subscriptions": active_subscriptions,
        "cancelled_subscriptions": cancelled_subscriptions,
        "mrr": round(float(mrr), 2),
        "churn_rate": round(churn_rate, 2),
        "trial_conversion_rate": trial_metrics[
            "trial_conversion_rate"
        ]
    }


@app.get("/dashboard/revenue-by-plan", tags=["Admin Dashboard"])
def get_revenue_by_plan(
    current_user: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    records = db.query(
        models.Subscription,
        models.Plan
    ).join(
        models.Plan,
        models.Subscription.plan_id == models.Plan.id
    ).filter(
        models.Subscription.status == "active"
    ).all()

    revenue = {}

    for subscription, plan in records:
        plan_name = plan.name

        if plan_name not in revenue:
            revenue[plan_name] = Decimal("0")

        revenue[plan_name] += calculate_monthly_revenue(plan)

    return [
        {
            "plan": plan_name,
            "revenue": round(float(amount), 2)
        }
        for plan_name, amount in revenue.items()
    ]


@app.get("/dashboard/subscription-metrics", tags=["Admin Dashboard"])
def get_subscription_metrics(
    current_user: models.User = Depends(require_admin),
    db: Session = Depends(get_db)
):
    statuses = ["active", "trial", "past_due", "cancelled"]

    metrics = {
        status: db.query(models.Subscription).filter(
            models.Subscription.status == status
        ).count()
        for status in statuses
    }

    total_subscriptions = sum(metrics.values())

    metrics["total_subscriptions"] = total_subscriptions

    metrics["churn_rate"] = round(
        metrics["cancelled"] / total_subscriptions * 100,
        2
    ) if total_subscriptions else 0

    metrics.update(get_trial_conversion_metrics(db))

    return metrics



