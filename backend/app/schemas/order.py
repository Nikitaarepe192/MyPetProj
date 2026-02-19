from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class OrderItem(BaseModel):
    id: int
    name: str
    qty: int = Field(ge=1)
    price: int = Field(ge=0)
    amount: int = Field(ge=0)


class OrderCreate(BaseModel):
    user_id: int
    currency: str = "KZT"
    items: list[OrderItem]
    total_price: int = Field(ge=0)


class OrderResponse(BaseModel):
    order_number: str
    user_id: int
    status: Literal["pending", "awaiting_payment", "paid", "preparing", "delivered"]
    payment_method: Literal["card", "kaspi"] | None
    currency: str
    total_price: int
    items: list[OrderItem]
    created_at: datetime


class PaymentUpdate(BaseModel):
    payment_method: Literal["card", "kaspi"]
    status: Literal["paid", "success", "succeeded", "awaiting_payment", "pending"]
    transaction_id: str | None = None
