from dataclasses import dataclass, field
from typing import Protocol

from lyra_api.schemas import ChatMessage, Usage


@dataclass(slots=True)
class ProviderRequest:
    messages: list[ChatMessage]
    model: str | None
    temperature: float
    max_tokens: int


@dataclass(slots=True)
class ProviderResponse:
    content: str
    model: str
    provider: str | None = None
    finish_reason: str = "stop"
    usage: Usage = field(default_factory=Usage)


class ModelProvider(Protocol):
    name: str

    @property
    def available(self) -> bool: ...

    async def complete(self, request: ProviderRequest) -> ProviderResponse: ...

    async def close(self) -> None: ...
