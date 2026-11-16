
import logging
from datetime import date

from app.celery_app import celery_app
from app.database import SessionLocal
from app import models

logger = logging.getLogger(__name__)


def invoice_generation_hook(cycle_id: int):
    """
    Milestone 1 placeholder.
    Actual invoice generation will be implemented in a later milestone.
    """
    logger.info(
        "Invoice generation hook reached for billing cycle ID: %s",
        cycle_id
    )


@celery_app.task(name="app.tasks.scan_due_billing_cycles")
def scan_due_billing_cycles():
    db = SessionLocal()

    try:
        due_cycles = (
            db.query(models.BillingCycle)
            .join(
                models.Subscription,
                models.BillingCycle.subscription_id
                == models.Subscription.id
            )
            .filter(
                models.BillingCycle.status == "pending",
                models.BillingCycle.renewal_date <= date.today(),
                models.Subscription.status == "active",
                models.Subscription.is_paused.is_(False)
            )
            .all()
        )

        processed_cycle_ids = []

        for cycle in due_cycles:
            invoice_generation_hook(cycle.id)
            processed_cycle_ids.append(cycle.id)

        logger.info(
            "Billing scan completed. Due cycles found: %s",
            len(processed_cycle_ids)
        )

        return {
            "due_cycles_found": len(processed_cycle_ids),
            "cycle_ids": processed_cycle_ids
        }

    except Exception:
        logger.exception("Error during scheduled billing scan")
        raise

    finally:
        db.close()
