from fastapi import Depends, FastAPI, Header
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas import (
    AccountCreate,
    AccountOut,
    LedgerEntryOut,
    OutboxEventOut,
    ReconciliationOut,
    TransferCreate,
    TransferOut,
)
from app.security import require_api_key
from app.services import (
    DomainError,
    create_account,
    get_account,
    get_statement,
    get_transfer,
    list_pending_outbox,
    post_transfer,
    reconcile_account,
)

app = FastAPI(
    title="BankCore Ledger Engine",
    version="1.0.0",
    description="A Python API prototype for ledger-first banking transaction processing.",
)


@app.exception_handler(DomainError)
def handle_domain_error(_request, exc: DomainError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/health", tags=["Operations"])
def health():
    return {"status": "ok", "service": "bankcore-ledger-engine"}


@app.post("/api/v1/accounts", response_model=AccountOut, status_code=201,
          dependencies=[Depends(require_api_key)], tags=["Accounts"])
def open_account(data: AccountCreate, db: Session = Depends(get_db)):
    return create_account(db, data)


@app.get("/api/v1/accounts/{account_id}", response_model=AccountOut,
         dependencies=[Depends(require_api_key)], tags=["Accounts"])
def read_account(account_id: str, db: Session = Depends(get_db)):
    return get_account(db, account_id)


@app.get("/api/v1/accounts/{account_id}/statement", response_model=list[LedgerEntryOut],
         dependencies=[Depends(require_api_key)], tags=["Accounts"])
def account_statement(account_id: str, db: Session = Depends(get_db)):
    return get_statement(db, account_id)


@app.post("/api/v1/transfers", response_model=TransferOut,
          dependencies=[Depends(require_api_key)], tags=["Transfers"])
def create_transfer(data: TransferCreate, idempotency_key: str = Header(alias="Idempotency-Key"),
                    db: Session = Depends(get_db)):
    transfer, replayed = post_transfer(db, data, idempotency_key)
    return TransferOut.model_validate(transfer).model_copy(update={"replayed": replayed})


@app.get("/api/v1/transfers/{transfer_id}", response_model=TransferOut,
         dependencies=[Depends(require_api_key)], tags=["Transfers"])
def read_transfer(transfer_id: str, db: Session = Depends(get_db)):
    return get_transfer(db, transfer_id)


@app.post("/api/v1/admin/accounts/{account_id}/reconciliation",
          response_model=ReconciliationOut, dependencies=[Depends(require_api_key)],
          tags=["Operations"])
def reconcile(account_id: str, db: Session = Depends(get_db)):
    return reconcile_account(db, account_id)


@app.get("/api/v1/admin/outbox", response_model=list[OutboxEventOut],
         dependencies=[Depends(require_api_key)], tags=["Operations"])
def pending_outbox(db: Session = Depends(get_db)):
    return list_pending_outbox(db)
