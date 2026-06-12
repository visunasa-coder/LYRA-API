from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from lyra_api import __version__
from lyra_api.api import (
    admin,
    audio,
    audit,
    automations,
    chat,
    health,
    knowledge,
    memories,
    messages,
    models,
    realtime,
    translate,
)
from lyra_api.config import Settings, get_settings
from lyra_api.database import Database
from lyra_api.policy import PolicyEngine
from lyra_api.providers.registry import ProviderRegistry
from lyra_api.security import APIKeyService, RateLimiter
from lyra_api.secret_store import SecretStore
from lyra_api.services.audit import AuditService
from lyra_api.services.chat import ChatService
from lyra_api.services.knowledge import KnowledgeService
from lyra_api.services.realtime import GeminiRealtimeService
from lyra_api.services.voice import VoiceService
from lyra_api.services.whatsapp import WhatsAppService


def create_app(
    settings: Settings | None = None,
    *,
    voice_service: VoiceService | None = None,
    whatsapp_service: WhatsAppService | None = None,
) -> FastAPI:
    active_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        active_settings.validate_runtime()
        database = Database(active_settings.database_path)
        database.initialize()
        gemini_secret_store = SecretStore(
            active_settings.gemini_secret_path,
            "LYRA Gemini provider API key",
            environment_variable="GEMINI_API_KEY",
        )
        providers = ProviderRegistry(active_settings, gemini_secret_store)
        policy = PolicyEngine()
        knowledge_service = KnowledgeService(database)

        app.state.settings = active_settings
        app.state.database = database
        app.state.providers = providers
        app.state.policy = policy
        app.state.knowledge = knowledge_service
        app.state.realtime = GeminiRealtimeService(
            gemini_secret_store,
            active_settings.gemini_live_model,
        )
        app.state.voice = voice_service or VoiceService(active_settings)
        app.state.whatsapp = whatsapp_service or WhatsAppService(
            access_token=(
                active_settings.whatsapp_access_token.get_secret_value()
                if active_settings.whatsapp_access_token
                else None
            ),
            phone_number_id=active_settings.whatsapp_phone_number_id,
            graph_version=active_settings.whatsapp_graph_version,
            verify_token=(
                active_settings.whatsapp_verify_token.get_secret_value()
                if active_settings.whatsapp_verify_token
                else None
            ),
            app_secret=(
                active_settings.whatsapp_app_secret.get_secret_value()
                if active_settings.whatsapp_app_secret
                else None
            ),
        )
        app.state.whatsapp_tenant_id = database.get_or_create_tenant(
            active_settings.whatsapp_tenant_name
        )
        app.state.api_keys = APIKeyService(database, active_settings)
        app.state.rate_limiter = RateLimiter(
            active_settings.rate_limit_per_minute
        )
        app.state.audit = AuditService(database)
        app.state.chat = ChatService(
            providers=providers,
            policy=policy,
            knowledge=knowledge_service,
            max_knowledge_results=active_settings.max_knowledge_results,
        )
        yield
        await providers.close()
        await app.state.realtime.close()
        await app.state.voice.close()
        await app.state.whatsapp.close()

    app = FastAPI(
        title=active_settings.app_name,
        version=__version__,
        description=(
            "Provider-independent AI, knowledge, and human-approved automation API."
        ),
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.allowed_origins,
        allow_origin_regex=r"https://.*\.vercel\.app",
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=[
            "Content-Type",
            "X-LYRA-API-Key",
            "X-LYRA-Bootstrap-Token",
            "X-Request-ID",
        ],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = request_id[:128]
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(health.router)
    app.include_router(admin.router)
    app.include_router(models.router)
    app.include_router(chat.router)
    app.include_router(knowledge.router)
    app.include_router(memories.router)
    app.include_router(messages.router)
    app.include_router(messages.webhook_router)
    app.include_router(realtime.router)
    app.include_router(audio.router)
    app.include_router(translate.router)
    app.include_router(automations.router)
    app.include_router(audit.router)
    return app


app = create_app()
