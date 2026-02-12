import json
from datetime import datetime
from random import randint

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.redis import publish_order_event
from backend.app.models.order import Order
from backend.app.schemas.order import OrderCreate


def make_order_number() -> str:
    return f"SUSHI-{datetime.now().strftime('%Y%m%d')}-{randint(1000, 9999)}"


async def create_order(db: AsyncSession, payload: OrderCreate) -> Order:
    order = Order(
        order_number=make_order_number(),
        user_id=payload.user_id,
        status="pending",
        currency=payload.currency,
        total_price=payload.total_price,
        items_json=json.dumps(
            [item.model_dump() for item in payload.items], ensure_ascii=False
        ),
    )
    db.add(order)
    await db.commit()
    await db.refresh(order)

    await publish_order_event(
        json.dumps(
            {
                "event": "order_created",
                "order_number": order.order_number,
                "status": order.status,
                "total_price": order.total_price,
            },
            ensure_ascii=False,
        )
    )
    return order


async def get_order_by_number(db: AsyncSession, order_number: str) -> Order | None:
    result = await db.execute(select(Order).where(Order.order_number == order_number))
    return result.scalar_one_or_none()


async def set_order_payment_status(
    db: AsyncSession,
    order: Order,
    payment_method: str,
    status: str,
) -> Order:
    order.payment_method = payment_method
    order.status = status
    await db.commit()
    await db.refresh(order)

    await publish_order_event(
        json.dumps(
            {
                "event": "order_updated",
                "order_number": order.order_number,
                "status": order.status,
                "payment_method": order.payment_method,
            },
            ensure_ascii=False,
        )
    )
    return order
