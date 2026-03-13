import asyncio
import html
import json
import logging
import os
import time
from collections import defaultdict

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
    ReplyKeyboardMarkup,
)
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
PAYMENT_PROVIDER_TOKEN = os.getenv("PAYMENT_PROVIDER_TOKEN", "")
KASPI_PAYMENT_URL = os.getenv("KASPI_PAYMENT_URL", "")
BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")
SUPPORT_CONTACT = os.getenv("SUPPORT_CONTACT", "@sushi_support")
AI_API_URL = os.getenv("AI_API_URL", "https://api.openai.com/v1/chat/completions")
AI_API_KEY = os.getenv("AI_API_KEY", "")
AI_MODEL = os.getenv("AI_MODEL", "gpt-4o-mini")
AI_SYSTEM_PROMPT = os.getenv(
    "AI_SYSTEM_PROMPT",
    (
        "Ты ассистент службы доставки суши в Telegram. Отвечай кратко,"
        " вежливо и по делу на русском языке. Не выдумывай статусы заказов"
        " и цены. Если пользователю нужен текущий статус заказа, направь его"
        " на кнопку 'Мои заказы' или команду /order <номер>."
    ),
)
AI_ONLY_PRIVATE_CHAT = os.getenv("AI_ONLY_PRIVATE_CHAT", "1").strip() in {
    "1",
    "true",
    "yes",
    "on",
}
AI_MAX_INPUT_CHARS = int(os.getenv("AI_MAX_INPUT_CHARS", "500"))
AI_COOLDOWN_SECONDS = int(os.getenv("AI_COOLDOWN_SECONDS", "10"))
AI_MAX_REQUESTS_PER_HOUR = int(os.getenv("AI_MAX_REQUESTS_PER_HOUR", "20"))

MAX_RETRIES = 3
REQUEST_TIMEOUT = 10
STATUS_CHECK_COOLDOWN_SECONDS = 5
AUTO_CHECK_ATTEMPTS = 8
AUTO_CHECK_INTERVAL_SECONDS = 8

if not BOT_TOKEN:
    raise RuntimeError("Set BOT_TOKEN in .env")

bot = Bot(BOT_TOKEN, parse_mode=ParseMode.HTML)
dp = Dispatcher()

user_recent_orders: dict[int, list[str]] = defaultdict(list)
status_check_timestamps: dict[tuple[int, str], float] = {}
active_order_monitors: set[str] = set()
ai_request_timestamps: dict[int, list[float]] = defaultdict(list)


class BackendAPIError(RuntimeError):
    def __init__(self, user_message: str, *, status_code: int | None = None):
        super().__init__(user_message)
        self.user_message = user_message
        self.status_code = status_code


def support_url() -> str | None:
    if not SUPPORT_CONTACT:
        return None
    if SUPPORT_CONTACT.startswith("http://") or SUPPORT_CONTACT.startswith("https://"):
        return SUPPORT_CONTACT
    if SUPPORT_CONTACT.startswith("@") and len(SUPPORT_CONTACT) > 1:
        return f"https://t.me/{SUPPORT_CONTACT[1:]}"
    return None


def status_label(status: str) -> str:
    statuses = {
        "pending": "В ожидании",
        "awaiting_payment": "Ожидает оплату",
        "paid": "Оплачен",
        "preparing": "Готовится",
        "delivered": "Доставлен",
    }
    return statuses.get(status, status)


def main_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text="Мои заказы")]],
        resize_keyboard=True,
    )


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
            [
                InlineKeyboardButton(
                    text="Проверить статус", callback_data=f"status:{order_number}"
                )
            ],
        ]
    )


def order_actions_keyboard(order_number: str) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text="Проверить статус", callback_data=f"status:{order_number}"
            )
        ],
        [
            InlineKeyboardButton(
                text="Оплатить картой", callback_data=f"pay_card:{order_number}"
            ),
            InlineKeyboardButton(
                text="Оплатить через Kaspi", callback_data=f"pay_kaspi:{order_number}"
            ),
        ],
    ]

    operator_url = support_url()
    if operator_url:
        rows.append(
            [InlineKeyboardButton(text="Связаться с оператором", url=operator_url)]
        )

    return InlineKeyboardMarkup(inline_keyboard=rows)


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
    operator_url = support_url()
    if operator_url:
        rows.append(
            [InlineKeyboardButton(text="Связаться с оператором", url=operator_url)]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def remember_order_for_user(user_id: int, order_number: str) -> None:
    current = user_recent_orders[user_id]
    if order_number in current:
        current.remove(order_number)
    current.insert(0, order_number)
    user_recent_orders[user_id] = current[:20]


def format_order(order: dict) -> str:
    lines = [
        f"<b>Номер заказа:</b> {order['order_number']}",
        f"<b>Статус:</b> {status_label(order['status'])}",
        f"<b>Сумма:</b> {order['total_price']} {order['currency']}",
    ]
    if order.get("payment_method"):
        lines.append(f"<b>Оплата:</b> {order['payment_method']}")
    return "\n".join(lines)


def format_order_with_items(order: dict) -> str:
    lines = ["<b>Ваш заказ:</b>"]
    for item in order.get("items", []):
        lines.append(f"- {item['name']} x{item['qty']} = {item['amount']} KZT")
    lines.append(f"\n<b>Итого:</b> {order['total_price']} KZT")
    lines.append(f"<b>Номер заказа:</b> {order['order_number']}")
    lines.append(f"<b>Статус:</b> {status_label(order['status'])}")
    return "\n".join(lines)


def can_check_status(user_id: int, order_number: str) -> tuple[bool, int]:
    key = (user_id, order_number)
    now = time.monotonic()
    previous = status_check_timestamps.get(key, 0.0)
    elapsed = now - previous
    if elapsed < STATUS_CHECK_COOLDOWN_SECONDS:
        return False, int(STATUS_CHECK_COOLDOWN_SECONDS - elapsed) + 1
    status_check_timestamps[key] = now
    return True, 0


def ai_enabled() -> bool:
    return bool(AI_API_KEY and AI_API_URL and AI_MODEL)


def escape_for_html(text: str, limit: int = 3500) -> str:
    return html.escape(text.strip())[:limit]


def is_order_related_text(text: str) -> bool:
    normalized = text.lower()
    triggers = (
        "заказ",
        "оплат",
        "статус",
        "достав",
        "каспи",
        "kaspi",
        "invoice",
        "myorder",
    )
    return any(trigger in normalized for trigger in triggers)


def can_request_ai(user_id: int) -> tuple[bool, str | None]:
    now = time.monotonic()
    timestamps = ai_request_timestamps[user_id]
    hour_ago = now - 3600
    filtered = [value for value in timestamps if value >= hour_ago]
    ai_request_timestamps[user_id] = filtered

    if filtered and now - filtered[-1] < AI_COOLDOWN_SECONDS:
        retry_after = int(AI_COOLDOWN_SECONDS - (now - filtered[-1])) + 1
        return False, f"Подождите {retry_after} сек. между AI-запросами."

    if len(filtered) >= AI_MAX_REQUESTS_PER_HOUR:
        return (
            False,
            "Лимит AI-ответов исчерпан. Попробуйте снова чуть позже.",
        )

    filtered.append(now)
    ai_request_timestamps[user_id] = filtered
    return True, None


async def request_json(
    method: str,
    path: str,
    *,
    json_payload: dict | None = None,
    params: dict | None = None,
) -> dict | list:
    url = f"{BACKEND_URL}{path}"
    timeout = httpx.Timeout(REQUEST_TIMEOUT)

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.request(
                    method, url, json=json_payload, params=params
                )
                response.raise_for_status()
                return response.json()
        except httpx.TimeoutException as exc:
            logger.warning(
                "backend_timeout method=%s path=%s attempt=%s", method, path, attempt
            )
            if attempt == MAX_RETRIES:
                raise BackendAPIError(
                    "Сервер отвечает слишком долго. Попробуйте еще раз."
                ) from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            logger.warning(
                "backend_http_error method=%s path=%s status=%s body=%s",
                method,
                path,
                status,
                exc.response.text[:200],
            )
            if status == 404:
                raise BackendAPIError("Заказ не найден.", status_code=status) from exc
            if status >= 500:
                raise BackendAPIError(
                    "Сервис временно недоступен. Попробуйте чуть позже.",
                    status_code=status,
                ) from exc
            raise BackendAPIError(
                "Не удалось обработать запрос. Проверьте данные и попробуйте снова.",
                status_code=status,
            ) from exc
        except httpx.RequestError as exc:
            logger.warning(
                "backend_request_error method=%s path=%s attempt=%s error=%s",
                method,
                path,
                attempt,
                exc.__class__.__name__,
            )
            if attempt == MAX_RETRIES:
                raise BackendAPIError(
                    "Не удалось связаться с сервером. Попробуйте позже."
                ) from exc

        await asyncio.sleep(0.4 * (2 ** (attempt - 1)))

    raise BackendAPIError("Не удалось обработать запрос.")


async def request_ai_reply(user_text: str) -> str | None:
    if not ai_enabled():
        return None

    timeout = httpx.Timeout(REQUEST_TIMEOUT)
    headers = {
        "Authorization": f"Bearer {AI_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": AI_MODEL,
        "messages": [
            {"role": "system", "content": AI_SYSTEM_PROMPT},
            {"role": "user", "content": user_text},
        ],
        "temperature": 0.5,
        "max_tokens": 250,
    }

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.post(AI_API_URL, headers=headers, json=payload)
                response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]
            if isinstance(content, str) and content.strip():
                return content.strip()
            return None
        except (httpx.RequestError, httpx.HTTPStatusError, KeyError, IndexError) as exc:
            logger.warning(
                "ai_reply_error attempt=%s error=%s",
                attempt,
                exc.__class__.__name__,
            )
            if attempt == MAX_RETRIES:
                return None
            await asyncio.sleep(0.4 * (2 ** (attempt - 1)))

    return None


async def create_order_on_backend(payload: dict, user_id: int) -> dict:
    request_payload = {
        "user_id": user_id,
        "currency": payload.get("currency", "KZT"),
        "items": payload.get("items", []),
        "total_price": int(payload.get("totalPrice", 0)),
    }
    result = await request_json("POST", "/api/orders", json_payload=request_payload)
    if not isinstance(result, dict):
        raise BackendAPIError("Некорректный ответ сервера при создании заказа.")
    return result


async def get_order_from_backend(order_number: str) -> dict:
    result = await request_json("GET", f"/api/orders/{order_number}")
    if not isinstance(result, dict):
        raise BackendAPIError("Некорректный ответ сервера по заказу.")
    return result


async def list_orders_from_backend(user_id: int, limit: int = 5) -> list[dict]:
    result = await request_json(
        "GET", "/api/orders", params={"user_id": user_id, "limit": limit}
    )
    if not isinstance(result, list):
        raise BackendAPIError("Некорректный ответ сервера по списку заказов.")
    return result


async def patch_order_payment(order_number: str, method: str, status: str) -> dict:
    result = await request_json(
        "PATCH",
        f"/api/orders/{order_number}/payment",
        json_payload={"payment_method": method, "status": status},
    )
    if not isinstance(result, dict):
        raise BackendAPIError("Некорректный ответ сервера при обновлении оплаты.")
    return result


async def monitor_order_until_paid(chat_id: int, order_number: str) -> None:
    if order_number in active_order_monitors:
        return

    active_order_monitors.add(order_number)
    try:
        for _ in range(AUTO_CHECK_ATTEMPTS):
            await asyncio.sleep(AUTO_CHECK_INTERVAL_SECONDS)
            try:
                order = await get_order_from_backend(order_number)
            except BackendAPIError:
                continue

            if order.get("status") == "paid":
                await bot.send_message(
                    chat_id,
                    "Оплата подтверждена автоматически.\n"
                    f"<b>Номер заказа:</b> {order_number}\n"
                    "<b>Ожидание:</b> 35-50 минут",
                    reply_markup=order_actions_keyboard(order_number),
                )
                return
    finally:
        active_order_monitors.discard(order_number)


@dp.message(CommandStart())
async def start(message: Message) -> None:
    await message.answer(
        "Привет! Открой Mini App, собери корзину и нажми <b>Оплатить</b>.\n"
        "Я помогу довести оплату до конца без лишних шагов.",
        reply_markup=main_keyboard(),
    )


@dp.message(Command("order"))
async def order_by_number(message: Message) -> None:
    text = (message.text or "").strip()
    parts = text.split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Используйте: <code>/order SUSHI-20260212-1234</code>")
        return

    order_number = parts[1].strip()
    try:
        order = await get_order_from_backend(order_number)
    except BackendAPIError as exc:
        await message.answer(exc.user_message)
        return

    if message.from_user:
        remember_order_for_user(message.from_user.id, order_number)

    await message.answer(
        format_order(order),
        reply_markup=order_actions_keyboard(order_number),
    )


@dp.message(Command("myorders"))
@dp.message(F.text == "Мои заказы")
async def my_orders(message: Message) -> None:
    if not message.from_user:
        await message.answer("Не удалось определить пользователя.")
        return

    user_id = message.from_user.id
    try:
        orders = await list_orders_from_backend(user_id=user_id, limit=5)
    except BackendAPIError as exc:
        await message.answer(exc.user_message)
        return

    if not orders:
        local_orders = user_recent_orders.get(user_id, [])
        if not local_orders:
            await message.answer("У вас пока нет заказов.")
            return
        await message.answer(
            "Последние номера заказов:\n" + "\n".join(local_orders[:5])
        )
        return

    lines = ["<b>Последние заказы:</b>"]
    for order in orders:
        lines.append(
            f"- {order['order_number']}: {status_label(order['status'])}, "
            f"{order['total_price']} {order['currency']}"
        )
    await message.answer("\n".join(lines))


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

    user_id = message.from_user.id if message.from_user else 0
    try:
        created = await create_order_on_backend(payload, user_id)
    except BackendAPIError as exc:
        await message.answer(exc.user_message)
        return

    remember_order_for_user(user_id, created["order_number"])
    logger.info(
        "order_created_via_bot order_number=%s user_id=%s",
        created["order_number"],
        user_id,
    )

    await message.answer(
        format_order_with_items(created)
        + "\n\nВыберите способ оплаты или проверьте статус:",
        reply_markup=payment_keyboard(created["order_number"]),
    )


@dp.callback_query(F.data.startswith("pay_card:"))
async def pay_card(callback: CallbackQuery) -> None:
    order_number = callback.data.split(":", 1)[1]
    try:
        order = await get_order_from_backend(order_number)
    except BackendAPIError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return

    if not PAYMENT_PROVIDER_TOKEN:
        await callback.message.answer(
            "Оплата картой пока не настроена. Используйте Kaspi или обратитесь к оператору.",
            reply_markup=order_actions_keyboard(order_number),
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
        "Оплатите в Kaspi. Я автоматически проверю статус в течение минуты.\n"
        "Если нужно, нажмите 'Проверить статус'.",
        reply_markup=kaspi_keyboard(order_number),
    )
    asyncio.create_task(monitor_order_until_paid(callback.from_user.id, order_number))
    await callback.answer()


@dp.callback_query(F.data.startswith("status:"))
async def check_status(callback: CallbackQuery) -> None:
    order_number = callback.data.split(":", 1)[1]

    allowed, retry_after = can_check_status(callback.from_user.id, order_number)
    if not allowed:
        await callback.answer(
            f"Слишком часто. Попробуйте через {retry_after} сек.", show_alert=True
        )
        return

    try:
        order = await get_order_from_backend(order_number)
    except BackendAPIError as exc:
        await callback.answer(exc.user_message, show_alert=True)
        return

    if order["status"] == "paid":
        await callback.message.answer(
            "Оплата подтверждена.\n"
            f"<b>Номер заказа:</b> {order_number}\n"
            "<b>Ожидание:</b> 35-50 минут",
            reply_markup=order_actions_keyboard(order_number),
        )
        await callback.answer("Успешно", show_alert=True)
        return

    await callback.message.answer(
        f"Статус заказа: <b>{status_label(order['status'])}</b>.\n"
        "Если оплата уже прошла, попробуйте снова через несколько секунд.",
        reply_markup=order_actions_keyboard(order_number),
    )
    await callback.answer()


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
    except BackendAPIError:
        await message.answer(
            "Оплата прошла, но статус в системе не обновился автоматически.\n"
            "Нажмите 'Проверить статус' через несколько секунд.",
            reply_markup=order_actions_keyboard(order_number),
        )
        return

    await message.answer(
        "Оплата картой прошла успешно.\n"
        f"<b>Номер заказа:</b> {order_number}\n"
        "<b>Ожидание:</b> 35-50 минут",
        reply_markup=order_actions_keyboard(order_number),
    )


@dp.message(F.text)
async def ai_fallback_answer(message: Message) -> None:
    text = (message.text or "").strip()
    if not text:
        return

    if text.startswith("/"):
        await message.answer(
            "Команда не распознана. Попробуйте /myorders или /order <номер>."
        )
        return

    if AI_ONLY_PRIVATE_CHAT and message.chat.type != "private":
        return

    if len(text) > AI_MAX_INPUT_CHARS:
        await message.answer(
            f"Сообщение слишком длинное для AI. Максимум: {AI_MAX_INPUT_CHARS} символов."
        )
        return

    if is_order_related_text(text):
        await message.answer(
            "По заказам и оплате используйте кнопку 'Мои заказы' или"
            " команду /order <номер>.",
            reply_markup=main_keyboard(),
        )
        return

    user_id = message.from_user.id if message.from_user else 0
    allowed, reason = can_request_ai(user_id)
    if not allowed:
        await message.answer(reason or "AI временно недоступен.")
        return

    ai_text = await request_ai_reply(text)
    if ai_text:
        await message.answer(escape_for_html(ai_text), reply_markup=main_keyboard())
        return

    await message.answer(
        "Я помогу с заказом и оплатой. Используйте кнопку 'Мои заказы' или"
        " команду /order <номер>.",
        reply_markup=main_keyboard(),
    )


async def main() -> None:
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
