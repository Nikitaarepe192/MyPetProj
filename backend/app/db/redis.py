import redis.asyncio as redis

from backend.app.core.config import settings


redis_client = redis.from_url(settings.redis_url, decode_responses=True)


async def publish_order_event(payload: str) -> None:
    await redis_client.publish("orders", payload)
