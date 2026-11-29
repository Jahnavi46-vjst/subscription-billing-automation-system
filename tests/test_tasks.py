
import pytest
from datetime import date, datetime, timedelta, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from decimal import Decimal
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
    cycle = create_billing_cycle(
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
    old_plan_id = subscription.plan_id

    subscription.scheduled_plan_id = new_plan.id
    test_db.commit()

    result = tasks.scan_due_billing_cycles()

    test_db.refresh(subscription)

    # Verify scheduled plan was applied.
    assert subscription.plan_id == new_plan.id
    assert subscription.scheduled_plan_id is None

    # Verify next billing cycle was created.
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
    assert result["next_cycles_created"] == 1

    # Verify renewal audit log.
    audit_log = (
        test_db.query(models.AuditLog)
        .filter(
            models.AuditLog.entity_type == "subscription",
            models.AuditLog.entity_id == subscription.id,
            models.AuditLog.action == "subscription_plan_changed_at_renewal"
        )
        .first()
    )

    assert audit_log is not None
    assert audit_log.old_value == {"plan_id": old_plan_id}
    assert audit_log.new_value == {"plan_id": new_plan.id}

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
    assert invoice.subtotal == Decimal("423.73")
    assert invoice.tax_amount == Decimal("76.27")
    assert invoice.total_amount == Decimal("500.00")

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


def test_customer_credit_is_applied_to_recurring_invoice(test_db):
    cycle = create_billing_cycle(test_db)

    # Create ₹200 customer credit.
    credit = models.CustomerCredit(
        customer_id=cycle.customer_id,
        subscription_id=cycle.subscription_id,
        original_amount=200,
        remaining_amount=200,
        source="test_downgrade_credit"
    )

    test_db.add(credit)
    test_db.commit()

    # Generate the recurring invoice.
    tasks.scan_due_billing_cycles()

    invoice = (
        test_db.query(models.Invoice)
        .filter(
            models.Invoice.subscription_id == cycle.subscription_id
        )
        .first()
    )

    test_db.refresh(credit)

    # Verify invoice amounts.
    assert invoice is not None
    assert invoice.subtotal == Decimal("423.73")
    assert invoice.tax_amount == Decimal("76.27")
    assert invoice.credit_applied == Decimal("200.00")
    assert invoice.total_amount == Decimal("300.00")
    assert invoice.status == "unpaid"

    # Verify remaining customer credit.
    assert credit.remaining_amount == 0

    # Verify credit application record.
    application = (
        test_db.query(models.CreditApplication)
        .filter(
            models.CreditApplication.customer_credit_id == credit.id,
            models.CreditApplication.invoice_id == invoice.id
        )
        .first()
    )

    assert application is not None
    assert application.applied_amount == 200

    # Verify credit audit log.
    audit_log = (
        test_db.query(models.AuditLog)
        .filter(
            models.AuditLog.entity_id == invoice.id,
            models.AuditLog.action == "invoice_credit_applied"
        )
        .first()
    )

    assert audit_log is not None




def test_full_customer_credit_settles_invoice(test_db):
    cycle = create_billing_cycle(test_db)

    credit = models.CustomerCredit(
        customer_id=cycle.customer_id,
        subscription_id=cycle.subscription_id,
        original_amount=500,
        remaining_amount=500,
        source="test_full_credit"
    )

    test_db.add(credit)
    test_db.commit()

    # First scan: generate and fully settle the invoice.
    tasks.scan_due_billing_cycles()

    invoice = (
        test_db.query(models.Invoice)
        .filter(
            models.Invoice.subscription_id == cycle.subscription_id
        )
        .first()
    )

    test_db.refresh(credit)
    test_db.refresh(cycle)

    assert invoice is not None
    assert invoice.credit_applied == 500
    assert invoice.total_amount == 0
    assert invoice.status == "paid"

    assert credit.remaining_amount == 0
    assert cycle.status == "completed"

    application = (
        test_db.query(models.CreditApplication)
        .filter(
            models.CreditApplication.invoice_id == invoice.id
        )
        .first()
    )

    assert application is not None
    assert application.applied_amount == 500

    # Second scan: create the next billing cycle.
    result = tasks.scan_due_billing_cycles()

    assert result["next_cycles_created"] == 1

    cycles = (
        test_db.query(models.BillingCycle)
        .filter(
            models.BillingCycle.subscription_id == cycle.subscription_id
        )
        .all()
    )

    assert len(cycles) == 2

    next_cycle = next(
        item for item in cycles if item.id != cycle.id
    )

    assert next_cycle.status == "pending"
    assert next_cycle.cycle_start_date == cycle.renewal_date

def test_customer_credit_can_be_shared_across_subscriptions(test_db):
    # Create the first subscription and its credit.
    first_cycle = create_billing_cycle(test_db)

    customer = test_db.query(models.Customer).filter(
        models.Customer.id == first_cycle.customer_id
    ).first()

    first_subscription = test_db.query(models.Subscription).filter(
        models.Subscription.id == first_cycle.subscription_id
    ).first()

    # Keep the first subscription's cycle from being processed.
    first_cycle.renewal_date = date.today() + timedelta(days=10)

    # Create a second subscription for the same customer.
    second_subscription = models.Subscription(
        customer_id=customer.id,
        plan_id=first_subscription.plan_id,
        status="active",
        start_date=datetime.now(),
        is_paused=False
    )

    test_db.add(second_subscription)
    test_db.commit()
    test_db.refresh(second_subscription)

    second_cycle = models.BillingCycle(
        subscription_id=second_subscription.id,
        customer_id=customer.id,
        cycle_start_date=date.today() - timedelta(days=30),
        cycle_end_date=date.today(),
        renewal_date=date.today(),
        status="pending"
    )

    test_db.add(second_cycle)

    # Credit originated from the first subscription.
    credit = models.CustomerCredit(
        customer_id=customer.id,
        subscription_id=first_subscription.id,
        original_amount=200,
        remaining_amount=200,
        source="test_shared_credit"
    )

    test_db.add(credit)
    test_db.commit()

    # The second subscription should use the customer's available credit.
    tasks.scan_due_billing_cycles()

    invoice = test_db.query(models.Invoice).filter(
        models.Invoice.subscription_id == second_subscription.id
    ).first()

    test_db.refresh(credit)

    assert invoice is not None
    assert invoice.credit_applied == 200
    assert invoice.total_amount == 300
    assert invoice.status == "unpaid"
    assert credit.remaining_amount == 0


def test_failed_invoice_generation_can_be_retried(test_db, monkeypatch):
    cycle = create_billing_cycle(test_db)

    original_hook = tasks.invoice_generation_hook
    attempts = {"count": 0}

    def fail_once(db, cycle, subscription, now):
        attempts["count"] += 1

        if attempts["count"] == 1:
            raise RuntimeError("Temporary invoice generation failure")

        return original_hook(db, cycle, subscription, now)

    monkeypatch.setattr(
        tasks,
        "invoice_generation_hook",
        fail_once
    )

    # First scan should fail without marking the invoice job complete.
    with pytest.raises(RuntimeError):
        tasks.scan_due_billing_cycles()

    test_db.refresh(cycle)

    assert cycle.invoice_job_triggered_at is None

    # Second scan should successfully retry.
    result = tasks.scan_due_billing_cycles()

    test_db.refresh(cycle)

    invoice = (
        test_db.query(models.Invoice)
        .filter(
            models.Invoice.subscription_id == cycle.subscription_id
        )
        .first()
    )

    assert result["due_cycles_found"] == 1
    assert invoice is not None
    assert cycle.invoice_job_triggered_at is not None
    assert attempts["count"] == 2

    invoices = (
        test_db.query(models.Invoice)
        .filter(
            models.Invoice.subscription_id == cycle.subscription_id
        )
        .all()
    )

    assert len(invoices) == 1


def test_retry_due_payments_processes_only_eligible_payments(
    test_db, monkeypatch
):
    cycle = create_billing_cycle(
        test_db,
        status="past_due"
    )

    now = datetime.now(timezone.utc)

    def create_failed_payment(next_retry_at, exhausted_at=None):
        invoice = models.Invoice(
            subscription_id=cycle.subscription_id,
            customer_id=cycle.customer_id,
            invoice_date=now,
            due_date=now,
            subtotal=500,
            tax_amount=0,
            total_amount=500,
            status="failed"
        )

        test_db.add(invoice)
        test_db.commit()
        test_db.refresh(invoice)

        payment = models.Payment(
            invoice_id=invoice.id,
            amount=500,
            payment_method="mock",
            status="failed",
            attempt_count=1,
            next_retry_at=next_retry_at,
            retry_exhausted_at=exhausted_at
        )

        test_db.add(payment)
        test_db.commit()
        test_db.refresh(payment)

        return payment

    # This payment should be retried.
    eligible = create_failed_payment(
        now - timedelta(minutes=5)
    )

    # This payment is not due yet.
    create_failed_payment(
        now + timedelta(days=1)
    )

    # This payment has exhausted its retries.
    create_failed_payment(
        now - timedelta(minutes=5),
        exhausted_at=now
    )

    processed_ids = []

    from app import main

    def mock_process_payment(payment_data, customer, db):
        processed_ids.append(payment_data.invoice_id)

    monkeypatch.setattr(
        main,
        "process_mock_payment",
        mock_process_payment
    )

    result = tasks.retry_due_payments()

    assert result["checked"] == 1
    assert result["processed"] == 1
    assert result["errors"] == 0
    assert eligible.invoice_id in processed_ids
def test_gst_is_inclusive_for_9999_plan(test_db):
    cycle = create_billing_cycle(test_db)

    subscription = (
        test_db.query(models.Subscription)
        .filter(models.Subscription.id == cycle.subscription_id)
        .first()
    )

    plan = (
        test_db.query(models.Plan)
        .filter(models.Plan.id == subscription.plan_id)
        .first()
    )

    plan.price = Decimal("9999.00")
    test_db.commit()

    tasks.scan_due_billing_cycles()

    invoice = (
        test_db.query(models.Invoice)
        .filter(
            models.Invoice.subscription_id == cycle.subscription_id
        )
        .first()
    )

    assert invoice is not None
    assert invoice.subtotal == Decimal("8473.73")
    assert invoice.tax_amount == Decimal("1525.27")
    assert invoice.total_amount == Decimal("9999.00")
