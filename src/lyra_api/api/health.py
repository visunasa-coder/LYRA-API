from fastapi import APIRouter, Request

from lyra_api import __version__
from lyra_api.schemas import HealthResponse


router = APIRouter(prefix="/health", tags=["health"])


@router.get("/live", response_model=HealthResponse)
async def live() -> HealthResponse:
    return HealthResponse(status="ok", version=__version__)


@router.get("/ready", response_model=HealthResponse)
async def ready(request: Request) -> HealthResponse:
    status = "ready" if request.app.state.database.ping() else "unavailable"
    return HealthResponse(status=status, version=__version__)

