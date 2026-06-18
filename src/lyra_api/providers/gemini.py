import asyncio
import hashlib
import threading

from google import genai
from google.genai import types

from lyra_api.providers.base import ProviderRequest, ProviderResponse
from lyra_api.schemas import ChatRole, Usage
from lyra_api.secret_store import SecretStore


class GeminiTextProvider:
    name = "gemini"

    def __init__(self, secret_store: SecretStore, default_model: str):
        self.secret_store = secret_store
        self.default_model = default_model
        self._client_lock = threading.Lock()
        self._client: genai.Client | None = None
        self._client_key_hash: str | None = None

    @property
    def available(self) -> bool:
        return self.secret_store.configured()

    def _get_client(self, api_key: str) -> genai.Client:
        key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
        with self._client_lock:
            if self._client is None or self._client_key_hash != key_hash:
                if self._client is not None:
                    self._client.close()
                self._client = genai.Client(api_key=api_key)
                self._client_key_hash = key_hash
            return self._client

    def _generate(
        self,
        *,
        api_key: str,
        request: ProviderRequest,
        model: str,
    ) -> ProviderResponse:
        system_instruction = "\n\n".join(
            message.content
            for message in request.messages
            if message.role == ChatRole.SYSTEM
        )
        contents = [
            types.Content(
                role=(
                    "model"
                    if message.role == ChatRole.ASSISTANT
                    else "user"
                ),
                parts=[types.Part.from_text(text=message.content)],
            )
            for message in request.messages
            if message.role != ChatRole.SYSTEM
        ]
        temperature = 1.0 if model.startswith("gemini-3") else request.temperature
        client = self._get_client(api_key)
        response = client.models.generate_content(
            model=model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction or None,
                temperature=temperature,
                max_output_tokens=request.max_tokens,
            ),
        )

        text = response.text or ""
        if not text.strip():
            raise RuntimeError("Gemini returned an empty text response.")
        metadata = response.usage_metadata
        return ProviderResponse(
            content=text.strip(),
            model=getattr(response, "model_version", None) or model,
            provider=self.name,
            finish_reason="stop",
            usage=Usage(
                prompt_tokens=getattr(metadata, "prompt_token_count", None),
                completion_tokens=getattr(
                    metadata, "candidates_token_count", None
                ),
                total_tokens=getattr(metadata, "total_token_count", None),
            ),
        )

    async def complete(self, request: ProviderRequest) -> ProviderResponse:
        api_key = self.secret_store.get()
        if not api_key:
            raise RuntimeError("Gemini provider setup is required.")
        model = request.model or self.default_model
        return await asyncio.to_thread(
            self._generate,
            api_key=api_key,
            request=request,
            model=model,
        )

    async def close(self) -> None:
        with self._client_lock:
            client = self._client
            self._client = None
            self._client_key_hash = None
        if client is not None:
            client.close()
