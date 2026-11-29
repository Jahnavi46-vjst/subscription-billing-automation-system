
import calendar
import logging
from datetime import date, datetime, timezone, timedelta
from decimal import Decimal
from types import SimpleNamespace
from app.celery_app import celery_app
from app.database import SessionLocal
from app import models


logger = logging.getLogger(__name__)


def invoice_generation_hook(
    db,
    cycle,
    subscription,
    now,
    tax_rate_percent=18
):
    """
    Generate an invoice for a due billing cycle.
    Prevent duplicate invoices and apply available customer credits.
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

    # Retrieve customer.
    customer = (
        db.query(models.Customer)
        .filter(
            models.Customer.id == subscription.customer_id
        )
        .first()
    )

    # Retrieve subscription plan.
    plan = (
        db.query(models.Plan)
        .filter(
            models.Plan.id == subscription.plan_id
        )
        .first()
    )

    if not customer or not plan:
        raise ValueError("Customer or Plan not found")

    # Plan price is GST-inclusive.
    # # Extract the base price and GST without increasing the customer price.
    gross_total = Decimal(str(plan.price)).quantize(Decimal("0.01"))
    tax_rate = Decimal(str(tax_rate_percent))
    if tax_rate < Decimal("0"):
        raise ValueError("Tax rate cannot be negative")
    if tax_rate > Decimal("0"):
        subtotal = (
        gross_total * Decimal("100") /
        (Decimal("100") + tax_rate)
    ).quantize(Decimal("0.01"))
        tax_amount = (gross_total - subtotal).quantize(
        Decimal("0.01"))
    else:
        subtotal = gross_total
        tax_amount = Decimal("0.00")

    # Apply available customer credits.
    remaining_due = gross_total

    credit_allocations = []
    credit_applied = Decimal("0.00")

    available_credits = (
        db.query(models.CustomerCredit)
        .filter(
            models.CustomerCredit.customer_id == customer.id,
            models.CustomerCredit.remaining_amount > 0
        )
        .order_by(models.CustomerCredit.id.asc())
        .with_for_update()
        .all()
    )

    for credit_entry in available_credits:
        if remaining_due <= Decimal("0.00"):
            break

        available_amount = Decimal(
            str(credit_entry.remaining_amount)
        )

        applied_amount = min(
            available_amount,
            remaining_due
        ).quantize(Decimal("0.01"))

        if applied_amount <= Decimal("0.00"):
            continue

        credit_allocations.append(
            (credit_entry, applied_amount)
        )

        credit_applied += applied_amount
        remaining_due -= applied_amount

    total_amount = remaining_due.quantize(Decimal("0.01"))

    invoice_status = (
        "paid"
        if remaining_due == Decimal("0.00")
        else "unpaid"
    )

    invoice_status = (
        "paid"
        if total_amount == Decimal("0.00")
        else "unpaid"
    )

    # Create invoice.
    invoice = models.Invoice(
        subscription_id=subscription.id,
        customer_id=customer.id,

        customer_name=customer.name,
        customer_email=customer.email,
        customer_phone=customer.phone,

        plan_name=plan.name,
        plan_billing_interval=plan.billing_interval,

        invoice_date=now,
        due_date=now + timedelta(days=7),

        subtotal=subtotal,
        tax_amount=tax_amount,
        credit_applied=credit_applied,
        total_amount=total_amount,
        status=invoice_status
    )

    db.add(invoice)
    db.flush()

    # Deduct applied credits and record credit applications.
    for credit_entry, applied_amount in credit_allocations:

        credit_entry.remaining_amount = (
            Decimal(str(credit_entry.remaining_amount))
            - applied_amount
        ).quantize(Decimal("0.01"))

        db.add(
            models.CreditApplication(
                customer_credit_id=credit_entry.id,
                invoice_id=invoice.id,
                applied_amount=applied_amount
            )
        )

    # Fully credit-covered invoices are already settled.
    if total_amount == Decimal("0.00"):
        cycle.status = "completed"

    # Record invoice creation in audit log.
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
                "gross_total": str(gross_total),
                "credit_applied": str(credit_applied),
                "total_amount": str(total_amount),
                "status": invoice.status
            }
        )
    )

    # Record credit application in audit log.
    if credit_applied > Decimal("0.00"):
        db.add(
            models.AuditLog(
                entity_type="invoice",
                entity_id=invoice.id,
                action="invoice_credit_applied",
                new_value={
                    "invoice_number": invoice.invoice_number,
                    "credit_applied": str(credit_applied),
                    "remaining_due": str(total_amount),
                    "fully_settled": (
                        total_amount == Decimal("0.00")
                    )
                }
            )
        )

    # Store invoice number in billing cycle.
    cycle.invoice_number = invoice.invoice_number

    logger.info(
        "Invoice %s generated for billing cycle %s. "
        "Credit applied: %s, amount due: %s",
        invoice.invoice_number,
        cycle.id,
        credit_applied,
        total_amount
    )

    return invoice


def calculate_next_cycle_date(
    start_date: date,
    billing_interval: str
) -> date:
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


def create_next_billing_cycle(
    db,
    subscription,
    current_cycle,
    now
):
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
        .filter(
            models.Plan.id == subscription.plan_id
        )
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
    """
    Scan due billing cycles and generate invoices.
    Handle subscription renewals, cancellations and scheduled plan changes.
    """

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
                models.BillingCycle.status.in_(
                    ["pending", "completed"]
                ),
                models.Subscription.status == "active",
                models.Subscription.is_paused.is_(False)
            )
            .order_by(
                models.BillingCycle.renewal_date
            )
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

            # A completed cycle is already paid or settled.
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
                        old_value={
                            "status": old_status
                        },
                        new_value={
                            "status": "cancelled"
                        }
                    )
                )

                cancelled_subscription_ids.append(
                    subscription.id
                )

                logger.info(
                    "Subscription %s cancelled at period end",
                    subscription.id
                )

                continue

            # Apply scheduled plan change before creating next cycle.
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
                        old_value={
                            "plan_id": old_plan_id
                        },
                        new_value={
                            "plan_id": new_plan_id
                        }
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
            "Billing scan completed. Processed: %s, "
            "next cycles created: %s",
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

        logger.exception(
            "Error during scheduled billing scan"
        )

        raise

    finally:
        db.close()


@celery_app.task(name="app.tasks.retry_due_payments")
def retry_due_payments():
    """
    Automatically process payment retries when their scheduled
    retry time has arrived.
    """

    db = SessionLocal()

    try:
        now = datetime.now(timezone.utc)

        due_payments = (
            db.query(models.Payment)
            .join(
                models.Invoice,
                models.Payment.invoice_id == models.Invoice.id
            )
            .join(
                models.Subscription,
                models.Invoice.subscription_id == models.Subscription.id
            )
            .filter(
                models.Payment.status == "failed",
                models.Payment.next_retry_at.isnot(None),
                models.Payment.next_retry_at <= now,
                models.Payment.retry_exhausted_at.is_(None),
                models.Invoice.status == "failed",
                models.Subscription.status == "past_due"
            )
            .order_by(models.Payment.next_retry_at.asc())
            .all()
        )

        payment_ids = [payment.id for payment in due_payments]

        # Import at runtime to avoid a circular import.
        from app.main import process_mock_payment

        processed = 0
        errors = 0

        for payment_id in payment_ids:
            try:
                payment = (
                    db.query(models.Payment)
                    .filter(models.Payment.id == payment_id)
                    .first()
                )

                if not payment:
                    continue
                invoice = db.query(models.Invoice).filter(
                    models.Invoice.id == payment.invoice_id
                ).first()

                if not invoice:
                    raise ValueError(
                        f"Invoice not found for payment ID {payment_id}"
                    )

                customer = db.query(models.Customer).filter(
                    models.Customer.id == invoice.customer_id
                ).first()

                if not customer:
                    raise ValueError(
                        f"Customer not found for invoice ID {invoice.id}"
                    )

                payment_data = SimpleNamespace(
                    invoice_id=payment.invoice_id,
                    payment_method=payment.payment_method
                )

                process_mock_payment(payment_data, customer, db)
                processed += 1

            except Exception:
                db.rollback()
                errors += 1
                logger.exception(
                    "Automatic retry failed for payment ID %s",
                    payment_id
                )

        result = {
            "checked": len(payment_ids),
            "processed": processed,
            "errors": errors,
            "payment_ids": payment_ids
        }

        logger.info("Payment retry scan completed: %s", result)

        return result

    except Exception:
        db.rollback()
        logger.exception("Payment retry task failed")
        raise

    finally:
        db.close()
