
import os
from urllib.parse import quote
from datetime import timedelta
from celery import Celery
from dotenv import load_dotenv

load_dotenv()

REDIS_HOST = os.getenv("UPSTASH_REDIS_HOST")
REDIS_PORT = os.getenv("UPSTASH_REDIS_PORT")
REDIS_PASSWORD = os.getenv("UPSTASH_REDIS_PASSWORD")

if not all([REDIS_HOST, REDIS_PORT, REDIS_PASSWORD]):
    raise ValueError("Upstash Redis credentials are missing from .env")

redis_url = (
    f"rediss://:{quote(REDIS_PASSWORD, safe='')}"
    f"@{REDIS_HOST}:{REDIS_PORT}/0?ssl_cert_reqs=required"
)

celery_app = Celery(
    "subscription_billing",
    broker=redis_url,
    backend=redis_url,
    include=["app.tasks"]
)

celery_app.conf.update(
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    broker_connection_retry_on_startup=True,
)

BILLING_SCAN_INTERVAL_SECONDS = int(
    os.getenv("BILLING_SCAN_INTERVAL_SECONDS", "10")
)

celery_app.conf.beat_schedule = {
    "scan-due-billing-cycles": {
        "task": "app.tasks.scan_due_billing_cycles",
        "schedule": timedelta(
            seconds=BILLING_SCAN_INTERVAL_SECONDS
        ),
    },

    "retry-due-payments": {
        "task": "app.tasks.retry_due_payments",
        "schedule": timedelta(seconds=60),
    }
}