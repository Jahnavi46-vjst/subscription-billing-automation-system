# Subscription Billing Automation System

A subscription billing backend built using **Python, FastAPI, PostgreSQL, Celery, and Redis**, with a React-based frontend. The system manages subscription plans, customers, subscription lifecycles, billing cycles, and scheduled billing operations.

## Project Overview

**Project:** Creation of Subscription Billing Automation System Using Recurring Revenue Model

**Current Milestone:** Milestone 1 – Backend Architecture and Basic Frontend

## Technology Stack

- **Backend:** Python, FastAPI
- **Database:** PostgreSQL
- **ORM:** SQLAlchemy
- **Frontend:** React, Vite
- **Task Queue:** Celery
- **Message Broker:** Upstash Redis
- **Testing:** Pytest
- **Authentication:** JWT

## Implemented Features

### 1. Plan Management
- Create and manage subscription plans.
- Support monthly and annual billing intervals.
- Store plan pricing, trial duration, and features.

### 2. Customer Management
- Create and retrieve customer records.
- Store customer name, email, and company details.

### 3. Subscription Management
- Create subscriptions for customers.
- Change subscription plans.
- Cancel subscriptions.
- Manage subscription lifecycle transitions:
  - Trial
  - Active
  - Past Due
  - Cancelled

### 4. Pause and Resume
- Pause and resume subscriptions using separate pause flags.
- Preserve the subscription's lifecycle status.
- Extend subscription and pending billing-cycle dates based on the pause duration.

### 5. Billing Cycle Management
- Generate billing cycles.
- Support monthly and annual renewal dates.
- Track pending and completed billing cycles.

### 6. Audit Logging
- Record important subscription-related activities for tracking and auditing.

### 7. Scheduled Billing with Celery
- Configure Celery with Upstash Redis.
- Run periodic billing-cycle scans using Celery Beat.
- Identify due pending billing cycles.
- Skip paused, cancelled, and future-dated subscriptions.
- Include an invoice-generation hook for future implementation.

### 8. Authentication
- User registration and login.
- JWT-based authentication.
- Protected user profile endpoint.
- Frontend authentication integration.

### 9. Automated Testing
- Pytest-based automated tests.
- Test active due cycles, paused subscriptions, future cycles, and cancelled subscriptions.

## Project Structure

```text
subscription-billing-system/
│
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── models.py
│   ├── schemas.py
│   ├── database.py
│   ├── security.py
│   ├── celery_app.py
│   ├── tasks.py
│   ├── create_tables.py
│   └── check_db.py
│
├── frontend/
│
├── tests/
│   └── test_tasks.py
│
├── .env
├── .gitignore
└── README.md
```

## Setup and Installation

### 1. Clone the Repository

```bash
git clone <your-repository-url>
cd subscription-billing-system
```

### 2. Create and Activate Virtual Environment

```bash
python -m venv venv
```

Windows PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

### 3. Install Dependencies

```bash
pip install fastapi uvicorn sqlalchemy psycopg2-binary python-dotenv python-jose[cryptography] passlib[bcrypt] python-multipart celery redis pytest
```

### 4. Configure Environment Variables

Create a `.env` file in the project root.

Configure the following variables using your own PostgreSQL and Upstash Redis credentials:

```env
DB_USER=your_database_user
DB_PASSWORD=your_database_password
DB_HOST=localhost
DB_PORT=5432
DB_NAME=subscription_db

UPSTASH_REDIS_HOST=your_redis_host
UPSTASH_REDIS_PORT=6379
UPSTASH_REDIS_PASSWORD=your_redis_password

BILLING_SCAN_INTERVAL_SECONDS=10
```

**Important:** Never commit `.env` or expose database and Redis credentials.

### 5. Verify Database Connection

```bash
python -m app.check_db
```

### 6. Start the FastAPI Server

```bash
uvicorn app.main:app --reload
```

API documentation:

```text
http://127.0.0.1:8000/docs
```

## Running Celery

Keep the FastAPI server running.

### Terminal 1: Start Celery Worker

```bash
celery -A app.celery_app.celery_app worker --pool=solo --loglevel=info
```

### Terminal 2: Start Celery Beat

```bash
celery -A app.celery_app.celery_app beat --loglevel=info
```

Celery Beat periodically triggers the billing-cycle scanning task. The worker processes the scheduled task and logs the scan results.

The scan interval can be configured using:

```env
BILLING_SCAN_INTERVAL_SECONDS=10
```

## Running Automated Tests

Execute the test suite from the project root:

```bash
python -m pytest -v
```

The current automated test suite contains four tests covering:

- Processing active subscriptions with due billing cycles.
- Skipping paused subscriptions.
- Skipping future-dated billing cycles.
- Skipping cancelled subscriptions.

## Milestone 1 Scope

The current milestone focuses on backend architecture, database models, API development, subscription lifecycle management, scheduled billing-cycle scanning, authentication, audit logging, and automated testing.

The invoice-generation task is currently a placeholder hook. It does not create actual invoices.

## Future Enhancements

The following features are planned for later milestones:

- Actual invoice generation and PDF export.
- Proration calculations.
- Payment gateway integration and webhooks.
- Payment retry schedules.
- Refund processing.
- Tax calculations.
- Usage-based billing.
- Advanced React dashboard and recurring revenue analytics.

## Project Status

**Milestone 1:** Core backend implementation, basic frontend authentication, scheduled billing infrastructure, and automated tests implemented.