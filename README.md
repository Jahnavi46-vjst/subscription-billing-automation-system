# Subscription Billing Automation System

A subscription billing backend built using **Python, FastAPI, PostgreSQL, Celery, and Redis**, with a React-based frontend. The system manages subscription plans, customers, subscription lifecycles, billing cycles, automated invoice generation, and scheduled billing operations.

## Project Overview

**Project:** Creation of Subscription Billing Automation System Using Recurring Revenue Model

**Current Milestone:** Milestone 1 â€“ Backend Architecture and Basic Frontend

## Technology Stack

- **Backend:** Python, FastAPI
- **Database:** PostgreSQL
- **ORM:** SQLAlchemy
- **Frontend:** React, Vite
- **PDF Generation:** jsPDF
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
- Create subsequent billing cycles after completed cycles.
- Prevent duplicate billing-cycle creation.

### 6. Audit Logging
- Record important subscription-related activities for tracking and auditing.
- Record scheduled invoice creation.
- Store invoice details, including invoice number, subscription ID, customer ID, and billing amounts.

### 7. Scheduled Billing with Celery
- Configure Celery with Upstash Redis.
- Run periodic billing-cycle scans using Celery Beat.
- Identify due pending billing cycles.
- Skip paused, cancelled, and future-dated subscriptions.
- Automatically generate invoices for eligible due billing cycles.
- Prevent duplicate invoice generation during repeated scans.
- Apply scheduled plan changes at renewal.
- Process cancellation requests at the end of the billing period.
- Record invoice creation in the audit log.

### 8. Authentication
- User registration and login.
- JWT-based authentication.
- Protected user profile endpoint.
- Frontend authentication integration.

### 9. Automated Testing
- Pytest-based automated test suite.
- Test active subscriptions with due billing cycles.
- Test paused, future-dated, and cancelled subscriptions.
- Test next billing-cycle creation.
- Test scheduled plan changes at renewal.
- Test cancellation at period end.
- Test duplicate billing-cycle prevention.
- Test automated invoice generation and audit logging.
- Test duplicate invoice prevention.

## Project Structure

```text
subscription-billing-system/
â”‚
â”œâ”€â”€ app/
â”‚   â”œâ”€â”€ __init__.py
â”‚   â”œâ”€â”€ main.py
â”‚   â”œâ”€â”€ models.py
â”‚   â”œâ”€â”€ schemas.py
â”‚   â”œâ”€â”€ database.py
â”‚   â”œâ”€â”€ security.py
â”‚   â”œâ”€â”€ celery_app.py
â”‚   â”œâ”€â”€ tasks.py
â”‚   â”œâ”€â”€ create_tables.py
â”‚   â””â”€â”€ check_db.py
â”‚
â”œâ”€â”€ frontend/
â”‚
â”œâ”€â”€ tests/
â”‚   â””â”€â”€ test_tasks.py
â”‚
â”œâ”€â”€ .env
â”œâ”€â”€ .gitignore
â””â”€â”€ README.md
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
python -m pip install -r requirements.txt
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

The automated test suite currently contains **10 tests** covering:

- Active subscriptions with due billing cycles.
- Paused, future-dated, and cancelled subscriptions.
- Creation of subsequent billing cycles.
- Scheduled plan changes at renewal.
- Cancellation at period end.
- Duplicate billing-cycle prevention.
- Automated invoice generation.
- Invoice audit logging.
- Duplicate invoice prevention.

## Milestone 1 Scope

The milestone includes backend architecture, database models, API development, customer and plan management, subscription lifecycle management, recurring billing-cycle processing, scheduled invoice generation, authentication, audit logging, and automated testing.

The scheduled invoice-generation workflow has been implemented and verified using PostgreSQL and automated tests. Scheduled invoices currently use a **0% tax rate**.

## Future Enhancements

The following features are planned for future development:


- Payment gateway integration and webhooks.
- Payment retry schedules.
- Refund processing.
- Configurable tax calculations.
- Usage-based billing.
- Advanced React dashboard and recurring revenue analytics.

## Project Status

**Milestone 1:** Core backend implementation, basic frontend authentication, subscription lifecycle management, scheduled billing, automated invoice generation, audit logging, and automated testing implemented.

**Testing Status:** All 10 automated tests passed.