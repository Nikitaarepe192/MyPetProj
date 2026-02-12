import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.postgres import get_db
from backend.app.schemas.order import OrderCreate, OrderResponse, PaymentUpdate
from backend.app.services.order_service import (
    create_order,
    get_order_by_number,
    set_order_payment_status,
)

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("", response_model=OrderResponse)
async def create_order_endpoint(
    payload: OrderCreate, db: AsyncSession = Depends(get_db)
) -> OrderResponse:
    order = await create_order(db, payload)
    return OrderResponse(
        order_number=order.order_number,
        user_id=order.user_id,
        status=order.status,
        payment_method=order.payment_method,
        currency=order.currency,
        total_price=order.total_price,
        items=json.loads(order.items_json),
        created_at=order.created_at,
    )


@router.get("/{order_number}", response_model=OrderResponse)
async def get_order_endpoint(
    order_number: str, db: AsyncSession = Depends(get_db)
) -> OrderResponse:
    order = await get_order_by_number(db, order_number)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    return OrderResponse(
        order_number=order.order_number,
        user_id=order.user_id,
        status=order.status,
        payment_method=order.payment_method,
        currency=order.currency,
        total_price=order.total_price,
        items=json.loads(order.items_json),
        created_at=order.created_at,
    )


@router.patch("/{order_number}/payment", response_model=OrderResponse)
async def update_payment_endpoint(
    order_number: str,
    payload: PaymentUpdate,
    db: AsyncSession = Depends(get_db),
) -> OrderResponse:
    order = await get_order_by_number(db, order_number)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    updated = await set_order_payment_status(
        db, order, payload.payment_method, payload.status
    )
    return OrderResponse(
        order_number=updated.order_number,
        user_id=updated.user_id,
        status=updated.status,
        payment_method=updated.payment_method,
        currency=updated.currency,
        total_price=updated.total_price,
        items=json.loads(updated.items_json),
        created_at=updated.created_at,
    )
