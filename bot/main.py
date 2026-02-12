import json
import os

import httpx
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
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

if not BOT_TOKEN:
    raise RuntimeError("Set BOT_TOKEN in .env")

bot = Bot(BOT_TOKEN, parse_mode=ParseMode.HTML)
dp = Dispatcher()


def payment_keyboard(order_number: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Оплатить картой", callback_data=f"pay_card:{order_number}"
                )
            ],
            [
                InlineKeyboardButton(
                    text="Оплатить через Kaspi",
                    callback_data=f"pay_kaspi:{order_number}",
                )
            ],
        ]
    )


def kaspi_keyboard(order_number: str) -> InlineKeyboardMarkup:
    url = f"{KASPI_PAYMENT_URL}?order_id={order_number}" if KASPI_PAYMENT_URL else ""
    rows = []
    if url:
        rows.append([InlineKeyboardButton(text="Открыть Kaspi", url=url)])
    rows.append(
        [
            InlineKeyboardButton(
                text="Проверить статус", callback_data=f"status:{order_number}"
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def create_order_on_backend(payload: dict, user_id: int) -> dict:
    request_payload = {
        "user_id": user_id,
        "currency": payload.get("currency", "KZT"),
        "items": payload.get("items", []),
        "total_price": int(payload.get("totalPrice", 0)),
    }
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.post(f"{BACKEND_URL}/api/orders", json=request_payload)
        response.raise_for_status()
        return response.json()


async def get_order_from_backend(order_number: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(f"{BACKEND_URL}/api/orders/{order_number}")
        response.raise_for_status()
        return response.json()


async def patch_order_payment(order_number: str, method: str, status: str) -> dict:
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.patch(
            f"{BACKEND_URL}/api/orders/{order_number}/payment",
            json={"payment_method": method, "status": status},
        )
        response.raise_for_status()
        return response.json()


@dp.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer(
        "Привет! Открой Mini App, собери корзину и нажми <b>Оплатить</b>. "
        "Дальше я предложу метод оплаты."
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

    try:
        created = await create_order_on_backend(
            payload, message.from_user.id if message.from_user else 0
        )
    except httpx.HTTPError:
        await message.answer("Ошибка backend при создании заказа. Повторите позже.")
        return

    lines = ["<b>Ваш заказ:</b>"]
    for item in created["items"]:
        lines.append(f"- {item['name']} x{item['qty']} = {item['amount']} KZT")
    lines.append(f"\n<b>Итого:</b> {created['total_price']} KZT")
    lines.append(f"<b>Номер заказа:</b> {created['order_number']}")

    await message.answer(
        "\n".join(lines) + "\n\nВыберите способ оплаты:",
        reply_markup=payment_keyboard(created["order_number"]),
    )


@dp.callback_query(F.data.startswith("pay_card:"))
async def pay_card(callback: CallbackQuery) -> None:
    order_number = callback.data.split(":", 1)[1]
    try:
        order = await get_order_from_backend(order_number)
    except httpx.HTTPError:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    if not PAYMENT_PROVIDER_TOKEN:
        await callback.message.answer(
            "Оплата картой не настроена (PAYMENT_PROVIDER_TOKEN)."
        )
        await callback.answer()
        return

    await bot.send_invoice(
        chat_id=callback.from_user.id,
        title=f"Оплата заказа {order_number}",
        description="Оплата заказа суши",
        payload=f"order:{order_number}",
        provider_token=PAYMENT_PROVIDER_TOKEN,
        currency=order["currency"],
        prices=[LabeledPrice(label="Заказ", amount=order["total_price"] * 100)],
        need_name=True,
        need_phone_number=True,
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("pay_kaspi:"))
async def pay_kaspi(callback: CallbackQuery) -> None:
    order_number = callback.data.split(":", 1)[1]
    await callback.message.answer(
        "Оплатите в Kaspi и нажмите 'Проверить статус'.",
        reply_markup=kaspi_keyboard(order_number),
    )
    await callback.answer()


@dp.callback_query(F.data.startswith("status:"))
async def check_status(callback: CallbackQuery) -> None:
    order_number = callback.data.split(":", 1)[1]
    try:
        order = await get_order_from_backend(order_number)
    except httpx.HTTPError:
        await callback.answer("Заказ не найден", show_alert=True)
        return

    if order["status"] == "paid":
        await callback.message.answer(
            f"Оплата подтверждена.\n"
            f"<b>Номер заказа:</b> {order_number}\n"
            f"<b>Ожидание:</b> 35-50 минут"
        )
        await callback.answer("Успешно", show_alert=True)
        return

    await callback.answer("Оплата еще не подтверждена", show_alert=True)


@dp.pre_checkout_query()
async def pre_checkout(pre_checkout_q: PreCheckoutQuery) -> None:
    await bot.answer_pre_checkout_query(pre_checkout_q.id, ok=True)


@dp.message(F.successful_payment)
async def successful_payment(message: Message) -> None:
    payload = message.successful_payment.invoice_payload
    if not payload.startswith("order:"):
        await message.answer("Платеж получен.")
        return

    order_number = payload.split(":", 1)[1]
    try:
        await patch_order_payment(order_number, method="card", status="paid")
    except httpx.HTTPError:
        await message.answer(
            "Оплата прошла, но статус в системе не обновился автоматически."
        )
        return

    await message.answer(
        f"Оплата картой прошла успешно.\n"
        f"<b>Номер заказа:</b> {order_number}\n"
        f"<b>Ожидание:</b> 35-50 минут"
    )


async def main() -> None:
    await dp.start_polling(bot)


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
