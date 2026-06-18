from datetime import UTC, datetime
from typing import Any

from lyra_api.api.translate import (
    MeetingTranslateRequest,
    translate_meeting_event,
)


class MeetingSession:
    def __init__(self, meeting_id: str):
        self.meeting_id = meeting_id
        self.clients = []
        self.history = []

    async def connect(self, websocket):
        await websocket.accept()
        self.clients.append(websocket)

    def disconnect(self, websocket):
        if websocket in self.clients:
            self.clients.remove(websocket)

    async def broadcast(self, payload):
        self.history.append(payload)

        dead_clients = []
        for client in self.clients:
            try:
                await client.send_json(payload)
            except Exception:
                dead_clients.append(client)

        for client in dead_clients:
            self.disconnect(client)


sessions: dict[str, MeetingSession] = {}


def get_session(meeting_id: str):
    if meeting_id not in sessions:
        sessions[meeting_id] = MeetingSession(meeting_id)
    return sessions[meeting_id]


def normalize_source_lang(source_lang: str) -> str:
    return {
        "ta-IN": "Tamil",
        "en-US": "English",
        "hi-IN": "Hindi",
        "te-IN": "Telugu",
        "ml-IN": "Malayalam",
        "kn-IN": "Kannada",
    }.get(source_lang, source_lang or "auto")


async def process_caption(
    meeting_id: str,
    speaker: str,
    source_lang: str,
    target_langs: list[str],
    text: str,
    is_final: bool,
    app: Any,
):
    session = get_session(meeting_id)
    normalized_source = normalize_source_lang(source_lang)
    translations: dict[str, str] = {}
    events: dict[str, dict[str, Any]] = {}

    for lang in target_langs:
        result = await translate_meeting_event(
            MeetingTranslateRequest(
                text=text,
                source_lang=normalized_source,
                target_lang=lang,
                speaker=speaker,
                meeting_id=meeting_id,
            ),
            app,
            persist=is_final,
        )
        translations[lang] = result["translated"]
        events[lang] = result

    payload = {
        "type": "caption",
        "meeting_id": meeting_id,
        "speaker": speaker,
        "source_lang": normalized_source,
        "text": text,
        "translations": translations,
        "translation_events": events,
        "is_final": is_final,
        "timestamp": datetime.now(UTC).isoformat(),
    }

    await session.broadcast(payload)
