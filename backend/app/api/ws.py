import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.app.db.redis import redis_client

router = APIRouter(tags=["ws"])


@router.websocket("/ws/orders")
async def orders_ws(websocket: WebSocket) -> None:
    await websocket.accept()
    pubsub = redis_client.pubsub()
    await pubsub.subscribe("orders")

    try:
        while True:
            message = await pubsub.get_message(
                ignore_subscribe_messages=True, timeout=1.0
            )
            if message and message.get("data"):
                await websocket.send_text(message["data"])
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        await pubsub.unsubscribe("orders")
        await pubsub.close()
