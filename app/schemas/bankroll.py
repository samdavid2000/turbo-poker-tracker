from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class BankrollRead(BaseModel):
    id: int
    user_id: int
    current_amount: Decimal
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BankrollUpdate(BaseModel):
    current_amount: Decimal


class BankrollAdjustCreate(BaseModel):
    amount: Decimal = Field(
        ge=Decimal("-1000000"),
        le=Decimal("1000000"),
    )
    note: str | None = Field(default=None, max_length=500)


class BankrollAdjustmentRead(BaseModel):
    id: int
    user_id: int
    amount: Decimal
    note: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
