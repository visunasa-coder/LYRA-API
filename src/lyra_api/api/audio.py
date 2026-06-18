import time
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from lyra_api.api.dependencies import require_scopes
from lyra_api.schemas import (
    APIKeyPrincipal,
    AudioSpeechRequest,
    AudioTranscriptionResponse,
    VoiceStatusResponse,
    VoicesResponse,
)


router = APIRouter(prefix="/v1", tags=["audio"])


def voice_error(error: Exception) -> HTTPException:
    if isinstance(error, httpx.HTTPStatusError):
        try:
            detail = error.response.json().get("detail", "Local voice request failed.")
        except ValueError:
            detail = "Local voice request failed."
        return HTTPException(status_code=502, detail=detail)
    if isinstance(error, httpx.HTTPError):
        return HTTPException(status_code=502, detail="LYRA-VOICE request failed.")
    return HTTPException(status_code=503, detail=str(error))


@router.get("/audio/status", response_model=VoiceStatusResponse)
async def audio_status(
    request: Request,
    _: Annotated[APIKeyPrincipal, Depends(require_scopes("audio:read"))],
) -> VoiceStatusResponse:
    health = await request.app.state.voice.status()
    return VoiceStatusResponse(
        available=health is not None,
        url=request.app.state.settings.voice_url,
        speech_to_text=health.get("speech_to_text") if health else None,
        text_to_speech=health.get("text_to_speech") if health else None,
    )


@router.get("/voices", response_model=VoicesResponse)
async def list_voices(
    request: Request,
    _: Annotated[APIKeyPrincipal, Depends(require_scopes("audio:read"))],
) -> VoicesResponse:
    try:
        return VoicesResponse.model_validate(
            await request.app.state.voice.voices()
        )
    except (RuntimeError, httpx.HTTPError) as error:
        raise voice_error(error) from error


@router.post("/audio/speech")
async def create_speech(
    payload: AudioSpeechRequest,
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("audio:write"))
    ],
) -> Response:
    started = time.monotonic()
    try:
        audio = await request.app.state.voice.synthesize(
            text=payload.input,
            voice=payload.voice,
            speed=payload.speed,
        )
    except (RuntimeError, httpx.HTTPError) as error:
        raise voice_error(error) from error
    request.app.state.audit.record(
        principal=principal,
        event_type="audio.speech_created",
        resource="audio/speech",
        decision="allowed",
        request_id=request.state.request_id,
        details={
            "voice": payload.voice,
            "characters": len(payload.input),
            "latency_ms": round((time.monotonic() - started) * 1_000),
        },
    )
    request.app.state.metrics.observe(
        "audio.speech_created",
        (time.monotonic() - started) * 1_000,
        ok=True,
    )
    return Response(content=audio, media_type="audio/wav")


@router.post(
    "/audio/transcriptions",
    response_model=AudioTranscriptionResponse,
)
async def create_transcription(
    request: Request,
    principal: Annotated[
        APIKeyPrincipal, Depends(require_scopes("audio:write"))
    ],
    language: Annotated[
        str | None,
        Query(min_length=2, max_length=16, pattern=r"^[A-Za-z-]+$"),
    ] = None,
) -> AudioTranscriptionResponse:
    content_type = request.headers.get("content-type", "").split(";", 1)[0]
    if content_type not in {
        "audio/wav",
        "audio/x-wav",
        "application/octet-stream",
    }:
        raise HTTPException(
            status_code=415,
            detail="Send a WAV file as the raw request body.",
        )
    audio = await request.body()
    if not audio:
        raise HTTPException(status_code=400, detail="Audio body cannot be empty.")
    if len(audio) > request.app.state.settings.max_audio_bytes:
        raise HTTPException(status_code=413, detail="Audio body is too large.")
    if audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise HTTPException(
            status_code=422,
            detail="Audio must be a valid WAV container.",
        )

    started = time.monotonic()
    try:
        result = await request.app.state.voice.transcribe(
            audio=audio,
            language=language,
        )
    except (RuntimeError, httpx.HTTPError) as error:
        raise voice_error(error) from error
    request.app.state.audit.record(
        principal=principal,
        event_type="audio.transcribed",
        resource="audio/transcriptions",
        decision="allowed",
        request_id=request.state.request_id,
        details={
            "audio_bytes": len(audio),
            "model": result.get("model"),
            "latency_ms": round((time.monotonic() - started) * 1_000),
        },
    )
    request.app.state.metrics.observe(
        "audio.transcribed",
        (time.monotonic() - started) * 1_000,
        ok=True,
    )
    return AudioTranscriptionResponse.model_validate(result)
