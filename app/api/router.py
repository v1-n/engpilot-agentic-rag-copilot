from fastapi import APIRouter
from app.api.endpoints import health,chat,metrics,ingest

api_router = APIRouter()


#public api
api_router.include_router(health.router, tags=["health"])

api_router.include_router(chat.router, tags=["chat"])

api_router.include_router(metrics.router,tags=["metrics"])
api_router.include_router(ingest.router,tags=["ingest"])