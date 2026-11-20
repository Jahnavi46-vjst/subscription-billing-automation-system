# Subscription Billing Automation System

A subscription billing automation platform built using **Python, FastAPI, PostgreSQL, Celery, Redis, and React**. The system manages subscription plans, customers, subscription lifecycles, recurring billing cycles, automated invoice generation, plan changes, and customer credits.

## Project Overview

**Project:** Creation of Subscription Billing Automation System Using Recurring Revenue Model

**Milestone:** Backend Architecture and Basic Frontend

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
- Prevent changes to archived plans.

### 2. Customer Management
- Create and retrieve customer records.
- Store customer name, email, and contact details.
- Associate customers with subscriptions and invoices.

### 3. Subscription Management
- Create and manage customer subscriptions.
- Support plan changes and cancellation.
- Manage subscription lifecycle states:
  - Trial
  - Active
  - Past Due
  - Cancelled

### 4. Pause and Resume
- Pause and resume subscriptions using separate pause flags.
- Preserve subscription lifecycle status.
- Extend subscription and pending billing-cycle dates based on pause duration.

### 5. Billing Cycle Management
- Generate monthly and annual billing cycles.
- Track pending and completed billing cycles.
- Create subsequent billing cycles after renewal.
- Prevent duplicate billing-cycle creation.

### 6. Proration and Plan Changes
- Calculate prorated charges for immediate plan upgrades.
- Calculate unused subscription value during plan changes.
- Support immediate plan changes.
- Support scheduled plan changes at the next billing cycle.
- Apply scheduled plan changes during renewal.
- Generate invoices for applicable immediate plan-change charges.

### 7. Customer Credit Management
- Generate customer credits from eligible immediate plan downgrades.
- Maintain a customer credit ledger.
- Track original and remaining credit balances.
- Apply available credits to recurring invoices.
- Support partial and full invoice credit settlement.
- Maintain credit application records and audit logs.

### 8. Invoice Management
- Generate invoices for recurring billing cycles.
- Track subtotal, tax, credit applied, and amount due.
- Maintain invoice payment status.
- Prevent duplicate invoice generation.
- Retrieve invoices through protected API endpoints.
- Export invoices as PDF from the frontend dashboard.

### 9. Audit Logging
- Record important subscription-related activities.
- Track plan changes and customer credit creation.
- Record invoice generation and credit applications.
- Maintain relevant billing activity details.

### 10. Scheduled Billing with Celery
- Configure Celery with Upstash Redis.
- Run periodic billing-cycle scans using Celery Beat.
- Identify due pending billing cycles.
- Skip paused, cancelled, and future-dated subscriptions.
- Automatically generate invoices for eligible billing cycles.
- Process scheduled plan changes at renewal.
- Process cancellation requests at the end of the billing period.
- Prevent duplicate invoice generation.

### 11. Authentication
- User registration and login.
- JWT-based authentication.
- Protected customer and invoice endpoints.
- Frontend authentication integration.

### 12. Automated Testing
- Pytest-based automated test suite.
- Test billing-cycle scanning and renewal.
- Test paused, future-dated, and cancelled subscriptions.
- Test next billing-cycle creation.
- Test scheduled plan changes at renewal.
- Test cancellation at period end.
- Test duplicate billing-cycle prevention.
- Test automated invoice generation and audit logging.
- Test partial customer credit application.
- Test customer credits shared across subscriptions.
- Test full credit settlement of invoices.
- Test renewal after full credit settlement.
- Test failed invoice generation and retry.
- Test immediate subscription plan downgrade.

## Project Structure

```text
subscription-billing-system/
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
â”œâ”€â”€ frontend/
â”œâ”€â”€ tests/
â”‚   â””â”€â”€ test_tasks.py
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

Configure your PostgreSQL and Upstash Redis credentials:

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

## Running the Frontend

```bash
cd frontend
npm install
npm run dev
```

For a production build:

```bash
npm run build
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

Celery Beat periodically triggers the billing-cycle scanning task, while the worker processes scheduled billing operations.

## Running Automated Tests

Execute the test suite from the project root:

```bash
python -m pytest -v
```

**Latest verification: 15 tests passed.**

The test suite covers recurring billing, renewal processing, scheduled plan changes, cancellation, duplicate prevention, invoice generation, and customer credit application.

## Billing and Credit Notes

- Recurring invoice generation supports customer credit application.
- Credits are applied against invoice amounts due.
- Fully credit-covered invoices are marked as paid.
- Partially credit-covered invoices retain the remaining amount due.
- The current recurring invoice implementation uses a 0% tax rate unless tax calculation is separately configured.

## Project Status

**Implemented:** Backend architecture, database models, API endpoints, customer and plan management, subscription lifecycle management, proration, plan changes, customer credit ledger, recurring invoice generation, authentication, audit logging, and basic React frontend functionality.

**Latest Verification:**
- Backend automated tests: 15 passed.
- Frontend production build: successful.
- PostgreSQL credit tables and invoice column: verified.

## Future Enhancements

- Payment gateway integration and real payment webhooks.
- Automated payment retry schedules.
- Refund processing.
- Configurable tax calculations.
- Usage-based billing.
- Advanced recurring revenue analytics and dashboard enhancements.
- Additional API integration tests and edge-case coverage.