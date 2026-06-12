import asyncio
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel

from lyra_api.providers.base import ProviderRequest
from lyra_api.schemas import ChatMessage, ChatRole


router = APIRouter(
    prefix="/translate",
    tags=["Translate"],
)


class TranslateRequest(BaseModel):
    text: str
    source_lang: str = "auto"
    target_lang: str = "English"


class MeetingTranslateRequest(BaseModel):
    text: str
    source_lang: str = "auto"
    target_lang: str = "English"
    speaker: Optional[str] = "Unknown Speaker"
    meeting_id: Optional[str] = "default-meeting"


@router.post("/text")
async def translate_text(request: TranslateRequest, fastapi_request: Request):
    provider = fastapi_request.app.state.providers.get("gemini")

    if provider is None:
        return {
            "original": request.text,
            "source_lang": request.source_lang,
            "target_lang": request.target_lang,
            "translated": "Gemini provider is not available. Please set the Gemini API key.",
            "provider": "gemini",
            "error": "Provider not found",
        }

    if request.source_lang.lower() == "auto":
        user_prompt = (
            f"Detect the language of this text and translate it into "
            f"{request.target_lang}. Return only the translated text.\n\n"
            f"Text:\n{request.text}"
        )
    else:
        user_prompt = (
            f"Translate this text from {request.source_lang} to "
            f"{request.target_lang}. Return only the translated text.\n\n"
            f"Text:\n{request.text}"
        )

    last_error = ""

    for attempt in range(3):
        try:
            provider_response = await provider.complete(
                ProviderRequest(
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
                            content=user_prompt,
                        ),
                    ],
                    model=None,
                    temperature=0.2,
                    max_tokens=300,
                )
            )

            translated_text = provider_response.content.strip()

            return {
                "original": request.text,
                "source_lang": request.source_lang,
                "target_lang": request.target_lang,
                "translated": translated_text,
                "provider": "gemini",
                "model": provider_response.model,
                "attempts": attempt + 1,
            }

        except Exception as error:
            last_error = str(error)
            await asyncio.sleep(1)

    return {
        "original": request.text,
        "source_lang": request.source_lang,
        "target_lang": request.target_lang,
        "translated": "Translation service is busy. Please click Translate again.",
        "provider": "gemini",
        "error": last_error,
    }


@router.post("/meeting")
async def translate_meeting(
    payload: MeetingTranslateRequest,
    fastapi_request: Request,
):
    result = await translate_text(
        TranslateRequest(
            text=payload.text,
            source_lang=payload.source_lang,
            target_lang=payload.target_lang,
        ),
        fastapi_request,
    )

    return {
        "meeting_id": payload.meeting_id,
        "speaker": payload.speaker,
        "source_lang": payload.source_lang,
        "target_lang": payload.target_lang,
        "original": payload.text,
        "translated": result.get("translated"),
        "provider": result.get("provider", "gemini"),
        "model": result.get("model"),
        "timestamp": datetime.utcnow().isoformat(),
    }