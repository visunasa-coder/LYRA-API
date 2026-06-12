import uvicorn

from lyra_api.config import get_settings


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "lyra_api.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.environment == "development",
    )

