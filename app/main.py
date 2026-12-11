from fastapi import FastAPI

from app.lifespan import lifespan
from app.api.router import router

app = FastAPI(lifespan=lifespan)
app.include_router(router)