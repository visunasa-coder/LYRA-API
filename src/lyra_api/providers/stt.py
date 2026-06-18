from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from lyra_api.config import Settings


logger = logging.getLogger(__name__)

SPEECH_MODEL_NOT_CONFIGURED = "Speech model is not configured"


class SpeechModelNotConfigured(RuntimeError):
    def __init__(self) -> None:
        super().__init__(SPEECH_MODEL_NOT_CONFIGURED)


@dataclass(slots=True)
class SpeechToTextResult:
    text: str
    language: str | None = None
    language_probability: float | None = None
    duration_seconds: float | None = None
    model: str | None = None


class SpeechToTextProvider(Protocol):
    async def transcribe(
        self,
        audio_path: Path,
        *,
        source_lang: str = "auto",
    ) -> SpeechToTextResult: ...

    async def close(self) -> None: ...


def _language_hint(source_lang: str | None) -> str | None:
    clean = (source_lang or "").strip()
    if not clean or clean.casefold() == "auto":
        return None
    return {
        "english": "en",
        "en": "en",
        "en-us": "en",
        "en-in": "en",
        "hindi": "hi",
        "hi": "hi",
        "hi-in": "hi",
        "tamil": "ta",
        "ta": "ta",
        "ta-in": "ta",
        "telugu": "te",
        "te": "te",
        "te-in": "te",
        "malayalam": "ml",
        "ml": "ml",
        "ml-in": "ml",
        "kannada": "kn",
        "kn": "kn",
        "kn-in": "kn",
    }.get(clean.casefold(), clean)


class FasterWhisperSTTProvider:
    def __init__(
        self,
        settings: Settings,
        *,
        model_factory: Callable[..., Any] | None = None,
    ) -> None:
        self.model_name = settings.whisper_model
        self.device = settings.whisper_device
        self.compute_type = settings.whisper_compute_type
        self._model_factory = model_factory
        self._model: Any | None = None
        self._load_error: str | None = None

    def _factory(self) -> Callable[..., Any]:
        if self._model_factory is not None:
            return self._model_factory
        try:
            from faster_whisper import WhisperModel
        except Exception as error:  # noqa: BLE001
            self._load_error = str(error)
            logger.info("faster-whisper is not available for local STT")
            raise SpeechModelNotConfigured() from error
        return WhisperModel

    def _ensure_model(self) -> Any:
        if self._model is not None:
            return self._model
        try:
            factory = self._factory()
            self._model = factory(
                self.model_name,
                device=self.device,
                compute_type=self.compute_type,
            )
        except SpeechModelNotConfigured:
            raise
        except Exception as error:  # noqa: BLE001
            self._load_error = str(error)
            logger.warning("Local speech model could not be loaded: %s", error)
            raise SpeechModelNotConfigured() from error
        return self._model

    async def transcribe(
        self,
        audio_path: Path,
        *,
        source_lang: str = "auto",
    ) -> SpeechToTextResult:
        return await asyncio.to_thread(
            self._transcribe_sync,
            audio_path,
            source_lang,
        )

    def _transcribe_sync(
        self,
        audio_path: Path,
        source_lang: str,
    ) -> SpeechToTextResult:
        model = self._ensure_model()
        language = _language_hint(source_lang)
        try:
            segments, info = model.transcribe(
                str(audio_path),
                language=language,
                vad_filter=True,
            )
            text = " ".join(
                segment.text.strip()
                for segment in segments
                if getattr(segment, "text", "").strip()
            ).strip()
        except SpeechModelNotConfigured:
            raise
        except Exception as error:  # noqa: BLE001
            logger.warning("Speech transcription failed: %s", error)
            raise RuntimeError("Could not transcribe audio chunk.") from error

        return SpeechToTextResult(
            text=text,
            language=getattr(info, "language", None),
            language_probability=getattr(info, "language_probability", None),
            duration_seconds=getattr(info, "duration", None),
            model=self.model_name,
        )

    async def close(self) -> None:
        self._model = None
