from __future__ import annotations

import json
import logging
import re
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from starlette.datastructures import UploadFile
from pydantic import BaseModel

from lyra_api.api.dependencies import require_scopes
from lyra_api.providers.base import ProviderRequest
from lyra_api.providers.stt import (
    SPEECH_MODEL_NOT_CONFIGURED,
    SpeechModelNotConfigured,
    SpeechToTextResult,
)
from lyra_api.schemas import ChatMessage, ChatRole


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/translate",
    tags=["Translate"],
    dependencies=[Depends(require_scopes("chat:write"))],
)

LANGUAGE_SAMPLES: list[dict[str, str]] = [
    {
        "language": "Tamil",
        "source_lang": "Tamil",
        "target_lang": "English",
        "text": (
            "\u0ba8\u0bbe\u0ba9\u0bcd \u0b87\u0ba9\u0bcd\u0bb1\u0bc1 "
            "\u0b95\u0bc2\u0b9f\u0bcd\u0b9f\u0ba4\u0bcd\u0ba4\u0bbf\u0bb2\u0bcd "
            "\u0baa\u0bc7\u0b9a \u0bb5\u0bc7\u0ba3\u0bcd\u0b9f\u0bc1\u0bae\u0bcd."
        ),
    },
    {
        "language": "English",
        "source_lang": "English",
        "target_lang": "Tamil",
        "text": "Please review the draft before tomorrow morning.",
    },
    {
        "language": "Hindi",
        "source_lang": "Hindi",
        "target_lang": "English",
        "text": (
            "\u0915\u0943\u092a\u092f\u093e \u0915\u0932 "
            "\u0938\u0941\u092c\u0939 \u0924\u0915 "
            "\u0930\u093f\u092a\u094b\u0930\u094d\u091f "
            "\u092d\u0947\u091c \u0926\u0947\u0902\u0964"
        ),
    },
    {
        "language": "Telugu",
        "source_lang": "Telugu",
        "target_lang": "English",
        "text": (
            "\u0c26\u0c2f\u0c1a\u0c47\u0c38\u0c3f "
            "\u0c38\u0c2e\u0c3e\u0c35\u0c47\u0c36\u0c3e\u0c28\u0c3f\u0c15\u0c3f "
            "\u0c2e\u0c41\u0c02\u0c26\u0c41 "
            "\u0c38\u0c3e\u0c30\u0c3e\u0c02\u0c36\u0c02 "
            "\u0c2a\u0c02\u0c2a\u0c02\u0c21\u0c3f."
        ),
    },
    {
        "language": "Malayalam",
        "source_lang": "Malayalam",
        "target_lang": "English",
        "text": (
            "\u0d26\u0d2f\u0d35\u0d3e\u0d2f\u0d3f \u0d2b\u0d2f\u0d32\u0d4d "
            "\u0d2a\u0d30\u0d3f\u0d36\u0d4b\u0d27\u0d3f\u0d1a\u0d4d\u0d1a\u0d4d "
            "\u0d05\u0d2d\u0d3f\u0d2a\u0d4d\u0d30\u0d3e\u0d2f\u0d02 "
            "\u0d05\u0d31\u0d3f\u0d2f\u0d3f\u0d15\u0d4d\u0d15\u0d41\u0d15."
        ),
    },
    {
        "language": "Kannada",
        "source_lang": "Kannada",
        "target_lang": "English",
        "text": (
            "\u0ca6\u0caf\u0cb5\u0cbf\u0c9f\u0ccd\u0c9f\u0cc1 "
            "\u0ca8\u0cbe\u0cb3\u0cc6 \u0cae\u0cca\u0ca6\u0cb2\u0cc1 "
            "\u0ca8\u0cb5\u0cc0\u0c95\u0cb0\u0ca3\u0cb5\u0ca8\u0ccd\u0ca8\u0cc1 "
            "\u0c95\u0cb3\u0cc1\u0cb9\u0cbf\u0cb8\u0cbf."
        ),
    },
]


DETERMINISTIC_TRANSLATIONS: dict[str, dict[str, str]] = {
    "வணக்கம்": {
        "english": "Hello.",
        "hindi": "नमस्ते।",
        "tamil": "வணக்கம்",
        "telugu": "నమస్కారం.",
        "malayalam": "നമസ്കാരം.",
        "kannada": "ನಮಸ್ಕಾರ.",
    },
    "உன் பேர் என்ன": {
        "english": "What is your name?",
        "hindi": "तुम्हारा नाम क्या है?",
        "tamil": "உன் பேர் என்ன?",
        "telugu": "నీ పేరు ఏమిటి?",
        "malayalam": "നിന്റെ പേര് എന്താണ്?",
        "kannada": "ನಿನ್ನ ಹೆಸರೇನು?",
    },
    "நல்லா இருக்கியா": {
        "english": "Are you doing well?",
        "hindi": "क्या तुम ठीक हो?",
        "tamil": "நல்லா இருக்கியா?",
        "telugu": "నువ్వు బాగున్నావా?",
        "malayalam": "നിനക്ക് സുഖമാണോ?",
        "kannada": "ನೀನು ಚೆನ್ನಾಗಿದ್ದೀಯಾ?",
    },
    "நான் விஷால் பேசுகிறேன்": {
        "english": "I am Vishal speaking.",
        "hindi": "मैं विशाल बोल रहा हूँ।",
        "tamil": "நான் விஷால் பேசுகிறேன்.",
        "telugu": "నేను విశాల్ మాట్లాడుతున్నాను.",
        "malayalam": "ഞാൻ വിശാൽ സംസാരിക്കുന്നു.",
        "kannada": "ನಾನು ವಿಶಾಲ್ ಮಾತನಾಡುತ್ತಿದ್ದೇನೆ.",
    },
    "நாளைக்கு மீட்டிங் இருக்கா": {
        "english": "Is there a meeting tomorrow?",
        "hindi": "क्या कल मीटिंग है?",
        "tamil": "நாளைக்கு மீட்டிங் இருக்கா?",
        "telugu": "రేపు మీటింగ్ ఉందా?",
        "malayalam": "നാളെ മീറ്റിംഗ് ഉണ്ടോ?",
        "kannada": "ನಾಳೆ ಮೀಟಿಂಗ್ ಇದೆಯಾ?",
    },
}


class TranslateRequest(BaseModel):
    text: str
    source_lang: str = "auto"
    target_lang: str = "English"


class MeetingTranslateRequest(TranslateRequest):
    speaker: str | None = "Unknown Speaker"
    meeting_id: str | None = "default-meeting"


def _parse_target_langs(raw: Any) -> list[str]:
    if raw is None:
        return []
    raw_items = raw if isinstance(raw, list) else [raw]
    candidates: list[str] = []
    for item in raw_items:
        text = str(item).strip()
        if not text:
            continue
        if text.startswith("["):
            try:
                decoded = json.loads(text)
            except json.JSONDecodeError as error:
                raise ValueError("target_langs must be comma-separated or JSON.") from error
            if not isinstance(decoded, list):
                raise ValueError("target_langs JSON must be a list.")
            candidates.extend(str(value) for value in decoded)
        else:
            candidates.extend(text.split(","))

    languages: list[str] = []
    seen: set[str] = set()
    for candidate in candidates:
        language = str(candidate).strip()
        if not language:
            continue
        key = language.casefold()
        if key not in seen:
            seen.add(key)
            languages.append(language)
    if not languages:
        raise ValueError("Select at least one target language.")
    return languages


def _normalize_detected_source_lang(language: str | None, fallback: str) -> str:
    clean = (language or "").strip() or fallback
    return {
        "auto": "auto",
        "en": "English",
        "en-us": "English",
        "en-in": "English",
        "english": "English",
        "hi": "Hindi",
        "hi-in": "Hindi",
        "hindi": "Hindi",
        "ta": "Tamil",
        "ta-in": "Tamil",
        "tamil": "Tamil",
        "te": "Telugu",
        "te-in": "Telugu",
        "telugu": "Telugu",
        "ml": "Malayalam",
        "ml-in": "Malayalam",
        "malayalam": "Malayalam",
        "kn": "Kannada",
        "kn-in": "Kannada",
        "kannada": "Kannada",
    }.get(clean.casefold(), clean)


def _audio_suffix(filename: str | None, content_type: str | None) -> str:
    name_suffix = Path(filename or "").suffix.lower()
    if name_suffix in {".webm", ".wav", ".mp3", ".m4a", ".ogg", ".opus"}:
        return name_suffix
    return {
        "audio/webm": ".webm",
        "audio/wav": ".wav",
        "audio/x-wav": ".wav",
        "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a",
        "audio/ogg": ".ogg",
    }.get((content_type or "").split(";", 1)[0].lower(), ".webm")


async def _transcribe_audio_bytes(
    app: Any,
    *,
    audio: bytes,
    filename: str | None,
    content_type: str | None,
    source_lang: str,
) -> SpeechToTextResult:
    stt_provider = getattr(app.state, "stt", None)
    if stt_provider is None:
        raise SpeechModelNotConfigured()

    suffix = _audio_suffix(filename, content_type)
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            temp_file.write(audio)
            temp_path = Path(temp_file.name)
        return await stt_provider.transcribe(temp_path, source_lang=source_lang)
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                logger.debug("Could not remove temporary audio file: %s", temp_path)


async def translate_audio_chunk(
    *,
    app: Any,
    audio: bytes,
    filename: str | None,
    content_type: str | None,
    meeting_id: str,
    speaker: str,
    source_lang: str,
    target_langs: list[str],
) -> dict[str, Any]:
    clean_meeting_id = meeting_id.strip() or "default-meeting"
    clean_speaker = speaker.strip() or "Unknown Speaker"
    clean_source_lang = source_lang.strip() or "auto"
    stt_result = await _transcribe_audio_bytes(
        app,
        audio=audio,
        filename=filename,
        content_type=content_type,
        source_lang=clean_source_lang,
    )
    detected_text = " ".join(stt_result.text.split()).strip()
    created_at = datetime.now(UTC).isoformat()
    detected_source_lang = _normalize_detected_source_lang(
        stt_result.language,
        clean_source_lang,
    )

    response: dict[str, Any] = {
        "meeting_id": clean_meeting_id,
        "speaker": clean_speaker,
        "source_lang": detected_source_lang,
        "detected_text": detected_text,
        "translations": {},
        "translation_events": {},
        "created_at": created_at,
    }
    if not detected_text:
        return response

    for target_lang in target_langs:
        result = await translate_meeting_event(
            MeetingTranslateRequest(
                text=detected_text,
                source_lang=detected_source_lang,
                target_lang=target_lang,
                speaker=clean_speaker,
                meeting_id=clean_meeting_id,
            ),
            app,
            persist=True,
        )
        response["translations"][target_lang] = result["translated"]
        response["translation_events"][target_lang] = result

    return response


async def _read_audio_form(request: Request) -> dict[str, Any]:
    try:
        form = await request.form()
    except Exception as error:  # noqa: BLE001
        message = str(error)
        if "python-multipart" in message or "multipart" in message.casefold():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Multipart parser is not configured. Install python-multipart.",
            ) from error
        raise

    try:
        audio_file = form.get("audio")
        if not isinstance(audio_file, UploadFile):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Audio file is required.",
            )
        audio = await audio_file.read()
        if not audio:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Audio file cannot be empty.",
            )
        if len(audio) > request.app.state.settings.max_audio_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Audio file is too large.",
            )

        try:
            target_langs = _parse_target_langs(form.getlist("target_langs"))
        except ValueError as error:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(error),
            ) from error

        return {
            "audio": audio,
            "filename": audio_file.filename,
            "content_type": audio_file.content_type,
            "meeting_id": str(form.get("meeting_id") or "default-meeting"),
            "speaker": str(form.get("speaker") or "Unknown Speaker"),
            "source_lang": str(form.get("source_lang") or "auto"),
            "target_langs": target_langs,
        }
    finally:
        await form.close()


def _prompt_for_translation(payload: TranslateRequest) -> str:
    if payload.source_lang.lower() == "auto":
        return (
            f"Detect the language of this text and translate it into "
            f"{payload.target_lang}. Return only the translated text.\n\n"
            f"Text:\n{payload.text}"
        )
    return (
        f"Translate this text from {payload.source_lang} to {payload.target_lang}. "
        f"Return only the translated text.\n\nText:\n{payload.text}"
    )


def _normalize_fallback_text(text: str) -> str:
    return text.strip().rstrip(".!?…।").strip().casefold()


def deterministic_translate(
    text: str,
    source_lang: str,
    target_lang: str,
) -> str:
    normalized_text = _normalize_fallback_text(text)
    normalized_target = target_lang.strip().casefold()
    for phrase, translations in DETERMINISTIC_TRANSLATIONS.items():
        if _normalize_fallback_text(phrase) == normalized_text:
            return translations.get(normalized_target, text)

    normalized_source = source_lang.strip().casefold()
    if normalized_source == normalized_target:
        return text
    return f"[{target_lang} fallback] {text}"


def _provider_request(payload: TranslateRequest) -> ProviderRequest:
    return ProviderRequest(
        messages=[
            ChatMessage(
                role=ChatRole.SYSTEM,
                content=(
                    "You are LYRA Translate. Translate accurately and naturally. "
                    "Return only the translated text. Do not explain."
                ),
            ),
            ChatMessage(
                role=ChatRole.USER,
                content=_prompt_for_translation(payload),
            ),
        ],
        model=None,
        temperature=0.2,
        max_tokens=300,
    )


async def _perform_translation(
    payload: TranslateRequest,
    app: Any,
    *,
    speaker: str,
    meeting_id: str,
) -> dict[str, Any]:
    started = time.monotonic()
    provider = "deterministic-fallback"
    model: str | None = None
    error_message: str | None = None

    try:
        provider_response = await app.state.providers.complete(
            _provider_request(payload),
            provider_order=["gemini", "openai", "ollama"],
        )
        translated_text = provider_response.content.strip()
        if not translated_text:
            raise RuntimeError("Translation returned an empty response.")
        provider = provider_response.provider or "unknown"
        model = provider_response.model
    except Exception as error:  # noqa: BLE001
        error_message = str(error)
        translated_text = deterministic_translate(
            payload.text,
            payload.source_lang,
            payload.target_lang,
        )

    latency_ms = round((time.monotonic() - started) * 1_000, 2)
    timestamp = datetime.now(UTC).isoformat()
    result = {
        "original": payload.text,
        "translated": translated_text,
        "source_lang": payload.source_lang,
        "target_lang": payload.target_lang,
        "provider": provider,
        "error": error_message,
        "speaker": speaker,
        "meeting_id": meeting_id,
        "timestamp": timestamp,
        "model": model,
        "latency_ms": latency_ms,
    }
    app.state.database.insert_translation_benchmark(
        tenant_id=None,
        provider=provider,
        source_lang=payload.source_lang,
        target_lang=payload.target_lang,
        sample_name="ad-hoc",
        latency_ms=latency_ms,
        success=error_message is None,
        error=error_message,
    )
    app.state.metrics.observe(
        "translate.text",
        latency_ms,
        ok=error_message is None,
    )
    return result


async def translate_meeting_event(
    payload: MeetingTranslateRequest,
    app: Any,
    *,
    persist: bool = True,
) -> dict[str, Any]:
    meeting_id = (payload.meeting_id or "").strip() or "default-meeting"
    speaker = (payload.speaker or "").strip() or "Unknown Speaker"
    result = await _perform_translation(
        payload,
        app,
        speaker=speaker,
        meeting_id=meeting_id,
    )
    if persist:
        event = app.state.database.insert_meeting_transcript(
            meeting_id=meeting_id,
            speaker=speaker,
            source_lang=result["source_lang"],
            target_lang=result["target_lang"],
            original=result["original"],
            translated=result["translated"],
            provider=result["provider"],
            timestamp=result["timestamp"],
            error=result["error"],
        )
        result["id"] = event["id"]
    return result


@router.get("/samples")
async def translation_samples() -> dict[str, Any]:
    return {"samples": LANGUAGE_SAMPLES}


@router.get("/benchmarks")
async def benchmark_summary(request: Request) -> dict[str, Any]:
    return request.app.state.database.benchmark_summary()


@router.post("/text")
async def translate_text(
    payload: TranslateRequest,
    fastapi_request: Request,
    queued: Annotated[bool, Query(description="Queue the translation request")] = False,
):
    if queued:
        task_id = fastapi_request.app.state.tasks.submit(
            "translate.text",
            lambda: _perform_translation(
                payload,
                fastapi_request.app,
                speaker="Unknown Speaker",
                meeting_id="ad-hoc",
            ),
        )
        return {"queued": True, "task_id": task_id}

    return await _perform_translation(
        payload,
        fastapi_request.app,
        speaker="Unknown Speaker",
        meeting_id="ad-hoc",
    )


@router.get("/tasks/{task_id}")
async def translation_task(task_id: str, request: Request) -> dict[str, Any]:
    task = request.app.state.tasks.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Translation task not found.")
    return {
        "id": task.id,
        "kind": task.kind,
        "status": task.status,
        "result": task.result,
        "error": task.error,
    }


@router.post("/meeting")
async def translate_meeting(
    payload: MeetingTranslateRequest,
    fastapi_request: Request,
):
    return await translate_meeting_event(payload, fastapi_request.app)


@router.post("/meeting/audio")
async def translate_meeting_audio(
    request: Request,
) -> dict[str, Any]:
    form_payload = await _read_audio_form(request)
    try:
        return await translate_audio_chunk(
            app=request.app,
            **form_payload,
        )
    except SpeechModelNotConfigured as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=SPEECH_MODEL_NOT_CONFIGURED,
        ) from error
    except RuntimeError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(error) or "Could not transcribe audio chunk.",
        ) from error


@router.get("/meeting/{meeting_id}/transcript")
async def meeting_transcript(meeting_id: str, request: Request) -> dict[str, Any]:
    events = request.app.state.database.list_meeting_transcript(meeting_id)
    return {
        "meeting_id": meeting_id,
        "count": len(events),
        "events": events,
    }


@router.delete("/meeting/{meeting_id}/transcript")
async def delete_meeting_transcript(
    meeting_id: str,
    request: Request,
) -> dict[str, Any]:
    deleted = request.app.state.database.delete_meeting_transcript(meeting_id)
    return {
        "meeting_id": meeting_id,
        "deleted": deleted,
    }


def _export_filename(meeting_id: str, extension: str) -> str:
    safe_meeting_id = re.sub(r"[^A-Za-z0-9._-]+", "-", meeting_id).strip("-")
    return f"lyra-{safe_meeting_id or 'meeting'}-transcript.{extension}"


def _transcript_as_text(meeting_id: str, events: list[dict[str, Any]]) -> str:
    lines = [
        "LYRA Meeting Transcript",
        f"Meeting: {meeting_id}",
        f"Events: {len(events)}",
        "",
    ]
    for event in events:
        lines.extend(
            [
                (
                    f"[{event['timestamp']}] {event['speaker']} "
                    f"({event['source_lang']} -> {event['target_lang']})"
                ),
                f"Original: {event['original']}",
                f"Translation: {event['translated']}",
                f"Provider: {event['provider']}",
            ]
        )
        if event["error"]:
            lines.append(f"Fallback reason: {event['error']}")
        lines.append("")
    return "\n".join(lines)


@router.get("/meeting/{meeting_id}/export.txt")
async def export_meeting_text(meeting_id: str, request: Request) -> Response:
    events = request.app.state.database.list_meeting_transcript(meeting_id)
    return Response(
        content=_transcript_as_text(meeting_id, events),
        media_type="text/plain; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{_export_filename(meeting_id, "txt")}"'
            )
        },
    )


@router.get("/meeting/{meeting_id}/export.json")
async def export_meeting_json(meeting_id: str, request: Request) -> Response:
    events = request.app.state.database.list_meeting_transcript(meeting_id)
    payload = {
        "meeting_id": meeting_id,
        "count": len(events),
        "events": events,
    }
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": (
                f'attachment; filename="{_export_filename(meeting_id, "json")}"'
            )
        },
    )
