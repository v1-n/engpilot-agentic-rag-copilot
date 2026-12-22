from fastapi import APIRouter
from app.api.endpoints import health,chat

api_router = APIRouter()


#public api
api_router.include_router(health.router, tags=["health"])

api_router.include_router(chat.router, tags=["chat"])