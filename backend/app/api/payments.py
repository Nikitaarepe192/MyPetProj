from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi import Depends

from backend.app.core.config import settings
from backend.app.db.postgres import get_db
from backend.app.services.order_service import (
    get_order_by_number,
    set_order_payment_status,
)

router = APIRouter(prefix="/payments", tags=["payments"])


class KaspiWebhook(BaseModel):
    order_id: str
    status: str
    amount: int | None = None
    transaction_id: str | None = None


@router.post("/kaspi/webhook")
async def kaspi_webhook(
    payload: KaspiWebhook,
    db: AsyncSession = Depends(get_db),
    x_kaspi_signature: str | None = Header(default=None),
) -> dict:
    if (
        settings.kaspi_webhook_secret
        and x_kaspi_signature != settings.kaspi_webhook_secret
    ):
        raise HTTPException(status_code=401, detail="Invalid signature")

    order = await get_order_by_number(db, payload.order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if payload.amount is not None and payload.amount != order.total_price:
        raise HTTPException(status_code=400, detail="Amount mismatch")

    if payload.status.lower() in {"paid", "success", "succeeded"}:
        await set_order_payment_status(db, order, payment_method="kaspi", status="paid")
        return {"ok": True, "order_number": order.order_number, "status": "paid"}

    return {"ok": True, "ignored": True, "status": payload.status}
