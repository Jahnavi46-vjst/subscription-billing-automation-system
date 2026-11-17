
import calendar
import logging
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal

from app.celery_app import celery_app
from app.database import SessionLocal
from app import models

logger = logging.getLogger(__name__)


def invoice_generation_hook(db, cycle, subscription, now):
    """
    Generate an invoice for a due billing cycle.
    Prevent duplicate invoices for the same billing cycle.
    """

    # Check whether this cycle already has an invoice.
    if cycle.invoice_number:
        existing_invoice = (
            db.query(models.Invoice)
            .filter(
                models.Invoice.invoice_number == cycle.invoice_number
            )
            .first()
        )

        if existing_invoice:
            logger.info(
                "Invoice already exists for cycle %s",
                cycle.id
            )
            return existing_invoice

    customer = (
        db.query(models.Customer)
        .filter(
            models.Customer.id == subscription.customer_id
        )
        .first()
    )

    plan = (
        db.query(models.Plan)
        .filter(
            models.Plan.id == subscription.plan_id
        )
        .first()
    )

    if not customer or not plan:
        raise ValueError("Customer or Plan not found")

    subtotal = Decimal(str(plan.price))
    tax_amount = Decimal("0.00")
    total_amount = subtotal + tax_amount

    invoice = models.Invoice(
        subscription_id=subscription.id,
        customer_id=customer.id,
        invoice_date=now,
        due_date=now + timedelta(days=7),
        subtotal=subtotal,
        tax_amount=tax_amount,
        total_amount=total_amount,
        status="unpaid"
    )

    db.add(invoice)
    db.flush()

    # Record invoice creation in the audit log.
    db.add(
        models.AuditLog(
            entity_type="invoice",
            entity_id=invoice.id,
            action="invoice_created",
            new_value={
                "invoice_number": invoice.invoice_number,
                "subscription_id": subscription.id,
                "customer_id": customer.id,
                "subtotal": str(subtotal),
                "tax_amount": str(tax_amount),
                "total_amount": str(total_amount),
                "status": invoice.status
            }
        )
    )


    # Store the generated invoice number in the billing cycle.
    cycle.invoice_number = invoice.invoice_number

    logger.info(
        "Invoice %s generated for billing cycle %s",
        invoice.invoice_number,
        cycle.id
    )

    return invoice


def calculate_next_cycle_date(start_date: date, billing_interval: str) -> date:
    """
    Calculate the next billing date while preserving the day of the month.
    """
    interval = billing_interval.lower()

    if interval == "monthly":
        year = start_date.year
        month = start_date.month + 1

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

    raise ValueError(
        f"Unsupported billing interval: {billing_interval}"
    )


def create_next_billing_cycle(db, subscription, current_cycle, now):
    """
    Create the next cycle after a completed cycle.
    Prevent duplicate cycles for the same subscription and start date.
    """
    next_start = current_cycle.renewal_date

    existing_cycle = (
        db.query(models.BillingCycle)
        .filter(
            models.BillingCycle.subscription_id == subscription.id,
            models.BillingCycle.cycle_start_date == next_start
        )
        .first()
    )

    if existing_cycle:
        logger.info(
            "Next billing cycle already exists for subscription %s",
            subscription.id
        )
        return existing_cycle

    plan = (
        db.query(models.Plan)
        .filter(models.Plan.id == subscription.plan_id)
        .first()
    )

    if not plan:
        raise ValueError(
            f"Plan {subscription.plan_id} not found"
        )

    next_end = calculate_next_cycle_date(
        next_start,
        plan.billing_interval
    )

    next_cycle = models.BillingCycle(
        subscription_id=subscription.id,
        customer_id=subscription.customer_id,
        cycle_start_date=next_start,
        cycle_end_date=next_end,
        renewal_date=next_end,
        status="pending"
    )

    db.add(next_cycle)

    logger.info(
        "Created next billing cycle for subscription %s: %s to %s",
        subscription.id,
        next_start,
        next_end
    )

    return next_cycle


@celery_app.task(name="app.tasks.scan_due_billing_cycles")
def scan_due_billing_cycles(as_of=None):
    db = SessionLocal()

    try:
        if isinstance(as_of, str):
            scan_date = date.fromisoformat(as_of)
        elif isinstance(as_of, date):
            scan_date = as_of
        else:
            scan_date = date.today()

        due_cycles = (
            db.query(models.BillingCycle)
            .join(
                models.Subscription,
                models.BillingCycle.subscription_id
                == models.Subscription.id
            )
            .filter(
                models.BillingCycle.renewal_date <= scan_date,
                models.BillingCycle.status.in_(["pending", "completed"]),
                models.Subscription.status == "active",
                models.Subscription.is_paused.is_(False)
            )
            .order_by(models.BillingCycle.renewal_date)
            .all()
        )

        processed_cycle_ids = []
        created_cycle_ids = []
        cancelled_subscription_ids = []
        now = datetime.now(timezone.utc)

        for cycle in due_cycles:
            subscription = (
                db.query(models.Subscription)
                .filter(
                    models.Subscription.id == cycle.subscription_id
                )
                .with_for_update()
                .first()
            )

            if not subscription:
                continue

            if (
                subscription.status != "active"
                or subscription.is_paused
            ):
                continue

            # Generate an invoice for pending cycles only once.
            if cycle.status == "pending":
                if cycle.invoice_job_triggered_at is not None:
                    continue

                invoice_generation_hook(
                    db,
                    cycle,
                    subscription,
                    now
                )

                cycle.invoice_job_triggered_at = now
                processed_cycle_ids.append(cycle.id)
                continue

            # A completed cycle is already paid.
            processed_cycle_ids.append(cycle.id)

            # Process end-of-cycle cancellation.
            if subscription.cancel_at_period_end:
                old_status = subscription.status

                subscription.status = "cancelled"
                subscription.status_changed_at = now
                subscription.updated_at = now
                subscription.cancel_at_period_end = False
                subscription.scheduled_plan_id = None
                subscription.is_paused = False
                subscription.paused_at = None

                db.add(
                    models.AuditLog(
                        entity_type="subscription",
                        entity_id=subscription.id,
                        action="subscription_cancelled_at_period_end",
                        old_value={"status": old_status},
                        new_value={"status": "cancelled"}
                    )
                )

                cancelled_subscription_ids.append(subscription.id)

                logger.info(
                    "Subscription %s cancelled at period end",
                    subscription.id
                )

                continue

            # Apply a scheduled plan change before creating the next cycle.
            if subscription.scheduled_plan_id is not None:
                old_plan_id = subscription.plan_id
                new_plan_id = subscription.scheduled_plan_id

                new_plan = (
                    db.query(models.Plan)
                    .filter(
                        models.Plan.id == new_plan_id,
                        models.Plan.is_archived.is_(False)
                    )
                    .first()
                )

                if not new_plan:
                    raise ValueError(
                        f"Scheduled plan {new_plan_id} not found or archived"
                    )

                subscription.plan_id = new_plan_id
                subscription.scheduled_plan_id = None
                subscription.updated_at = now

                db.add(
                    models.AuditLog(
                        entity_type="subscription",
                        entity_id=subscription.id,
                        action="subscription_plan_changed_at_renewal",
                        old_value={"plan_id": old_plan_id},
                        new_value={"plan_id": new_plan_id}
                    )
                )

                logger.info(
                    "Subscription %s plan changed from %s to %s",
                    subscription.id,
                    old_plan_id,
                    new_plan_id
                )

            # Create the next cycle using the current plan.
            next_cycle = create_next_billing_cycle(
                db,
                subscription,
                cycle,
                now
            )

            if next_cycle:
                created_cycle_ids.append(next_cycle.id)

        db.commit()

        logger.info(
            "Billing scan completed. Processed: %s, next cycles created: %s",
            len(processed_cycle_ids),
            len(created_cycle_ids)
        )

        return {
            "due_cycles_found": len(processed_cycle_ids),
            "cycle_ids": processed_cycle_ids,
            "next_cycles_created": len(created_cycle_ids),
            "next_cycle_ids": created_cycle_ids,
            "cancelled_subscriptions": cancelled_subscription_ids
        }

    except Exception:
        db.rollback()
        logger.exception("Error during scheduled billing scan")
        raise

    finally:
        db.close()
