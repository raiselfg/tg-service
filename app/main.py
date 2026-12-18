from fastapi import FastAPI

from app.config import get_settings
from app.lifespan import lifespan
from app.api.router import router, webhook_router

settings = get_settings()

is_prod = settings.app_env == "prod"

app = FastAPI(
    lifespan=lifespan,
    docs_url=None if is_prod else "/docs",
    redoc_url=None if is_prod else "/redoc",
    openapi_url=None if is_prod else "/openapi.json"
)

app.include_router(router)
app.include_router(webhook_router)