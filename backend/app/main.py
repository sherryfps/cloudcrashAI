"""CloudPilot AI API."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.config import api_cors_origins
from app.database import init_db
from app.services.sessions import manager


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield
    manager.shutdown()


app = FastAPI(title="CloudPilot AI", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=api_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router, prefix="/api")
