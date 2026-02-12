from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.app.api.orders import router as orders_router
from backend.app.api.payments import router as payments_router
from backend.app.api.ws import router as ws_router
from backend.app.core.config import settings
from backend.app.db.postgres import Base, engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(orders_router, prefix="/api")
app.include_router(payments_router, prefix="/api")
app.include_router(ws_router)
