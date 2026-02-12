# Sushi Telegram Mini App + Bot

## Что реализовано
- Mini App (HTML/CSS/JS) с меню, корзиной и отправкой заказа в бота.
- Бот на Python (`aiogram`) принимает заказ из Mini App.
- В боте есть выбор способа оплаты:
  - Оплата картой через Telegram Payments.
  - Оплата через Kaspi по ссылке + автоподтверждение через webhook/API.
- После успешной оплаты пользователь получает номер заказа и время ожидания.

## Запуск бота
```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python bot.py
```

## Настройка
1. `BOT_TOKEN` - токен бота от BotFather.
2. `PAYMENT_PROVIDER_TOKEN` - токен платежного провайдера Telegram (для карт).
3. `KASPI_PAYMENT_URL` - ссылка на Kaspi/платежный шлюз.
   Поддерживает плейсхолдеры: `{order_id}`, `{amount}`, `{callback_url}`.
4. `KASPI_WEBHOOK_SECRET` - секрет для проверки webhook запроса.
5. `PUBLIC_BASE_URL` - публичный HTTPS URL вашего сервера (например, через VPS/ngrok).
6. `WEBHOOK_HOST` и `WEBHOOK_PORT` - адрес локального webhook-сервера.

## Поток оплаты
1. Пользователь собирает корзину в Mini App и нажимает `Оплатить`.
2. Mini App отправляет заказ в бот через `Telegram.WebApp.sendData`.
3. Бот показывает кнопки выбора оплаты: `Карта` или `Kaspi`.
4. Для Kaspi пользователь открывает платежную ссылку, а бот ждет webhook от провайдера.
5. После webhook со статусом `paid/success/succeeded` бот автоматически меняет статус заказа.
6. После успешной оплаты бот отправляет:
   - уникальный номер заказа,
   - подтверждение оплаты,
   - примерное время ожидания (35-50 минут).

## Важно
- Для production храните заказы в БД, а не в памяти процесса.
- Webhook endpoint в этом проекте: `POST /kaspi/webhook`.
- Рекомендуемый заголовок подписи: `X-KASPI-SIGNATURE: <KASPI_WEBHOOK_SECRET>`.
