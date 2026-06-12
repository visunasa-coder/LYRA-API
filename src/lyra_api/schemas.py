from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Domain(StrEnum):
    GENERAL = "general"
    SCHOOL = "school"
    HOSPITAL = "hospital"
    LABORATORY = "laboratory"
    TRAFFIC = "traffic"
    DEFENSE_ADMIN = "defense_admin"


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ChatRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class ChatMessage(BaseModel):
    role: ChatRole
    content: str = Field(min_length=1, max_length=100_000)


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessage] = Field(min_length=1, max_length=100)
    domain: Domain = Domain.GENERAL
    provider: str | None = None
    model: str | None = None
    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    max_tokens: int = Field(default=1_024, ge=1, le=32_768)
    use_knowledge: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_user_message(self) -> "ChatCompletionRequest":
        if not any(message.role == ChatRole.USER for message in self.messages):
            raise ValueError("At least one user message is required.")
        return self


class Citation(BaseModel):
    reference: str
    document_id: str
    title: str
    excerpt: str
    score: float


class SafetyResult(BaseModel):
    allowed: bool
    risk_level: RiskLevel
    requires_human_review: bool
    reasons: list[str] = Field(default_factory=list)
    blocked_categories: list[str] = Field(default_factory=list)


class Usage(BaseModel):
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None


class ChatChoice(BaseModel):
    index: int = 0
    message: ChatMessage
    finish_reason: str = "stop"


class ChatCompletionResponse(BaseModel):
    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    provider: str
    model: str
    choices: list[ChatChoice]
    usage: Usage
    citations: list[Citation] = Field(default_factory=list)
    safety: SafetyResult
    request_id: str


class APIKeyCreateRequest(BaseModel):
    tenant_name: str = Field(min_length=2, max_length=120)
    key_name: str = Field(min_length=2, max_length=120)
    scopes: list[str] = Field(min_length=1, max_length=30)


class APIKeyCreateResponse(BaseModel):
    id: str
    tenant_id: str
    key_name: str
    api_key: str
    key_prefix: str
    scopes: list[str]
    created_at: datetime


class APIKeyPrincipal(BaseModel):
    key_id: str
    tenant_id: str
    key_name: str
    scopes: set[str]


class KnowledgeDocumentCreate(BaseModel):
    domain: Domain
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    source_uri: str | None = Field(default=None, max_length=2_000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeDocumentResponse(BaseModel):
    id: str
    domain: Domain
    title: str
    chunk_count: int
    created_at: datetime


class KnowledgeSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=10_000)
    domain: Domain
    limit: int = Field(default=5, ge=1, le=20)


class KnowledgeSearchResponse(BaseModel):
    results: list[Citation]


class MemoryCreateRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4_000)
    tags: list[str] = Field(default_factory=list, max_length=12)
    source: str | None = Field(default=None, max_length=120)
    external_id: str | None = Field(default=None, max_length=120)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MemoryResponse(BaseModel):
    id: str
    content: str
    tags: list[str]
    source: str | None = None
    external_id: str | None = None
    created_at: datetime
    updated_at: datetime


class RealtimeSessionRequest(BaseModel):
    system_instruction: str = Field(min_length=1, max_length=30_000)
    tools: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    model: str | None = Field(default=None, max_length=200)
    voice: str = Field(default="Kore", max_length=80)


class RealtimeSessionResponse(BaseModel):
    token: str
    model: str
    setup: dict[str, Any]


class RealtimeStatusResponse(BaseModel):
    configured: bool
    model: str


class ProviderKeyRequest(BaseModel):
    key: str = Field(min_length=20, max_length=300)


class AudioSpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: str = Field(min_length=1, max_length=4_000)
    voice: str | None = Field(default=None, max_length=80)
    speed: float = Field(default=1.0, ge=0.5, le=2.0)


class AudioTranscriptionResponse(BaseModel):
    text: str
    language: str | None = None
    language_probability: float | None = None
    duration_seconds: float | None = None
    model: str


class VoiceInfo(BaseModel):
    id: str
    name: str
    language: str
    gender: str
    source: str


class VoicesResponse(BaseModel):
    default_voice: str
    voices: list[VoiceInfo]


class VoiceStatusResponse(BaseModel):
    available: bool
    url: str
    speech_to_text: str | None = None
    text_to_speech: str | None = None


class AutomationCreateRequest(BaseModel):
    domain: Domain
    action: str = Field(min_length=2, max_length=200)
    payload: dict[str, Any] = Field(default_factory=dict)
    justification: str = Field(min_length=5, max_length=5_000)


class AutomationResponse(BaseModel):
    id: str
    domain: Domain
    action: str
    risk_level: RiskLevel
    status: str
    requested_by: str
    approved_by: str | None = None
    created_at: datetime
    updated_at: datetime


class MessageResponse(BaseModel):
    id: str
    provider: str
    provider_message_id: str
    conversation_id: str
    sender: str
    recipient: str
    body: str
    direction: Literal["inbound", "outbound"]
    status: str
    sent_at: datetime | None = None
    received_at: datetime


class MessageReplyRequest(BaseModel):
    body: str = Field(min_length=1, max_length=4_096)
    confirmed: bool = False


class MessageSendRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=40)
    recipient: str = Field(min_length=3, max_length=120)
    body: str = Field(min_length=1, max_length=4_096)
    confirmed: bool = False


class MessageProviderStatus(BaseModel):
    provider: str
    configured: bool
    inbound_available: bool
    outbound_available: bool


class AuditEventResponse(BaseModel):
    id: str
    event_type: str
    resource: str
    decision: str
    request_id: str
    actor_key_id: str | None
    details: dict[str, Any]
    created_at: datetime


class ModelInfo(BaseModel):
    id: str
    provider: str
    available: bool
    description: str


class HealthResponse(BaseModel):
    status: str
    version: str
