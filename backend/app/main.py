from contextlib import asynccontextmanager
from collections.abc import AsyncGenerator

from fastapi import APIRouter, FastAPI, Response, status

from app.config import get_settings
from app.db import init_db, is_database_connected
from app.routes.actions import router as actions_router
from app.routes.agent import router as agent_router
from app.routes.audit import router as audit_router
from app.routes.demo import router as demo_router
from app.routes.reviews import router as reviews_router


settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    init_db()
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)
api_router = APIRouter()


@api_router.get("/health")
def health(response: Response) -> dict[str, str]:
    database_connected = is_database_connected()
    service_status = "healthy" if database_connected else "unhealthy"

    if not database_connected:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": service_status,
        "service": settings.app_name,
        "environment": settings.environment,
        "database": "connected" if database_connected else "disconnected",
    }


app.include_router(api_router)
app.include_router(actions_router)
app.include_router(agent_router)
app.include_router(audit_router)
app.include_router(demo_router)
app.include_router(reviews_router)
