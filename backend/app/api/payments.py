import hashlib
import hmac
import json
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.db.postgres import get_db
from backend.app.services.order_service import (
    get_order_by_number,
    normalize_paid_status,
    set_order_payment_status,
)

router = APIRouter(prefix="/payments", tags=["payments"])
logger = logging.getLogger(__name__)


class KaspiWebhook(BaseModel):
    order_id: str
    status: str
    amount: int | None = None
    transaction_id: str | None = None


def mask_signature(signature: str | None) -> str:
    if not signature:
        return "none"
    if len(signature) <= 8:
        return "***"
    return f"{signature[:4]}...{signature[-4:]}"


def extract_signature_hash(signature: str) -> str:
    value = signature.strip()
    if value.startswith("sha256="):
        return value.split("=", 1)[1]
    return value


def verify_kaspi_signature(raw_body: bytes, signature: str | None) -> bool:
    if not settings.kaspi_webhook_hmac_secret:
        return True
    if not signature:
        return False

    expected = hmac.new(
        settings.kaspi_webhook_hmac_secret.encode("utf-8"),
        msg=raw_body,
        digestmod=hashlib.sha256,
    ).hexdigest()
    provided = extract_signature_hash(signature)
    return hmac.compare_digest(expected, provided)


@router.post("/kaspi/webhook")
async def kaspi_webhook(
    request: Request,
    payload: KaspiWebhook,
    db: AsyncSession = Depends(get_db),
    x_kaspi_signature: str | None = Header(default=None),
) -> dict:
    raw_body = await request.body()

    if (
        settings.kaspi_webhook_secret
        and x_kaspi_signature != settings.kaspi_webhook_secret
    ):
        logger.warning(
            "kaspi_webhook_rejected reason=legacy_secret signature=%s",
            mask_signature(x_kaspi_signature),
        )
        raise HTTPException(status_code=401, detail="Invalid signature")

    if not verify_kaspi_signature(raw_body=raw_body, signature=x_kaspi_signature):
        logger.warning(
            "kaspi_webhook_rejected reason=hmac signature=%s",
            mask_signature(x_kaspi_signature),
        )
        raise HTTPException(status_code=401, detail="Invalid signature")

    order = await get_order_by_number(db, payload.order_id)
    if not order:
        logger.warning("kaspi_webhook_order_not_found order_id=%s", payload.order_id)
        raise HTTPException(status_code=404, detail="Order not found")

    if payload.amount is not None and payload.amount != order.total_price:
        logger.warning(
            "kaspi_webhook_amount_mismatch order_number=%s expected=%s got=%s",
            order.order_number,
            order.total_price,
            payload.amount,
        )
        raise HTTPException(status_code=400, detail="Amount mismatch")

    normalized_status = normalize_paid_status(payload.status)
    if normalized_status == "paid":
        await set_order_payment_status(
            db, order, payment_method="kaspi", status=normalized_status
        )
        logger.info(
            "kaspi_webhook_paid order_number=%s transaction_id=%s",
            order.order_number,
            payload.transaction_id,
        )
        return {"ok": True, "order_number": order.order_number, "status": "paid"}

    logger.info(
        "kaspi_webhook_ignored order_number=%s status=%s payload=%s",
        order.order_number,
        normalized_status,
        json.dumps(payload.model_dump(), ensure_ascii=False),
    )

    return {"ok": True, "ignored": True, "status": normalized_status}
