import json
import logging
from datetime import datetime
from random import randint

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.redis import publish_order_event
from backend.app.models.order import Order
from backend.app.schemas.order import OrderCreate

logger = logging.getLogger(__name__)

STATUS_PENDING = "pending"
STATUS_AWAITING_PAYMENT = "awaiting_payment"
STATUS_PAID = "paid"
PAID_ALIASES = {"paid", "success", "succeeded"}


def make_order_number() -> str:
    return f"SUSHI-{datetime.now().strftime('%Y%m%d')}-{randint(1000, 9999)}"


async def create_order(db: AsyncSession, payload: OrderCreate) -> Order:
    order = Order(
        order_number=make_order_number(),
        user_id=payload.user_id,
        status=STATUS_AWAITING_PAYMENT,
        currency=payload.currency,
        total_price=payload.total_price,
        items_json=json.dumps(
            [item.model_dump() for item in payload.items], ensure_ascii=False
        ),
    )
    db.add(order)
    await db.commit()
    await db.refresh(order)

    logger.info(
        "order_created order_number=%s user_id=%s total_price=%s",
        order.order_number,
        order.user_id,
        order.total_price,
    )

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


async def get_orders_by_user(
    db: AsyncSession, user_id: int, limit: int = 10
) -> list[Order]:
    query = (
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.created_at.desc())
        .limit(limit)
    )
    result = await db.execute(query)
    return list(result.scalars().all())


def normalize_paid_status(status: str) -> str:
    if status.lower() in PAID_ALIASES:
        return STATUS_PAID
    return status.lower()


async def set_order_payment_status(
    db: AsyncSession,
    order: Order,
    payment_method: str,
    status: str,
) -> Order:
    normalized_status = normalize_paid_status(status)

    if order.payment_method == payment_method and order.status == normalized_status:
        logger.info(
            "order_payment_unchanged order_number=%s status=%s payment_method=%s",
            order.order_number,
            order.status,
            order.payment_method,
        )
        return order

    order.payment_method = payment_method
    order.status = normalized_status
    await db.commit()
    await db.refresh(order)

    logger.info(
        "order_payment_updated order_number=%s status=%s payment_method=%s",
        order.order_number,
        order.status,
        order.payment_method,
    )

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
