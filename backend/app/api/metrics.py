from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.db.postgres import get_db
from backend.app.models.order import Order

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get("/summary")
async def metrics_summary(db: AsyncSession = Depends(get_db)) -> dict:
    result = await db.execute(select(Order))
    orders = list(result.scalars().all())

    total = len(orders)
    paid = [order for order in orders if order.status == "paid"]
    awaiting_payment = [order for order in orders if order.status == "awaiting_payment"]

    avg_payment_confirmation_seconds = 0
    if paid:
        durations = [
            (order.updated_at - order.created_at).total_seconds()
            for order in paid
            if order.updated_at and order.created_at
        ]
        if durations:
            avg_payment_confirmation_seconds = int(sum(durations) / len(durations))

    conversion_rate = 0.0
    if total > 0:
        conversion_rate = round((len(paid) / total) * 100, 2)

    return {
        "orders_total": total,
        "orders_paid": len(paid),
        "orders_awaiting_payment": len(awaiting_payment),
        "payment_conversion_rate_percent": conversion_rate,
        "avg_payment_confirmation_seconds": avg_payment_confirmation_seconds,
    }
