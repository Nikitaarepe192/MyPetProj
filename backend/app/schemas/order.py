from datetime import datetime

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
    status: str
    payment_method: str | None
    currency: str
    total_price: int
    items: list[OrderItem]
    created_at: datetime


class PaymentUpdate(BaseModel):
    payment_method: str
    status: str
    transaction_id: str | None = None
