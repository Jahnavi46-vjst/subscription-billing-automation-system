
BEGIN;

-- 1. Add retry tracking fields to existing payments table
ALTER TABLE payments
ADD COLUMN IF NOT EXISTS attempt_count INTEGER NOT NULL DEFAULT 0;

ALTER TABLE payments
ADD COLUMN IF NOT EXISTS next_retry_at TIMESTAMPTZ;

ALTER TABLE payments
ADD COLUMN IF NOT EXISTS last_failure_reason VARCHAR(255);

ALTER TABLE payments
ADD COLUMN IF NOT EXISTS retry_exhausted_at TIMESTAMPTZ;


-- 2. Allow failed status in invoices
ALTER TABLE invoices
DROP CONSTRAINT IF EXISTS check_invoice_status;

ALTER TABLE invoices
ADD CONSTRAINT check_invoice_status
CHECK (status IN ('draft', 'paid', 'unpaid', 'void', 'failed'));


-- 3. Payment attempts
CREATE TABLE IF NOT EXISTS payment_attempts (
    id SERIAL PRIMARY KEY,
    payment_id INTEGER NOT NULL REFERENCES payments(id),
    attempt_number INTEGER NOT NULL,
    amount NUMERIC(10,2) NOT NULL,
    status VARCHAR(20) NOT NULL,
    transaction_id VARCHAR(100) UNIQUE NOT NULL,
    failure_reason VARCHAR(255),
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT check_payment_attempt_status
        CHECK (status IN ('success', 'failed')),
    CONSTRAINT check_payment_attempt_number
        CHECK (attempt_number >= 1)
);


-- 4. Refunds
CREATE TABLE IF NOT EXISTS refunds (
    id SERIAL PRIMARY KEY,
    payment_id INTEGER NOT NULL REFERENCES payments(id),
    invoice_id INTEGER NOT NULL REFERENCES invoices(id),
    refund_reference VARCHAR(100) UNIQUE NOT NULL,
    amount NUMERIC(10,2) NOT NULL,
    reason VARCHAR(255),
    status VARCHAR(20) NOT NULL DEFAULT 'processed',
    processed_at TIMESTAMPTZ DEFAULT NOW(),
    created_at TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT check_refund_amount CHECK (amount > 0),
    CONSTRAINT check_refund_status
        CHECK (status IN ('pending', 'processed', 'failed'))
);


-- 5. Webhook events
CREATE TABLE IF NOT EXISTS webhook_events (
    id SERIAL PRIMARY KEY,
    payment_id INTEGER NOT NULL REFERENCES payments(id),
    event_type VARCHAR(50) NOT NULL,
    payload JSON,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    processing_attempts INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    processed_at TIMESTAMPTZ,
    CONSTRAINT check_webhook_event_type
        CHECK (event_type IN (
            'payment_success',
            'payment_failed',
            'payment_refunded'
        )),
    CONSTRAINT check_webhook_event_status
        CHECK (status IN ('pending', 'processed', 'failed'))
);


-- 6. Indexes
CREATE INDEX IF NOT EXISTS idx_payment_attempts_payment_id
ON payment_attempts(payment_id);

CREATE INDEX IF NOT EXISTS idx_refunds_payment_id
ON refunds(payment_id);

CREATE INDEX IF NOT EXISTS idx_webhook_events_payment_id
ON webhook_events(payment_id);

CREATE INDEX IF NOT EXISTS idx_payments_next_retry_at
ON payments(next_retry_at);

COMMIT;
