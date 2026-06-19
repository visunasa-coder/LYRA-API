import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import time
from uuid import uuid4

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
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
    privacy,
    translate,
)
from lyra_api.config import Settings, get_settings
from lyra_api.database import Database
from lyra_api.healthos.database import initialize_healthos_database
from lyra_api.healthos.routes import router as healthos_router
from lyra_api.healthos.security import HealthDataCipher, HealthJWTService
from lyra_api.logging_setup import configure_logging
from lyra_api.api.translate import _parse_target_langs, translate_audio_chunk
from lyra_api.policy import PolicyEngine
from lyra_api.providers.registry import ProviderRegistry
from lyra_api.providers.stt import (
    SPEECH_MODEL_NOT_CONFIGURED,
    FasterWhisperSTTProvider,
    SpeechModelNotConfigured,
)
from lyra_api.secret_store import SecretStore
from lyra_api.security import APIKeyService, RateLimiter
from lyra_api.services.audit import AuditService
from lyra_api.services.chat import ChatService
from lyra_api.services.metrics import MetricsCollector
from lyra_api.services.knowledge import KnowledgeService
from lyra_api.services.realtime import GeminiRealtimeService
from lyra_api.services.tasks import TaskQueue
from lyra_api.services.voice import VoiceService
from lyra_api.services.whatsapp import WhatsAppService
from lyra_api.translator_stream import get_session, process_caption


def create_app(
    settings: Settings | None = None,
    *,
    voice_service: VoiceService | None = None,
    whatsapp_service: WhatsAppService | None = None,
) -> FastAPI:
    active_settings = settings or get_settings()
    logger = configure_logging(active_settings.log_file)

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
        app.state.metrics = MetricsCollector()

        app.state.realtime = GeminiRealtimeService(
            gemini_secret_store,
            active_settings.gemini_live_model,
        )

        app.state.voice = voice_service or VoiceService(active_settings)
        app.state.stt = FasterWhisperSTTProvider(active_settings)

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
        app.state.healthos_sessionmaker = initialize_healthos_database(
            active_settings
        )
        app.state.healthos_cipher = HealthDataCipher(active_settings)
        app.state.healthos_jwt = HealthJWTService(active_settings)

        app.state.rate_limiter = RateLimiter(
            active_settings.rate_limit_per_minute
        )

        app.state.session_rate_limiter = RateLimiter(
            active_settings.rate_limit_per_session_per_minute
        )

        app.state.audit = AuditService(database)
        app.state.tasks = TaskQueue()

        app.state.chat = ChatService(
            providers=providers,
            policy=policy,
            knowledge=knowledge_service,
            max_knowledge_results=active_settings.max_knowledge_results,
        )

        yield

        await providers.close()
        await app.state.realtime.close()
        await app.state.stt.close()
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
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "Authorization",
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
        started = time.monotonic()

        try:
            response = await call_next(request)
        except Exception:
            logger.exception("Request failed")
            raise

        app.state.metrics.observe(
            request.url.path,
            (time.monotonic() - started) * 1000,
            ok=response.status_code < 500,
        )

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
    app.include_router(privacy.router)
    app.include_router(automations.router)
    app.include_router(audit.router)
    app.include_router(healthos_router)

    @app.get("/metrics")
    def metrics() -> Response:
        return Response(
            content=app.state.metrics.render_prometheus(),
            media_type="text/plain; version=0.0.4",
        )

    @app.get("/ready")
    def ready() -> dict[str, str]:
        return {
            "status": "ready" if app.state.database.ping() else "unavailable",
            "version": __version__,
        }

    @app.websocket("/ws/meeting/{meeting_id}")
    async def meeting_ws(
        websocket: WebSocket,
        meeting_id: str,
    ):
        api_key = websocket.headers.get("X-LYRA-API-Key")
        principal = (
            websocket.app.state.api_keys.authenticate(api_key)
            if api_key
            else None
        )
        if principal is None:
            await websocket.close(code=4401, reason="Authentication required.")
            return
        if "chat:write" not in principal.scopes:
            await websocket.close(code=4403, reason="Missing chat:write scope.")
            return
        if not websocket.app.state.rate_limiter.allow(principal.key_id):
            await websocket.close(code=4429, reason="Rate limit exceeded.")
            return
        if not websocket.app.state.session_rate_limiter.allow(principal.key_id):
            await websocket.close(
                code=4429,
                reason="Session rate limit exceeded.",
            )
            return

        session = get_session(meeting_id)
        await session.connect(websocket)

        try:
            while True:
                data = await websocket.receive_json()

                await process_caption(
                    meeting_id=meeting_id,
                    speaker=data.get("speaker", "Speaker 1"),
                    source_lang=data.get("source_lang", "auto"),
                    target_langs=data.get("target_langs", ["English"]),
                    text=data.get("text", ""),
                    is_final=data.get("is_final", False),
                    app=websocket.app,
                )

        except WebSocketDisconnect:
            session.disconnect(websocket)

        except Exception:
            session.disconnect(websocket)
            raise

    @app.websocket("/translate/meeting/ws")
    async def translate_meeting_audio_ws(websocket: WebSocket):
        api_key = (
            websocket.headers.get("X-LYRA-API-Key")
            or websocket.query_params.get("api_key")
        )
        principal = (
            websocket.app.state.api_keys.authenticate(api_key)
            if api_key
            else None
        )
        if principal is None:
            await websocket.close(code=4401, reason="Authentication required.")
            return
        if "chat:write" not in principal.scopes:
            await websocket.close(code=4403, reason="Missing chat:write scope.")
            return
        if not websocket.app.state.rate_limiter.allow(principal.key_id):
            await websocket.close(code=4429, reason="Rate limit exceeded.")
            return
        if not websocket.app.state.session_rate_limiter.allow(principal.key_id):
            await websocket.close(
                code=4429,
                reason="Session rate limit exceeded.",
            )
            return

        await websocket.accept()
        config = {
            "meeting_id": "default-meeting",
            "speaker": "Unknown Speaker",
            "source_lang": "auto",
            "target_langs": ["English"],
        }

        try:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    return
                if "text" in message and message["text"] is not None:
                    try:
                        data = json.loads(message["text"])
                    except json.JSONDecodeError:
                        await websocket.send_json(
                            {"type": "error", "detail": "Invalid JSON message."}
                        )
                        continue
                    if data.get("type") != "config":
                        await websocket.send_json(
                            {
                                "type": "error",
                                "detail": "Send a config message before audio.",
                            }
                        )
                        continue
                    try:
                        config = {
                            "meeting_id": str(
                                data.get("meeting_id") or "default-meeting"
                            ),
                            "speaker": str(
                                data.get("speaker") or "Unknown Speaker"
                            ),
                            "source_lang": str(data.get("source_lang") or "auto"),
                            "target_langs": _parse_target_langs(
                                data.get("target_langs") or ["English"]
                            ),
                        }
                    except ValueError as error:
                        await websocket.send_json(
                            {"type": "error", "detail": str(error)}
                        )
                        continue
                    await websocket.send_json(
                        {
                            "type": "configured",
                            "meeting_id": config["meeting_id"],
                            "target_langs": config["target_langs"],
                        }
                    )
                    continue

                audio = message.get("bytes")
                if not audio:
                    continue

                try:
                    payload = await translate_audio_chunk(
                        app=websocket.app,
                        audio=audio,
                        filename="chunk.webm",
                        content_type="audio/webm",
                        meeting_id=config["meeting_id"],
                        speaker=config["speaker"],
                        source_lang=config["source_lang"],
                        target_langs=config["target_langs"],
                    )
                except SpeechModelNotConfigured:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "detail": SPEECH_MODEL_NOT_CONFIGURED,
                        }
                    )
                    continue
                except RuntimeError as error:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "detail": str(error)
                            or "Could not transcribe audio chunk.",
                        }
                    )
                    continue

                if not payload["detected_text"]:
                    continue
                await websocket.send_json(
                    {
                        "type": "translation",
                        "detected_text": payload["detected_text"],
                        "translations": payload["translations"],
                        "speaker": payload["speaker"],
                        "meeting_id": payload["meeting_id"],
                        "source_lang": payload["source_lang"],
                        "created_at": payload["created_at"],
                    }
                )
        except WebSocketDisconnect:
            return

    return app


app = create_app()
