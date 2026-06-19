from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from cryptography.fernet import Fernet

from lyra_api.config import Settings
from lyra_api.healthos.models import HealthUser


TOKEN_PATTERN = re.compile(r"[A-Za-z0-9]{2,}")


class HealthDataCipher:
    def __init__(self, settings: Settings):
        secret = (
            settings.healthos_encryption_key
            or settings.healthos_jwt_secret
            or settings.key_hash_secret
        ).get_secret_value()
        raw_key = secret.encode("utf-8")
        try:
            self._fernet = Fernet(raw_key)
        except Exception:
            digest = hashlib.sha256(raw_key).digest()
            self._fernet = Fernet(base64.urlsafe_b64encode(digest))
        self._hmac_key = hashlib.sha256(raw_key + b":healthos-search").digest()

    def encrypt_text(self, value: str | None) -> str:
        return self._fernet.encrypt((value or "").encode("utf-8")).decode("utf-8")

    def decrypt_text(self, value: str | None) -> str:
        if not value:
            return ""
        return self._fernet.decrypt(value.encode("utf-8")).decode("utf-8")

    def encrypt_json(self, value: Any) -> str:
        return self.encrypt_text(json.dumps(value, separators=(",", ":"), default=str))

    def decrypt_json(self, value: str | None, default: Any = None) -> Any:
        if not value:
            return default
        return json.loads(self.decrypt_text(value))

    def search_tokens(self, *values: Any) -> str:
        tokens: set[str] = set()
        for value in values:
            for token in TOKEN_PATTERN.findall(str(value).casefold()):
                digest = hmac.new(
                    self._hmac_key,
                    token.encode("utf-8"),
                    hashlib.sha256,
                ).hexdigest()
                tokens.add(digest)
        return " ".join(sorted(tokens))

    def has_search_match(self, token_blob: str, query: str) -> bool:
        if not query.strip():
            return True
        wanted = set(self.search_tokens(query).split())
        available = set((token_blob or "").split())
        return bool(wanted & available)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        210_000,
    ).hex()
    return f"pbkdf2_sha256$210000${salt}${digest}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt.encode("utf-8"),
            int(rounds),
        ).hex()
    except Exception:
        return False
    return hmac.compare_digest(digest, expected)


@dataclass(frozen=True, slots=True)
class HealthTokenPayload:
    sub: str
    tenant_id: str
    role: str
    email: str


class HealthJWTService:
    def __init__(self, settings: Settings):
        secret = (
            settings.healthos_jwt_secret or settings.key_hash_secret
        ).get_secret_value()
        self._secret = (
            secret
            if len(secret.encode("utf-8")) >= 32
            else hashlib.sha256(secret.encode("utf-8")).hexdigest()
        )
        self._minutes = settings.healthos_access_token_minutes
        self._algorithm = "HS256"

    def issue_access_token(self, user: HealthUser) -> str:
        now = datetime.now(UTC)
        payload = {
            "sub": user.id,
            "tenant_id": user.tenant_id,
            "role": user.role,
            "email": user.email,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=self._minutes)).timestamp()),
            "iss": "lyra-healthos",
        }
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    def decode(self, token: str) -> HealthTokenPayload:
        payload = jwt.decode(
            token,
            self._secret,
            algorithms=[self._algorithm],
            issuer="lyra-healthos",
        )
        return HealthTokenPayload(
            sub=str(payload["sub"]),
            tenant_id=str(payload["tenant_id"]),
            role=str(payload["role"]),
            email=str(payload["email"]),
        )


def hash_session_token(token: str, settings: Settings) -> str:
    key = settings.key_hash_secret.get_secret_value().encode("utf-8")
    return hmac.new(key, token.encode("utf-8"), hashlib.sha256).hexdigest()
