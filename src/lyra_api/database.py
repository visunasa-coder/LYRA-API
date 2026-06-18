import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from lyra_api.schemas import APIKeyPrincipal


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS tenants (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS api_keys (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    key_hash TEXT NOT NULL UNIQUE,
                    key_prefix TEXT NOT NULL,
                    scopes_json TEXT NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
                );

                CREATE TABLE IF NOT EXISTS audit_events (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT,
                    actor_key_id TEXT,
                    event_type TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    details_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_audit_tenant_created
                ON audit_events(tenant_id, created_at DESC);

                CREATE TABLE IF NOT EXISTS knowledge_documents (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    title TEXT NOT NULL,
                    source_uri TEXT,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
                );

                CREATE TABLE IF NOT EXISTS knowledge_chunks (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    FOREIGN KEY (document_id)
                        REFERENCES knowledge_documents(id) ON DELETE CASCADE,
                    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_tenant_domain
                ON knowledge_chunks(tenant_id, domain);

                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tags_json TEXT NOT NULL,
                    source TEXT,
                    external_id TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
                    UNIQUE (tenant_id, source, external_id)
                );

                CREATE INDEX IF NOT EXISTS idx_memories_tenant_updated
                ON memories(tenant_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS automation_requests (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    domain TEXT NOT NULL,
                    action TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    justification TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    status TEXT NOT NULL,
                    requested_by TEXT NOT NULL,
                    approved_by TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (tenant_id) REFERENCES tenants(id)
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    provider_message_id TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    sender TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    body TEXT NOT NULL,
                    direction TEXT NOT NULL,
                    status TEXT NOT NULL,
                    sent_at TEXT,
                    received_at TEXT NOT NULL,
                    raw_json TEXT NOT NULL,
                    FOREIGN KEY (tenant_id) REFERENCES tenants(id),
                    UNIQUE (tenant_id, provider, provider_message_id)
                );

                CREATE INDEX IF NOT EXISTS idx_messages_tenant_received
                ON messages(tenant_id, received_at DESC);

                CREATE TABLE IF NOT EXISTS translation_benchmarks (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT,
                    provider TEXT NOT NULL,
                    source_lang TEXT NOT NULL,
                    target_lang TEXT NOT NULL,
                    sample_name TEXT NOT NULL,
                    latency_ms REAL NOT NULL,
                    success INTEGER NOT NULL,
                    error TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_translation_benchmarks_created
                ON translation_benchmarks(created_at DESC);

                CREATE TABLE IF NOT EXISTS meeting_transcripts (
                    id TEXT PRIMARY KEY,
                    meeting_id TEXT NOT NULL,
                    speaker TEXT NOT NULL,
                    source_lang TEXT NOT NULL,
                    target_lang TEXT NOT NULL,
                    original TEXT NOT NULL,
                    translated TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    error TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_meeting_transcripts_meeting_time
                ON meeting_transcripts(meeting_id, timestamp ASC);
                """
            )

    def ping(self) -> bool:
        with self.connect() as connection:
            result = connection.execute("SELECT 1").fetchone()
        return result is not None and result[0] == 1

    def get_or_create_tenant(self, name: str) -> str:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT id FROM tenants WHERE name = ?", (name,)
            ).fetchone()
            if row:
                return str(row["id"])

            tenant_id = str(uuid4())
            connection.execute(
                "INSERT INTO tenants (id, name, created_at) VALUES (?, ?, ?)",
                (tenant_id, name, utc_now()),
            )
            return tenant_id

    def insert_api_key(
        self,
        *,
        tenant_id: str,
        name: str,
        key_hash: str,
        key_prefix: str,
        scopes: list[str],
    ) -> dict[str, Any]:
        key_id = str(uuid4())
        created_at = utc_now()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO api_keys (
                    id, tenant_id, name, key_hash, key_prefix,
                    scopes_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key_id,
                    tenant_id,
                    name,
                    key_hash,
                    key_prefix,
                    json.dumps(sorted(set(scopes))),
                    created_at,
                ),
            )
        return {
            "id": key_id,
            "tenant_id": tenant_id,
            "name": name,
            "key_prefix": key_prefix,
            "scopes": sorted(set(scopes)),
            "created_at": created_at,
        }

    def authenticate_api_key(self, key_hash: str) -> APIKeyPrincipal | None:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT id, tenant_id, name, scopes_json
                FROM api_keys
                WHERE key_hash = ? AND revoked = 0
                """,
                (key_hash,),
            ).fetchone()
        if row is None:
            return None
        return APIKeyPrincipal(
            key_id=row["id"],
            tenant_id=row["tenant_id"],
            key_name=row["name"],
            scopes=set(json.loads(row["scopes_json"])),
        )

    def insert_audit_event(
        self,
        *,
        tenant_id: str | None,
        actor_key_id: str | None,
        event_type: str,
        resource: str,
        decision: str,
        request_id: str,
        details: dict[str, Any],
    ) -> str:
        event_id = str(uuid4())
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO audit_events (
                    id, tenant_id, actor_key_id, event_type, resource,
                    decision, request_id, details_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    tenant_id,
                    actor_key_id,
                    event_type,
                    resource,
                    decision,
                    request_id,
                    json.dumps(details, separators=(",", ":"), default=str),
                    utc_now(),
                ),
            )
        return event_id

    def list_audit_events(
        self, tenant_id: str, limit: int
    ) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM audit_events
                WHERE tenant_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (tenant_id, limit),
            ).fetchall()
        return [
            {
                **dict(row),
                "details": json.loads(row["details_json"]),
            }
            for row in rows
        ]

    def insert_document(
        self,
        *,
        tenant_id: str,
        domain: str,
        title: str,
        source_uri: str | None,
        metadata: dict[str, Any],
        chunks: list[str],
    ) -> dict[str, Any]:
        document_id = str(uuid4())
        created_at = utc_now()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO knowledge_documents (
                    id, tenant_id, domain, title, source_uri,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    tenant_id,
                    domain,
                    title,
                    source_uri,
                    json.dumps(metadata, separators=(",", ":"), default=str),
                    created_at,
                ),
            )
            connection.executemany(
                """
                INSERT INTO knowledge_chunks (
                    id, document_id, tenant_id, domain, chunk_index, content
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        str(uuid4()),
                        document_id,
                        tenant_id,
                        domain,
                        index,
                        content,
                    )
                    for index, content in enumerate(chunks)
                ],
            )
        return {
            "id": document_id,
            "domain": domain,
            "title": title,
            "chunk_count": len(chunks),
            "created_at": created_at,
        }

    def list_chunks(
        self, tenant_id: str, domain: str, maximum: int = 500
    ) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    c.id, c.document_id, c.chunk_index, c.content,
                    d.title, d.source_uri
                FROM knowledge_chunks c
                JOIN knowledge_documents d ON d.id = c.document_id
                WHERE c.tenant_id = ? AND c.domain = ?
                ORDER BY d.created_at DESC, c.chunk_index ASC
                LIMIT ?
                """,
                (tenant_id, domain, maximum),
            ).fetchall()
        return [dict(row) for row in rows]

    def upsert_memory(
        self,
        *,
        tenant_id: str,
        content: str,
        tags: list[str],
        source: str | None = None,
        external_id: str | None = None,
        created_at: str | None = None,
        updated_at: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        clean_tags = sorted({tag.strip().lower() for tag in tags if tag.strip()})[:12]
        if source and external_id:
            with self.connect() as connection:
                existing = connection.execute(
                    """
                    SELECT id, created_at FROM memories
                    WHERE tenant_id = ? AND source = ? AND external_id = ?
                    """,
                    (tenant_id, source, external_id),
                ).fetchone()
                if existing:
                    connection.execute(
                        """
                        UPDATE memories
                        SET content = ?, tags_json = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            content,
                            json.dumps(clean_tags),
                            updated_at or now,
                            existing["id"],
                        ),
                    )
                    memory_id = str(existing["id"])
                else:
                    memory_id = str(uuid4())
                    connection.execute(
                        """
                        INSERT INTO memories (
                            id, tenant_id, content, tags_json, source,
                            external_id, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            memory_id,
                            tenant_id,
                            content,
                            json.dumps(clean_tags),
                            source,
                            external_id,
                            created_at or now,
                            updated_at or now,
                        ),
                    )
        else:
            memory_id = str(uuid4())
            with self.connect() as connection:
                connection.execute(
                    """
                    INSERT INTO memories (
                        id, tenant_id, content, tags_json, source,
                        external_id, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        memory_id,
                        tenant_id,
                        content,
                        json.dumps(clean_tags),
                        source,
                        external_id,
                        created_at or now,
                        updated_at or now,
                    ),
                )
        return self.get_memory(tenant_id, memory_id)

    def get_memory(self, tenant_id: str, memory_id: str) -> dict[str, Any]:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM memories WHERE tenant_id = ? AND id = ?",
                (tenant_id, memory_id),
            ).fetchone()
        if row is None:
            raise KeyError(memory_id)
        return {
            **dict(row),
            "tags": json.loads(row["tags_json"]),
        }

    def list_memories(
        self, tenant_id: str, query: str, limit: int
    ) -> list[dict[str, Any]]:
        clean_query = query.strip().replace("%", "").replace("_", "")
        with self.connect() as connection:
            if clean_query:
                pattern = f"%{clean_query}%"
                rows = connection.execute(
                    """
                    SELECT * FROM memories
                    WHERE tenant_id = ? AND (content LIKE ? OR tags_json LIKE ?)
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (tenant_id, pattern, pattern, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM memories
                    WHERE tenant_id = ?
                    ORDER BY updated_at DESC
                    LIMIT ?
                    """,
                    (tenant_id, limit),
                ).fetchall()
        return [
            {**dict(row), "tags": json.loads(row["tags_json"])}
            for row in rows
        ]

    def delete_memory(self, tenant_id: str, memory_id: str) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM memories WHERE tenant_id = ? AND id = ?",
                (tenant_id, memory_id),
            )
        return cursor.rowcount > 0

    def delete_memory_by_source(
        self, tenant_id: str, source: str, external_id: str
    ) -> bool:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                DELETE FROM memories
                WHERE tenant_id = ? AND source = ? AND external_id = ?
                """,
                (tenant_id, source, external_id),
            )
        return cursor.rowcount > 0

    def insert_automation(
        self,
        *,
        tenant_id: str,
        domain: str,
        action: str,
        payload: dict[str, Any],
        justification: str,
        risk_level: str,
        requested_by: str,
    ) -> dict[str, Any]:
        automation_id = str(uuid4())
        now = utc_now()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO automation_requests (
                    id, tenant_id, domain, action, payload_json,
                    justification, risk_level, status, requested_by,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending_approval', ?, ?, ?)
                """,
                (
                    automation_id,
                    tenant_id,
                    domain,
                    action,
                    json.dumps(payload, separators=(",", ":"), default=str),
                    justification,
                    risk_level,
                    requested_by,
                    now,
                    now,
                ),
            )
        return self.get_automation(tenant_id, automation_id)

    def get_automation(
        self, tenant_id: str, automation_id: str
    ) -> dict[str, Any]:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT * FROM automation_requests
                WHERE tenant_id = ? AND id = ?
                """,
                (tenant_id, automation_id),
            ).fetchone()
        if row is None:
            raise KeyError(automation_id)
        return dict(row)

    def approve_automation(
        self, tenant_id: str, automation_id: str, approved_by: str
    ) -> dict[str, Any]:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT requested_by, status FROM automation_requests
                WHERE tenant_id = ? AND id = ?
                """,
                (tenant_id, automation_id),
            ).fetchone()
            if row is None:
                raise KeyError(automation_id)
            if row["requested_by"] == approved_by:
                raise PermissionError(
                    "The requester cannot approve the same automation."
                )
            if row["status"] != "pending_approval":
                raise ValueError("Only pending automations can be approved.")

            connection.execute(
                """
                UPDATE automation_requests
                SET status = 'approved', approved_by = ?, updated_at = ?
                WHERE tenant_id = ? AND id = ?
                """,
                (approved_by, utc_now(), tenant_id, automation_id),
            )
        return self.get_automation(tenant_id, automation_id)

    def upsert_message(
        self,
        *,
        tenant_id: str,
        provider: str,
        provider_message_id: str,
        conversation_id: str,
        sender: str,
        recipient: str,
        body: str,
        direction: str,
        status: str,
        sent_at: str | None = None,
        received_at: str | None = None,
        raw: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        message_id = str(uuid4())
        received = received_at or utc_now()
        with self.connect() as connection:
            existing = connection.execute(
                """
                SELECT id FROM messages
                WHERE tenant_id = ? AND provider = ? AND provider_message_id = ?
                """,
                (tenant_id, provider, provider_message_id),
            ).fetchone()
            if existing:
                message_id = str(existing["id"])
                connection.execute(
                    """
                    UPDATE messages
                    SET conversation_id = ?, sender = ?, recipient = ?, body = ?,
                        direction = ?, status = ?, sent_at = ?, received_at = ?,
                        raw_json = ?
                    WHERE id = ?
                    """,
                    (
                        conversation_id,
                        sender,
                        recipient,
                        body,
                        direction,
                        status,
                        sent_at,
                        received,
                        json.dumps(raw or {}, separators=(",", ":"), default=str),
                        message_id,
                    ),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO messages (
                        id, tenant_id, provider, provider_message_id,
                        conversation_id, sender, recipient, body, direction,
                        status, sent_at, received_at, raw_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        message_id,
                        tenant_id,
                        provider,
                        provider_message_id,
                        conversation_id,
                        sender,
                        recipient,
                        body,
                        direction,
                        status,
                        sent_at,
                        received,
                        json.dumps(raw or {}, separators=(",", ":"), default=str),
                    ),
                )
        return self.get_message(tenant_id, message_id)

    def get_message(self, tenant_id: str, message_id: str) -> dict[str, Any]:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM messages WHERE tenant_id = ? AND id = ?",
                (tenant_id, message_id),
            ).fetchone()
        if row is None:
            raise KeyError(message_id)
        return {**dict(row), "raw": json.loads(row["raw_json"])}

    def list_messages(
        self,
        tenant_id: str,
        *,
        provider: str | None = None,
        query: str = "",
        limit: int = 20,
    ) -> list[dict[str, Any]]:
        clauses = ["tenant_id = ?"]
        parameters: list[Any] = [tenant_id]
        if provider:
            clauses.append("provider = ?")
            parameters.append(provider)
        clean_query = query.strip().replace("%", "").replace("_", "")
        if clean_query:
            clauses.append("(body LIKE ? OR sender LIKE ? OR recipient LIKE ?)")
            pattern = f"%{clean_query}%"
            parameters.extend([pattern, pattern, pattern])
        parameters.append(limit)
        with self.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT * FROM messages
                WHERE {' AND '.join(clauses)}
                ORDER BY COALESCE(sent_at, received_at) DESC
                LIMIT ?
                """,
                parameters,
            ).fetchall()
        return [
            {**dict(row), "raw": json.loads(row["raw_json"])}
            for row in rows
        ]

    def insert_translation_benchmark(
        self,
        *,
        tenant_id: str | None,
        provider: str,
        source_lang: str,
        target_lang: str,
        sample_name: str,
        latency_ms: float,
        success: bool,
        error: str | None = None,
    ) -> dict[str, Any]:
        benchmark_id = str(uuid4())
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO translation_benchmarks (
                    id, tenant_id, provider, source_lang, target_lang,
                    sample_name, latency_ms, success, error, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    benchmark_id,
                    tenant_id,
                    provider,
                    source_lang,
                    target_lang,
                    sample_name,
                    latency_ms,
                    int(success),
                    error,
                    utc_now(),
                ),
            )
        return {
            "id": benchmark_id,
            "tenant_id": tenant_id,
            "provider": provider,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "sample_name": sample_name,
            "latency_ms": latency_ms,
            "success": success,
            "error": error,
        }

    def insert_meeting_transcript(
        self,
        *,
        meeting_id: str,
        speaker: str,
        source_lang: str,
        target_lang: str,
        original: str,
        translated: str,
        provider: str,
        timestamp: str,
        error: str | None,
    ) -> dict[str, Any]:
        event_id = str(uuid4())
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO meeting_transcripts (
                    id, meeting_id, speaker, source_lang, target_lang,
                    original, translated, provider, timestamp, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    meeting_id,
                    speaker,
                    source_lang,
                    target_lang,
                    original,
                    translated,
                    provider,
                    timestamp,
                    error,
                ),
            )
        return {
            "id": event_id,
            "meeting_id": meeting_id,
            "speaker": speaker,
            "source_lang": source_lang,
            "target_lang": target_lang,
            "original": original,
            "translated": translated,
            "provider": provider,
            "timestamp": timestamp,
            "error": error,
        }

    def list_meeting_transcript(self, meeting_id: str) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT id, meeting_id, speaker, source_lang, target_lang,
                       original, translated, provider, timestamp, error
                FROM meeting_transcripts
                WHERE meeting_id = ?
                ORDER BY timestamp ASC, id ASC
                """,
                (meeting_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def delete_meeting_transcript(self, meeting_id: str) -> int:
        with self.connect() as connection:
            cursor = connection.execute(
                "DELETE FROM meeting_transcripts WHERE meeting_id = ?",
                (meeting_id,),
            )
        return cursor.rowcount

    def benchmark_summary(self, limit: int = 100) -> dict[str, Any]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT provider, source_lang, target_lang, sample_name,
                       latency_ms, success, error, created_at
                FROM translation_benchmarks
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        benchmarks = [dict(row) for row in rows]
        if not benchmarks:
            return {
                "count": 0,
                "average_latency_ms": 0,
                "failure_rate": 0,
                "providers": [],
                "benchmarks": [],
            }
        total = len(benchmarks)
        failures = sum(1 for item in benchmarks if not item["success"])
        provider_groups: dict[str, list[float]] = {}
        for item in benchmarks:
            provider_groups.setdefault(item["provider"], []).append(
                float(item["latency_ms"])
            )
        providers = [
            {
                "provider": provider,
                "average_latency_ms": round(sum(values) / len(values), 2),
                "runs": len(values),
            }
            for provider, values in sorted(provider_groups.items())
        ]
        return {
            "count": total,
            "average_latency_ms": round(
                sum(item["latency_ms"] for item in benchmarks) / total,
                2,
            ),
            "failure_rate": round(failures / total, 4),
            "providers": providers,
            "benchmarks": benchmarks,
        }

    def purge_older_than(self, *, cutoff_iso: str) -> dict[str, int]:
        with self.connect() as connection:
            result = {}
            for table in (
                "audit_events",
                "automation_requests",
                "messages",
                "translation_benchmarks",
            ):
                cursor = connection.execute(
                    f"DELETE FROM {table} WHERE created_at < ?",
                    (cutoff_iso,),
                )
                result[table] = cursor.rowcount
        return result

    def export_tenant_data(self, tenant_id: str) -> dict[str, Any]:
        with self.connect() as connection:
            rows = {
                "api_keys": [
                    dict(row)
                    for row in connection.execute(
                        "SELECT id, name, key_prefix, scopes_json, created_at "
                        "FROM api_keys WHERE tenant_id = ?",
                        (tenant_id,),
                    ).fetchall()
                ],
                "audit_events": [
                    dict(row)
                    for row in connection.execute(
                        "SELECT * FROM audit_events WHERE tenant_id = ?",
                        (tenant_id,),
                    ).fetchall()
                ],
                "memories": [
                    dict(row)
                    for row in connection.execute(
                        "SELECT * FROM memories WHERE tenant_id = ?",
                        (tenant_id,),
                    ).fetchall()
                ],
                "messages": [
                    dict(row)
                    for row in connection.execute(
                        "SELECT * FROM messages WHERE tenant_id = ?",
                        (tenant_id,),
                    ).fetchall()
                ],
                "translation_benchmarks": [
                    dict(row)
                    for row in connection.execute(
                        "SELECT * FROM translation_benchmarks WHERE tenant_id = ?",
                        (tenant_id,),
                    ).fetchall()
                ],
            }
        return rows

    def delete_tenant_data(self, tenant_id: str) -> dict[str, int]:
        with self.connect() as connection:
            counts = {}
            for table in (
                "api_keys",
                "audit_events",
                "knowledge_chunks",
                "knowledge_documents",
                "memories",
                "automation_requests",
                "messages",
                "translation_benchmarks",
            ):
                cursor = connection.execute(
                    f"DELETE FROM {table} WHERE tenant_id = ?",
                    (tenant_id,),
                )
                counts[table] = cursor.rowcount
            connection.execute("DELETE FROM tenants WHERE id = ?", (tenant_id,))
        return counts
