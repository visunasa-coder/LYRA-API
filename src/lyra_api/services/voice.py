from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import Any

import httpx

from lyra_api.config import Settings


class VoiceService:
    def __init__(self, settings: Settings):
        self.base_url = settings.voice_url
        self.project_path = settings.voice_project_path
        self.auto_start = settings.voice_auto_start
        self._start_attempted = False
        self.client = httpx.AsyncClient(timeout=settings.voice_timeout_seconds)

    async def _health(self) -> dict[str, Any] | None:
        try:
            response = await self.client.get(f"{self.base_url}/health/ready")
            response.raise_for_status()
            payload = response.json()
            return payload if payload.get("status") == "ready" else None
        except (httpx.HTTPError, ValueError):
            return None

    def _start_process(self) -> None:
        project_path = self.project_path.resolve()
        python = project_path / ".venv" / "Scripts" / "python.exe"
        if not python.is_file():
            raise RuntimeError(
                f"LYRA-VOICE is not installed at {project_path}."
            )
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            [str(python), "-m", "lyra_voice.cli"],
            cwd=project_path,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )

    async def ensure_available(self) -> dict[str, Any]:
        health = await self._health()
        if health:
            return health
        if not self.auto_start or self._start_attempted:
            raise RuntimeError("LYRA-VOICE is unavailable.")

        self._start_attempted = True
        await asyncio.to_thread(self._start_process)
        for _ in range(60):
            await asyncio.sleep(0.25)
            health = await self._health()
            if health:
                return health
        raise RuntimeError("LYRA-VOICE did not become ready.")

    async def status(self) -> dict[str, Any] | None:
        try:
            return await self.ensure_available()
        except RuntimeError:
            return None

    async def voices(self) -> dict[str, Any]:
        await self.ensure_available()
        response = await self.client.get(f"{self.base_url}/v1/voices")
        response.raise_for_status()
        return response.json()

    async def synthesize(
        self,
        *,
        text: str,
        voice: str | None,
        speed: float,
    ) -> bytes:
        await self.ensure_available()
        response = await self.client.post(
            f"{self.base_url}/v1/audio/speech",
            json={"input": text, "voice": voice, "speed": speed},
        )
        response.raise_for_status()
        return response.content

    async def transcribe(
        self,
        *,
        audio: bytes,
        language: str | None,
    ) -> dict[str, Any]:
        await self.ensure_available()
        response = await self.client.post(
            f"{self.base_url}/v1/audio/transcriptions",
            params={"language": language} if language else None,
            content=audio,
            headers={"Content-Type": "audio/wav"},
        )
        response.raise_for_status()
        return response.json()

    async def close(self) -> None:
        await self.client.aclose()

