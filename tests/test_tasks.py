
import pytest
from datetime import date, datetime, timedelta
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models, tasks
from app.database import Base


@pytest.fixture
def test_db(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=engine
    )

    monkeypatch.setattr(tasks, "SessionLocal", TestingSessionLocal)

    db = TestingSessionLocal()

    yield db

    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def create_billing_cycle(
    db,
    status="active",
    is_paused=False,
    renewal_date=None,
    cycle_status="pending"
):
    today = date.today()

    plan = models.Plan(
        name="Test Plan",
        price=500,
        billing_interval="monthly",
        trial_days=0
    )

    customer = models.Customer(
        name="Test Customer",
        email="test@example.com"
    )

    db.add_all([plan, customer])
    db.commit()
    db.refresh(plan)
    db.refresh(customer)

    subscription = models.Subscription(
        customer_id=customer.id,
        plan_id=plan.id,
        status=status,
        start_date=datetime.now(),
        is_paused=is_paused
    )

    db.add(subscription)
    db.commit()
    db.refresh(subscription)

    cycle = models.BillingCycle(
        subscription_id=subscription.id,
        customer_id=customer.id,
        cycle_start_date=today - timedelta(days=30),
        cycle_end_date=today,
        renewal_date=renewal_date or today,
        status=cycle_status
    )

    db.add(cycle)
    db.commit()
    db.refresh(cycle)

    return cycle


def test_active_subscription_due_cycle(test_db, monkeypatch):
    cycle = create_billing_cycle(test_db)

    processed = []

    monkeypatch.setattr(
        tasks,
        "invoice_generation_hook",
        lambda db, cycle, subscription, now: processed.append(cycle.id)
    )

    result = tasks.scan_due_billing_cycles()

    assert result["due_cycles_found"] == 1
    assert result["cycle_ids"] == [cycle.id]
    assert processed == [cycle.id]


def test_paused_subscription_is_skipped(test_db, monkeypatch):
    create_billing_cycle(
        test_db,
        status="active",
        is_paused=True
    )

    processed = []

    monkeypatch.setattr(
        tasks,
        "invoice_generation_hook",
        lambda db, cycle, subscription, now: processed.append(cycle.id)
    )

    result = tasks.scan_due_billing_cycles()

    assert result["due_cycles_found"] == 0
    assert result["cycle_ids"] == []
    assert processed == []


def test_future_renewal_cycle_is_skipped(test_db, monkeypatch):
    create_billing_cycle(
        test_db,
        renewal_date=date.today() + timedelta(days=10)
    )

    processed = []

    monkeypatch.setattr(
        tasks,
        "invoice_generation_hook",
        lambda db, cycle, subscription, now: processed.append(cycle.id)
    )

    result = tasks.scan_due_billing_cycles()

    assert result["due_cycles_found"] == 0
    assert processed == []


def test_cancelled_subscription_is_skipped(test_db, monkeypatch):
    create_billing_cycle(
        test_db,
        status="cancelled"
    )

    processed = []

    monkeypatch.setattr(
        tasks,
        "invoice_generation_hook",
        lambda db, cycle, subscription, now: processed.append(cycle.id)
    )

    result = tasks.scan_due_billing_cycles()

    assert result["due_cycles_found"] == 0
    assert processed == []


def test_completed_cycle_creates_next_cycle(test_db):
    cycle = create_billing_cycle(
        test_db,
        cycle_status="completed"
    )

    result = tasks.scan_due_billing_cycles()

    assert result["next_cycles_created"] == 1

    next_cycle = (
        test_db.query(models.BillingCycle)
        .filter(
            models.BillingCycle.subscription_id == cycle.subscription_id,
            models.BillingCycle.cycle_start_date == cycle.renewal_date
        )
        .first()
    )

    assert next_cycle is not None
    assert next_cycle.status == "pending"


def test_scheduled_plan_change_at_renewal(test_db):
    create_billing_cycle(
        test_db,
        cycle_status="completed"
    )

    new_plan = models.Plan(
        name="Premium Plan",
        price=1000,
        billing_interval="monthly",
        trial_days=0
    )

    test_db.add(new_plan)
    test_db.commit()
    test_db.refresh(new_plan)

    subscription = test_db.query(models.Subscription).first()
    subscription.scheduled_plan_id = new_plan.id
    test_db.commit()

    tasks.scan_due_billing_cycles()

    test_db.refresh(subscription)

    assert subscription.plan_id == new_plan.id
    assert subscription.scheduled_plan_id is None


def test_cancellation_at_period_end(test_db):
    create_billing_cycle(
        test_db,
        cycle_status="completed"
    )

    subscription = test_db.query(models.Subscription).first()
    subscription.cancel_at_period_end = True
    test_db.commit()

    result = tasks.scan_due_billing_cycles()

    test_db.refresh(subscription)

    assert subscription.status == "cancelled"
    assert subscription.cancel_at_period_end is False
    assert subscription.id in result["cancelled_subscriptions"]


def test_duplicate_next_cycle_is_not_created(test_db):
    cycle = create_billing_cycle(
        test_db,
        cycle_status="completed"
    )

    tasks.scan_due_billing_cycles()
    tasks.scan_due_billing_cycles()

    cycles = (
        test_db.query(models.BillingCycle)
        .filter(
            models.BillingCycle.subscription_id == cycle.subscription_id
        )
        .all()
    )

    assert len(cycles) == 2


def test_invoice_is_generated_for_due_cycle(test_db):
    cycle = create_billing_cycle(test_db)

    result = tasks.scan_due_billing_cycles()

    invoice = (
        test_db.query(models.Invoice)
        .filter(
            models.Invoice.subscription_id == cycle.subscription_id
        )
        .first()
    )

    assert result["due_cycles_found"] == 1
    assert invoice is not None
    assert invoice.status == "unpaid"
    assert invoice.subtotal == 500
    assert invoice.tax_amount == 0
    assert invoice.total_amount == 500

    audit_log = (
        test_db.query(models.AuditLog)
        .filter(
            models.AuditLog.entity_type == "invoice",
            models.AuditLog.entity_id == invoice.id,
            models.AuditLog.action == "invoice_created"
        )
        .first()
    )

    assert audit_log is not None
    assert audit_log.new_value["invoice_number"] == invoice.invoice_number
    assert audit_log.new_value["status"] == "unpaid"



    test_db.refresh(cycle)
    assert cycle.invoice_number == invoice.invoice_number
    assert cycle.invoice_job_triggered_at is not None


def test_invoice_is_not_duplicated_on_repeated_scan(test_db):
    cycle = create_billing_cycle(test_db)

    tasks.scan_due_billing_cycles()
    tasks.scan_due_billing_cycles()

    invoices = (
        test_db.query(models.Invoice)
        .filter(
            models.Invoice.subscription_id == cycle.subscription_id
        )
        .all()
    )

    assert len(invoices) == 1
