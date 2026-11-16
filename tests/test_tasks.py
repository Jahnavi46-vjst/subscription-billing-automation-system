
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
    renewal_date=None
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
        cycle_start_date=today,
        cycle_end_date=today + timedelta(days=30),
        renewal_date=renewal_date or today,
        status="pending"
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
        lambda cycle_id: processed.append(cycle_id)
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
        lambda cycle_id: processed.append(cycle_id)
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
        lambda cycle_id: processed.append(cycle_id)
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
        lambda cycle_id: processed.append(cycle_id)
    )

    result = tasks.scan_due_billing_cycles()

    assert result["due_cycles_found"] == 0
    assert processed == []
