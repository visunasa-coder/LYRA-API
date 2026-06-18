import httpx

from lyra_api.providers.base import ProviderRequest, ProviderResponse
from lyra_api.schemas import Usage


class OpenAICompatibleProvider:
    def __init__(
        self,
        *,
        name: str = "openai-compatible",
        base_url: str | None,
        api_key: str | None,
        default_model: str | None,
        timeout_seconds: float,
    ):
        self.name = name
        self.base_url = base_url.rstrip("/") if base_url else None
        self.api_key = api_key
        self.default_model = default_model
        self.client = httpx.AsyncClient(timeout=timeout_seconds)

    @property
    def available(self) -> bool:
        return bool(self.base_url and self.default_model)

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        if not self.available:
            raise RuntimeError(
                "The OpenAI-compatible provider is not fully configured."
            )

        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        response = await self.client.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json={
                "model": request.model or self.default_model,
                "messages": [
                    {"role": message.role.value, "content": message.content}
                    for message in request.messages
                ],
                "temperature": request.temperature,
                "max_tokens": request.max_tokens,
                "stream": False,
            },
        )
        response.raise_for_status()
        payload = response.json()
        choice = payload["choices"][0]
        raw_usage = payload.get("usage", {})
        return ProviderResponse(
            content=choice["message"]["content"],
            model=payload.get("model", request.model or self.default_model),
            provider=self.name,
            finish_reason=choice.get("finish_reason", "stop"),
            usage=Usage(
                prompt_tokens=raw_usage.get("prompt_tokens"),
                completion_tokens=raw_usage.get("completion_tokens"),
                total_tokens=raw_usage.get("total_tokens"),
            ),
        )

    async def close(self) -> None:
        await self.client.aclose()
