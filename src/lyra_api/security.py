import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

from lyra_api.config import Settings
from lyra_api.database import Database
from lyra_api.schemas import APIKeyCreateResponse, APIKeyPrincipal


ALL_SCOPES = {
    "chat:write",
    "knowledge:read",
    "knowledge:write",
    "memory:read",
    "memory:write",
    "provider:write",
    "realtime:write",
    "audio:read",
    "audio:write",
    "automation:write",
    "automation:approve",
    "message:read",
    "message:write",
    "audit:read",
    "healthos:admin",
    "healthos:read",
    "healthos:write",
}


class APIKeyService:
    def __init__(self, database: Database, settings: Settings):
        self.database = database
        self.secret = settings.key_hash_secret.get_secret_value().encode("utf-8")
        self._auth_cache_seconds = 30.0
        self._auth_cache: dict[str, tuple[float, APIKeyPrincipal]] = {}
        self._auth_cache_lock = threading.Lock()

    def hash_key(self, raw_key: str) -> str:
        return hmac.new(
            self.secret, raw_key.encode("utf-8"), hashlib.sha256
        ).hexdigest()

    def create_key(
        self, *, tenant_name: str, key_name: str, scopes: list[str]
    ) -> APIKeyCreateResponse:
        invalid_scopes = sorted(set(scopes) - ALL_SCOPES)
        if invalid_scopes:
            raise ValueError(f"Unknown scopes: {', '.join(invalid_scopes)}")

        tenant_id = self.database.get_or_create_tenant(tenant_name.strip())
        raw_key = f"lyra_sk_{secrets.token_urlsafe(32)}"
        key_prefix = raw_key[:16]
        record = self.database.insert_api_key(
            tenant_id=tenant_id,
            name=key_name.strip(),
            key_hash=self.hash_key(raw_key),
            key_prefix=key_prefix,
            scopes=scopes,
        )
        return APIKeyCreateResponse(
            id=record["id"],
            tenant_id=record["tenant_id"],
            key_name=record["name"],
            api_key=raw_key,
            key_prefix=record["key_prefix"],
            scopes=record["scopes"],
            created_at=record["created_at"],
        )

    def authenticate(self, raw_key: str) -> APIKeyPrincipal | None:
        key_hash = self.hash_key(raw_key)
        now = time.monotonic()
        with self._auth_cache_lock:
            cached = self._auth_cache.get(key_hash)
            if cached and cached[0] > now:
                return cached[1]
            if cached:
                self._auth_cache.pop(key_hash, None)

        principal = self.database.authenticate_api_key(key_hash)
        if principal is not None:
            with self._auth_cache_lock:
                self._auth_cache[key_hash] = (
                    now + self._auth_cache_seconds,
                    principal,
                )
        return principal


class RateLimiter:
    def __init__(self, requests_per_minute: int):
        self.requests_per_minute = requests_per_minute
        self._requests: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, identity: str) -> bool:
        now = time.monotonic()
        cutoff = now - 60.0
        with self._lock:
            timestamps = self._requests[identity]
            while timestamps and timestamps[0] < cutoff:
                timestamps.popleft()
            if len(timestamps) >= self.requests_per_minute:
                return False
            timestamps.append(now)
            return True


def constant_time_equal(provided: str, expected: str) -> bool:
    return hmac.compare_digest(
        provided.encode("utf-8"), expected.encode("utf-8")
    )
