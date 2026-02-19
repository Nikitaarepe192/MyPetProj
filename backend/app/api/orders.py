import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.postgres import get_db
from backend.app.models.order import Order
from backend.app.schemas.order import OrderCreate, OrderResponse, PaymentUpdate
from backend.app.services.order_service import (
    create_order,
    get_order_by_number,
    get_orders_by_user,
    set_order_payment_status,
)

router = APIRouter(prefix="/orders", tags=["orders"])


def to_order_response(order: Order) -> OrderResponse:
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


@router.post("", response_model=OrderResponse)
async def create_order_endpoint(
    payload: OrderCreate, db: AsyncSession = Depends(get_db)
) -> OrderResponse:
    order = await create_order(db, payload)
    return to_order_response(order)


@router.get("", response_model=list[OrderResponse])
async def list_orders_endpoint(
    user_id: int = Query(..., ge=1),
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> list[OrderResponse]:
    orders = await get_orders_by_user(db, user_id=user_id, limit=limit)
    return [to_order_response(order) for order in orders]


@router.get("/{order_number}", response_model=OrderResponse)
async def get_order_endpoint(
    order_number: str, db: AsyncSession = Depends(get_db)
) -> OrderResponse:
    order = await get_order_by_number(db, order_number)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    return to_order_response(order)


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
    return to_order_response(updated)
