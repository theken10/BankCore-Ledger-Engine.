# BankCore — Python Ledger-First Banking Engine

An educational banking-backend prototype built with Python and FastAPI. It focuses on reliable money movement and ledger correctness rather than a front-end-only banking mockup.

**Scope:** Demo accounts only. It does not connect to real banks, payment rails, or customer funds. The shared API key is a development control, not customer authentication or production-grade security.

## Technology

Python 3.12+ · FastAPI · Pydantic · SQLAlchemy 2 · PostgreSQL · Alembic · Pytest · Docker Compose · GitHub Actions.

## Engineering capabilities

- **Double-entry postings:** each transfer creates a DEBIT and matching CREDIT ledger entry for the same amount and currency.
- **Atomic workflow:** account balances, transfer record, ledger postings, audit event, and outbox event are committed in one database transaction.
- **Idempotent API:** same key and same payload replays the original result; reusing a key with a different payload returns HTTP 409.
- **Concurrency control:** PostgreSQL account rows are locked in deterministic account-ID order before checking funds and updating balances.
- **Financial controls:** insufficient-funds transfers are rejected without postings; both accounts must be active and use the same currency.
- **Reconciliation:** expected balance is opening balance plus credits minus debits.
- **Operational records:** audit events and pending transactional outbox events are persisted with the transfer.
- **Automated tests:** checks ledger balance, replay behaviour, conflicts, insufficient funds, currency validation and outbox records.

## Architecture

    Client -> FastAPI -> Banking service -> PostgreSQL
                           |-- account locks and validation
                           |-- balance updates
                           |-- transfer + debit/credit ledger rows
                           |-- audit + outbox records

## Run with Docker Compose

Requirements: Docker Engine and Docker Compose.

    cp .env.example .env

Set a new BANKCORE_API_KEY in .env, then run:

    docker compose up --build

API docs: http://localhost:8000/docs
Health: http://localhost:8000/health

Business endpoints require X-API-Key.

## Run locally

Requirements: Python 3.12+ and PostgreSQL.

    python -m venv .venv

Windows PowerShell activation: .venv\Scripts\Activate.ps1
macOS/Linux activation: source .venv/bin/activate

    pip install -e ".[dev]"
    cp .env.example .env
    alembic upgrade head
    uvicorn app.main:app --reload

Run checks:

    pytest
    ruff check app tests migrations

Tests use an isolated in-memory SQLite database. Docker and CI use PostgreSQL.

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /health | Public health check |
| POST | /api/v1/accounts | Open a demo account |
| GET | /api/v1/accounts/{account_id} | Read account and balance |
| GET | /api/v1/accounts/{account_id}/statement | Read recent ledger entries |
| POST | /api/v1/transfers | Post an atomic same-currency transfer |
| GET | /api/v1/transfers/{transfer_id} | Read transfer details |
| POST | /api/v1/admin/accounts/{account_id}/reconciliation | Recompute ledger balance |
| GET | /api/v1/admin/outbox | Inspect pending outbox events |

## Example account creation

    curl -X POST http://localhost:8000/api/v1/accounts \
      -H "X-API-Key: $BANKCORE_API_KEY" \
      -H "Content-Type: application/json" \
      -d '{"owner_reference":"customer-001","display_name":"Main USD","currency_code":"USD","opening_balance":"250.00"}'

## Example transfer

    curl -X POST http://localhost:8000/api/v1/transfers \
      -H "X-API-Key: $BANKCORE_API_KEY" \
      -H "Idempotency-Key: transfer-demo-001" \
      -H "Content-Type: application/json" \
      -d '{"source_account_id":"<source-uuid>","destination_account_id":"<destination-uuid>","amount":"35.50","currency_code":"USD","reference":"demo transfer"}'

This educational prototype does not include customer identity, per-account authorization, OAuth2, mutual TLS, external settlement, FX, fees, holds, reversals, or an outbox broker relay. Add trusted identity, authorization, TLS, secret rotation, rate limiting, monitoring, security review and accounting review before any production deployment.

**Never connect this demo to real bank accounts or production payment rails.**
