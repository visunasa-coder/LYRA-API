from fastapi import APIRouter, Request, Response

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


@router.get("", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    return HealthResponse(
        status="ok" if request.app.state.database.ping() else "degraded",
        version=__version__,
    )


@router.get("/metrics")
async def metrics(request: Request) -> Response:
    metrics = request.app.state.metrics.render_prometheus()
    return Response(content=metrics, media_type="text/plain; version=0.0.4")
