# Sushi Platform

Обновленная структура проекта под стек:

- Bot: `aiogram` (`bot/`)
- Backend API: `FastAPI` (`backend/`)
- Admin panel: `React + Ant Design` (+ базовый `AdminJS` entrypoint) (`admin-panel/`)
- DB: `PostgreSQL`
- Realtime: `Redis + WebSocket`

## Структура

```text
Project/
  backend/
    app/
      api/
      core/
      db/
      models/
      schemas/
      services/
      main.py
    requirements.txt
  bot/
    main.py
    requirements.txt
  admin-panel/
    src/
    adminjs-server.js
    package.json
  index.html
  app.js
  styles.css
  .env.example
  requirements.txt
```

## Быстрый запуск инфраструктуры

1. Установи PostgreSQL и Redis локально.
2. Создай `.env` из примера:

```bash
copy .env.example .env
```

3. Python зависимости:

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

4. Запуск backend:

```bash
uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

5. Запуск bot:

```bash
python bot/main.py
```

6. Запуск admin panel:

```bash
cd admin-panel
npm install
npm run dev
```

## Основные API

- `GET /health`
- `POST /api/orders`
- `GET /api/orders?user_id={telegram_user_id}&limit=10`
- `GET /api/orders/{order_number}`
- `PATCH /api/orders/{order_number}/payment`
- `POST /api/payments/kaspi/webhook`
- `GET /api/metrics/summary`
- `WS /ws/orders`

## Поток оплаты

1. Mini App отправляет корзину в бота.
2. Бот создает заказ через backend (`POST /api/orders`).
3. Пользователь выбирает оплату: карта или Kaspi.
4. Для карты: Telegram invoice -> бот ставит `paid` через backend.
5. Для Kaspi: платежный шлюз вызывает backend webhook -> backend ставит `paid`.
6. Пользователь получает номер заказа и время ожидания.

## Admin panel

- Реализован интерфейс заказов на `React + Ant Design`.
- Подписка на события заказов через `Redis + WebSocket`.
- Есть заготовка `admin-panel/adminjs-server.js` под подключение AdminJS к Node серверу.

## Важно для production

- Добавить миграции (`alembic`).
- Добавить JWT/RBAC для admin и служебных API.
- Проверять подпись webhook Kaspi через HMAC, не только по статичному секрету.
- Вынести настройки в Docker/Kubernetes и секрет-хранилище.
