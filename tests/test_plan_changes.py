from datetime import date, datetime, timedelta
from decimal import Decimal
import importlib

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.database as database
from app import models


# Use SQLite BEFORE importing app.main.
# This keeps its create_all() initialization away from PostgreSQL.
test_engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)
database.engine = test_engine

main = importlib.import_module("app.main")

models.Base.metadata.create_all(bind=test_engine)

TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=test_engine
)


def test_immediate_downgrade_creates_customer_credit_and_audit():
    db = TestingSessionLocal()

    try:
        today = date.today()
        cycle_start = today - timedelta(days=10)
        cycle_end = today + timedelta(days=20)

        old_plan = models.Plan(
            name="Downgrade Test Premium",
            price=Decimal("1500.00"),
            billing_interval="monthly",
            trial_days=0,
            is_archived=False
        )
        new_plan = models.Plan(
            name="Downgrade Test Basic",
            price=Decimal("1000.00"),
            billing_interval="monthly",
            trial_days=0,
            is_archived=False
        )

        db.add_all([old_plan, new_plan])
        db.flush()

        customer = models.Customer(
            name="Downgrade QA Customer",
            email="downgrade.qa@example.com",
            phone="9000000000"
        )
        db.add(customer)
        db.flush()

        subscription = models.Subscription(
            customer_id=customer.id,
            plan_id=old_plan.id,
            status="active",
            start_date=datetime.now(),
            is_paused=False
        )
        db.add(subscription)
        db.flush()

        cycle = models.BillingCycle(
            subscription_id=subscription.id,
            customer_id=customer.id,
            cycle_start_date=cycle_start,
            cycle_end_date=cycle_end,
            renewal_date=cycle_end,
            status="pending"
        )
        db.add(cycle)
        db.commit()

        subscription_id = subscription.id
        new_plan_id = new_plan.id

        total_days = (cycle_end - cycle_start).days
        remaining_days = (cycle_end - today).days

        expected_credit = (
            Decimal("1500.00") * Decimal(remaining_days)
            / Decimal(total_days)
        ).quantize(Decimal("0.01"))

        expected_charge = (
            Decimal("1000.00") * Decimal(remaining_days)
            / Decimal(total_days)
        ).quantize(Decimal("0.01"))

        expected_earned = expected_credit - expected_charge

        result = main.change_subscription_plan(
            subscription_id=subscription_id,
            plan_data=main.SubscriptionPlanChange(
                plan_id=new_plan_id,
                change_type="immediate"
            ),
            db=db
        )

        assert result.plan_id == new_plan_id

        credit_entry = db.query(models.CustomerCredit).filter(
            models.CustomerCredit.subscription_id == subscription_id
        ).one()

        assert Decimal(str(credit_entry.original_amount)) == expected_earned
        assert Decimal(str(credit_entry.remaining_amount)) == expected_earned
        assert credit_entry.source == "immediate_plan_downgrade"

        credit_audit = db.query(models.AuditLog).filter(
            models.AuditLog.entity_id == subscription_id,
            models.AuditLog.action == "subscription_credit_earned"
        ).one()

        assert credit_audit.new_value["amount"] == str(expected_earned)

        plan_audit = db.query(models.AuditLog).filter(
            models.AuditLog.entity_id == subscription_id,
            models.AuditLog.action == "subscription_plan_changed_prorated"
        ).one()

        assert plan_audit.new_value["plan_id"] == new_plan_id

        assert db.query(models.Invoice).filter(
            models.Invoice.subscription_id == subscription_id
        ).count() == 0

    finally:
        db.close()
