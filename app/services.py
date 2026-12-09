import hashlib
import json
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Account, AuditEvent, LedgerEntry, OutboxEvent, Transfer, new_id


class DomainError(Exception):
    def __init__(self, status_code: int, detail: str):
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _fingerprint(source_id: str, destination_id: str, amount: Decimal,
                 currency_code: str, reference: str | None) -> str:
    payload = {
        "source": source_id, "destination": destination_id,
        "amount": format(amount, "f"), "currency": currency_code, "reference": reference,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def create_account(db: Session, data) -> Account:
    account_id = new_id()
    account = Account(
        id=account_id, owner_reference=data.owner_reference, display_name=data.display_name,
        currency_code=data.currency_code, opening_balance=data.opening_balance,
        balance=data.opening_balance, status="ACTIVE",
    )
    db.add(account)
    db.add(AuditEvent(
        event_type="ACCOUNT_CREATED", entity_type="ACCOUNT", entity_id=account_id,
        details={"currency_code": data.currency_code, "opening_balance": str(data.opening_balance)},
    ))
    db.commit()
    db.refresh(account)
    return account


def post_transfer(db: Session, data, idempotency_key: str) -> tuple[Transfer, bool]:
    if not idempotency_key or len(idempotency_key) > 120:
        raise DomainError(422, "Idempotency-Key must contain 1 to 120 characters")
    if data.source_account_id == data.destination_account_id:
        raise DomainError(422, "Source and destination accounts must be different")

    fingerprint = _fingerprint(data.source_account_id, data.destination_account_id,
                               data.amount, data.currency_code, data.reference)
    existing = db.scalar(select(Transfer).where(Transfer.idempotency_key == idempotency_key))
    if existing:
        if existing.payload_hash != fingerprint:
            raise DomainError(409, "Idempotency-Key was already used with a different payload")
        return existing, True

    account_ids = sorted([data.source_account_id, data.destination_account_id])
    locked = db.scalars(
        select(Account).where(Account.id.in_(account_ids)).order_by(Account.id).with_for_update()
    ).all()
    accounts = {account.id: account for account in locked}
    if len(accounts) != 2:
        raise DomainError(404, "Source or destination account was not found")

    source, destination = accounts[data.source_account_id], accounts[data.destination_account_id]
    if source.status != "ACTIVE" or destination.status != "ACTIVE":
        raise DomainError(409, "Both accounts must be active")
    if source.currency_code != destination.currency_code:
        raise DomainError(422, "Transfers between different account currencies are not supported")
    if data.currency_code != source.currency_code:
        raise DomainError(422, "Request currency must match both account currencies")
    if source.balance < data.amount:
        raise DomainError(409, "Insufficient funds")

    transfer = Transfer(
        source_account_id=source.id, destination_account_id=destination.id,
        amount=data.amount, currency_code=data.currency_code, reference=data.reference,
        idempotency_key=idempotency_key, payload_hash=fingerprint, status="POSTED",
    )
    db.add(transfer)
    source.balance -= data.amount
    destination.balance += data.amount
    db.flush()

    db.add_all([
        LedgerEntry(transfer_id=transfer.id, account_id=source.id, entry_type="DEBIT",
                    amount=data.amount, currency_code=data.currency_code),
        LedgerEntry(transfer_id=transfer.id, account_id=destination.id, entry_type="CREDIT",
                    amount=data.amount, currency_code=data.currency_code),
        AuditEvent(
            event_type="TRANSFER_POSTED", entity_type="TRANSFER", entity_id=transfer.id,
            details={"source_account_id": source.id, "destination_account_id": destination.id,
                     "amount": str(data.amount), "currency_code": data.currency_code},
        ),
        OutboxEvent(
            aggregate_type="TRANSFER", aggregate_id=transfer.id, event_type="TRANSFER_POSTED",
            payload={"transfer_id": transfer.id, "amount": str(data.amount),
                     "currency_code": data.currency_code}, status="PENDING",
        ),
    ])
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raced = db.scalar(select(Transfer).where(Transfer.idempotency_key == idempotency_key))
        if raced and raced.payload_hash == fingerprint:
            return raced, True
        if raced:
            raise DomainError(409, "Idempotency-Key was already used with a different payload")
        raise
    db.refresh(transfer)
    return transfer, False


def get_account(db: Session, account_id: str) -> Account:
    account = db.get(Account, account_id)
    if not account:
        raise DomainError(404, "Account was not found")
    return account


def get_transfer(db: Session, transfer_id: str) -> Transfer:
    transfer = db.get(Transfer, transfer_id)
    if not transfer:
        raise DomainError(404, "Transfer was not found")
    return transfer


def get_statement(db: Session, account_id: str) -> list[LedgerEntry]:
    get_account(db, account_id)
    return list(db.scalars(
        select(LedgerEntry).where(LedgerEntry.account_id == account_id)
        .order_by(LedgerEntry.created_at.desc(), LedgerEntry.id.desc()).limit(100)
    ).all())


def reconcile_account(db: Session, account_id: str) -> dict:
    account = get_account(db, account_id)
    entries = db.scalars(select(LedgerEntry).where(LedgerEntry.account_id == account_id)).all()
    ledger_balance = account.opening_balance
    for entry in entries:
        ledger_balance += entry.amount if entry.entry_type == "CREDIT" else -entry.amount
    return {"account_id": account.id, "ledger_balance": ledger_balance,
            "stored_balance": account.balance, "matches": ledger_balance == account.balance}


def list_pending_outbox(db: Session) -> list[OutboxEvent]:
    return list(db.scalars(
        select(OutboxEvent).where(OutboxEvent.status == "PENDING")
        .order_by(OutboxEvent.created_at.asc()).limit(100)
    ).all())
