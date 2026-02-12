import json
import logging
import os
from datetime import datetime
from random import randint
from urllib.parse import urlencode, urlparse, urlunparse, parse_qsl

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
PAYMENT_PROVIDER_TOKEN = os.getenv("PAYMENT_PROVIDER_TOKEN", "")
KASPI_PAYMENT_URL = os.getenv("KASPI_PAYMENT_URL", "")
KASPI_WEBHOOK_SECRET = os.getenv("KASPI_WEBHOOK_SECRET", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "")
WEBHOOK_HOST = os.getenv("WEBHOOK_HOST", "0.0.0.0")
WEBHOOK_PORT = int(os.getenv("WEBHOOK_PORT", "8080"))

if not BOT_TOKEN:
    raise RuntimeError("Set BOT_TOKEN in .env")

bot = Bot(BOT_TOKEN, parse_mode=ParseMode.HTML)
dp = Dispatcher()
orders: dict[str, dict] = {}


def make_order_id() -> str:
    return f"SUSHI-{datetime.now().strftime('%Y%m%d')}-{randint(1000, 9999)}"


def format_order_message(order: dict) -> str:
    lines = ["<b>Ваш заказ:</b>"]
    for item in order["items"]:
        lines.append(f"- {item['name']} x{item['qty']} = {item['amount']} KZT")
    lines.append(f"\n<b>Итого:</b> {order['totalPrice']} KZT")
    return "\n".join(lines)


def payment_keyboard(order_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Оплатить картой", callback_data=f"pay_card:{order_id}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Оплатить через Kaspi", callback_data=f"pay_kaspi:{order_id}"
                )
            ],
        ]
    )


def kaspi_status_keyboard(order_id: str, payment_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Открыть Kaspi", url=payment_url)],
            [
                InlineKeyboardButton(
                    text="Проверить статус", callback_data=f"status_kaspi:{order_id}"
                )
            ],
        ]
    )


def append_query_params(url: str, params: dict[str, str]) -> str:
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query))
    query.update(params)
    return urlunparse(parsed._replace(query=urlencode(query)))


def build_kaspi_payment_url(order: dict) -> str:
    if not KASPI_PAYMENT_URL:
        return ""

    callback_url = ""
    if PUBLIC_BASE_URL:
        callback_url = f"{PUBLIC_BASE_URL.rstrip('/')}/kaspi/webhook"

    payment_url = KASPI_PAYMENT_URL
    payment_url = payment_url.replace("{order_id}", order["orderId"])
    payment_url = payment_url.replace("{amount}", str(order["totalPrice"]))
    payment_url = payment_url.replace("{callback_url}", callback_url)

    if "{order_id}" not in KASPI_PAYMENT_URL and "order_id=" not in KASPI_PAYMENT_URL:
        payment_url = append_query_params(payment_url, {"order_id": order["orderId"]})
    if "{amount}" not in KASPI_PAYMENT_URL and "amount=" not in KASPI_PAYMENT_URL:
        payment_url = append_query_params(
            payment_url, {"amount": str(order["totalPrice"])}
        )
    if (
        callback_url
        and "{callback_url}" not in KASPI_PAYMENT_URL
        and "callback_url=" not in KASPI_PAYMENT_URL
    ):
        payment_url = append_query_params(payment_url, {"callback_url": callback_url})

    return payment_url


def paid_message(order_id: str) -> str:
    return (
        f"Оплата прошла успешно.\n"
        f"<b>Номер заказа:</b> {order_id}\n"
        f"<b>Статус:</b> оплачен\n"
        f"<b>Ожидание:</b> 35-50 минут"
    )


@dp.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer(
        "Привет! Открой Mini App, собери корзину и нажми <b>Оплатить</b>. "
        "После этого я предложу выбрать способ оплаты."
    )


@dp.message(F.web_app_data)
async def on_webapp_data(message: Message) -> None:
    try:
        payload = json.loads(message.web_app_data.data)
    except (json.JSONDecodeError, AttributeError):
        await message.answer("Не удалось прочитать данные заказа. Попробуйте снова.")
        return

    if not payload.get("items"):
        await message.answer("Корзина пустая. Добавьте позиции в Mini App.")
        return

    order_id = make_order_id()
    order = {
        "orderId": order_id,
        "userId": message.from_user.id if message.from_user else 0,
        "items": payload["items"],
        "totalPrice": int(payload.get("totalPrice", 0)),
        "currency": payload.get("currency", "KZT"),
        "status": "pending",
        "createdAt": payload.get("createdAt"),
    }
    orders[order_id] = order

    await message.answer(
        format_order_message(order) + "\n\nВыберите способ оплаты:",
        reply_markup=payment_keyboard(order_id),
    )


@dp.callback_query(F.data.startswith("pay_card:"))
async def pay_card(callback: CallbackQuery) -> None:
    order_id = callback.data.split(":", 1)[1]
    order = orders.get(order_id)
    if not order:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    if not PAYMENT_PROVIDER_TOKEN:
        await callback.message.answer(
            "Оплата картой пока недоступна: не задан PAYMENT_PROVIDER_TOKEN в .env"
        )
        await callback.answer()
        return

    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=f"Оплата заказа {order_id}",
        description="Оплата заказа суши",
        payload=f"order:{order_id}",
        provider_token=PAYMENT_PROVIDER_TOKEN,
        currency="KZT",
        prices=[LabeledPrice(label="Заказ", amount=order["totalPrice"] * 100)],
        need_name=True,
        need_phone_number=True,
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("pay_kaspi:"))
async def pay_kaspi(callback: CallbackQuery) -> None:
    order_id = callback.data.split(":", 1)[1]
    order = orders.get(order_id)
    if not order:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    payment_url = build_kaspi_payment_url(order)
    if not payment_url:
        await callback.message.answer(
            "Kaspi URL не настроен. Укажите KASPI_PAYMENT_URL в .env"
        )
        await callback.answer()
        return

    order["status"] = "awaiting_kaspi"
    await callback.message.answer(
        "Откройте Kaspi и оплатите заказ.\n"
        "После получения webhook бот автоматически подтвердит оплату.",
        reply_markup=kaspi_status_keyboard(order_id, payment_url),
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("status_kaspi:"))
async def status_kaspi(callback: CallbackQuery) -> None:
    order_id = callback.data.split(":", 1)[1]
    order = orders.get(order_id)
    if not order:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    if order.get("status") == "paid":
        await callback.answer("Оплата уже подтверждена", show_alert=True)
    else:
        await callback.answer("Платеж еще не подтвержден", show_alert=True)


@dp.pre_checkout_query()
async def pre_checkout(pre_checkout_q: PreCheckoutQuery) -> None:
    await bot.answer_pre_checkout_query(pre_checkout_q.id, ok=True)


@dp.message(F.successful_payment)
async def successful_payment(message: Message) -> None:
    payload = message.successful_payment.invoice_payload
    if not payload.startswith("order:"):
        await message.answer("Платеж получен.")
        return

    order_id = payload.split(":", 1)[1]
    order = orders.get(order_id)
    if order:
        order["status"] = "paid"

    await message.answer("Оплата картой принята.\n" + paid_message(order_id))


async def kaspi_webhook(request: web.Request) -> web.Response:
    if KASPI_WEBHOOK_SECRET:
        signature = request.headers.get("X-KASPI-SIGNATURE", "")
        if signature != KASPI_WEBHOOK_SECRET:
            return web.json_response(
                {"ok": False, "error": "invalid signature"}, status=401
            )

    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "invalid json"}, status=400)

    order_id = str(data.get("order_id", "")).strip()
    status = str(data.get("status", "")).strip().lower()
    amount = int(data.get("amount", 0)) if str(data.get("amount", "")).isdigit() else 0
    transaction_id = str(data.get("transaction_id", "")).strip()

    if not order_id:
        return web.json_response(
            {"ok": False, "error": "order_id required"}, status=400
        )

    order = orders.get(order_id)
    if not order:
        return web.json_response({"ok": False, "error": "order not found"}, status=404)

    paid_statuses = {"paid", "success", "succeeded"}
    if status not in paid_statuses:
        return web.json_response({"ok": True, "ignored": True, "status": status})

    if amount and amount != order["totalPrice"]:
        return web.json_response({"ok": False, "error": "amount mismatch"}, status=400)

    if order.get("status") == "paid":
        return web.json_response({"ok": True, "already_paid": True})

    order["status"] = "paid"
    order["paidAt"] = datetime.utcnow().isoformat() + "Z"
    order["transactionId"] = transaction_id

    if order.get("userId"):
        await bot.send_message(
            order["userId"], "Оплата через Kaspi принята.\n" + paid_message(order_id)
        )

    return web.json_response({"ok": True, "orderId": order_id})


async def start_webhook_server() -> web.AppRunner:
    app = web.Application()
    app.router.add_post("/kaspi/webhook", kaspi_webhook)

    runner = web.AppRunner(app)
    await runner.setup()

    site = web.TCPSite(runner, WEBHOOK_HOST, WEBHOOK_PORT)
    await site.start()

    logging.info("Kaspi webhook server started on %s:%s", WEBHOOK_HOST, WEBHOOK_PORT)
    return runner


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    runner = await start_webhook_server()
    try:
        await dp.start_polling(bot)
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
