from __future__ import annotations

import httpx

from lyra_api.providers.base import ProviderRequest, ProviderResponse
from lyra_api.schemas import ChatRole, Usage


class ClaudeProvider:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        default_model: str | None,
        timeout_seconds: float,
    ):
        self.name = "claude"
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.default_model = default_model
        self.client = httpx.AsyncClient(timeout=timeout_seconds)

    @property
    def available(self) -> bool:
        return bool(self.base_url and self.api_key and self.default_model)

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        if not self.available:
            raise RuntimeError("The Claude provider is not fully configured.")

        system_messages = [
            message.content
            for message in request.messages
            if message.role == ChatRole.SYSTEM
        ]
        messages = [
            {
                "role": "assistant" if message.role == ChatRole.ASSISTANT else "user",
                "content": message.content,
            }
            for message in request.messages
            if message.role != ChatRole.SYSTEM
        ]
        response = await self.client.post(
            f"{self.base_url}/messages",
            headers={
                "Content-Type": "application/json",
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
            json={
                "model": request.model or self.default_model,
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
                "system": "\n\n".join(system_messages) or None,
                "messages": messages,
            },
        )
        response.raise_for_status()
        payload = response.json()
        content = "".join(
            block.get("text", "")
            for block in payload.get("content", [])
            if isinstance(block, dict)
        ).strip()
        if not content:
            raise RuntimeError("Claude returned an empty text response.")
        usage = payload.get("usage", {}) or {}
        return ProviderResponse(
            content=content,
            model=payload.get("model", request.model or self.default_model),
            provider=self.name,
            finish_reason=payload.get("stop_reason", "stop"),
            usage=Usage(
                prompt_tokens=usage.get("input_tokens"),
                completion_tokens=usage.get("output_tokens"),
                total_tokens=(
                    usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
                    if usage
                    else None
                ),
            ),
        )

    async def close(self) -> None:
        await self.client.aclose()
