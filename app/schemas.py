from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AccountCreate(BaseModel):
    owner_reference: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=120)
    currency_code: str = Field(pattern=r"^[A-Z]{3}$")
    opening_balance: Decimal = Field(ge=0, max_digits=19, decimal_places=2)

    @field_validator("opening_balance")
    @classmethod
    def validate_scale(cls, value: Decimal) -> Decimal:
        if value.as_tuple().exponent < -2:
            raise ValueError("opening_balance supports at most 2 decimal places")
        return value


class AccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    owner_reference: str
    display_name: str
    currency_code: str
    opening_balance: Decimal
    balance: Decimal
    status: str
    created_at: datetime


class TransferCreate(BaseModel):
    source_account_id: str
    destination_account_id: str
    amount: Decimal = Field(gt=0, max_digits=19, decimal_places=2)
    currency_code: str = Field(pattern=r"^[A-Z]{3}$")
    reference: str | None = Field(default=None, max_length=160)

    @field_validator("amount")
    @classmethod
    def validate_scale(cls, value: Decimal) -> Decimal:
        if value.as_tuple().exponent < -2:
            raise ValueError("amount supports at most 2 decimal places")
        return value


class TransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    source_account_id: str
    destination_account_id: str
    amount: Decimal
    currency_code: str
    reference: str | None
    status: str
    created_at: datetime
    replayed: bool = False


class LedgerEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    transfer_id: str
    account_id: str
    entry_type: str
    amount: Decimal
    currency_code: str
    created_at: datetime


class ReconciliationOut(BaseModel):
    account_id: str
    ledger_balance: Decimal
    stored_balance: Decimal
    matches: bool


class OutboxEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    aggregate_type: str
    aggregate_id: str
    event_type: str
    payload: dict
    status: str
    created_at: datetime
