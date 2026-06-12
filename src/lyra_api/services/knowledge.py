import re
from collections import Counter
from math import sqrt

from lyra_api.database import Database
from lyra_api.schemas import Citation, Domain


TOKEN_PATTERN = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{1,}")
STOP_WORDS = {
    "about",
    "after",
    "also",
    "and",
    "are",
    "been",
    "before",
    "for",
    "from",
    "have",
    "into",
    "that",
    "the",
    "their",
    "this",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "with",
}


def tokenize(text: str) -> Counter[str]:
    return Counter(
        token
        for token in (match.group(0).lower() for match in TOKEN_PATTERN.finditer(text))
        if token not in STOP_WORDS
    )


def cosine_similarity(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    dot_product = sum(value * right.get(token, 0) for token, value in left.items())
    left_norm = sqrt(sum(value * value for value in left.values()))
    right_norm = sqrt(sum(value * value for value in right.values()))
    return dot_product / (left_norm * right_norm) if left_norm and right_norm else 0.0


class KnowledgeService:
    def __init__(self, database: Database):
        self.database = database

    def chunk_text(
        self, content: str, chunk_size: int = 1_200, overlap: int = 150
    ) -> list[str]:
        normalized = re.sub(r"\r\n?", "\n", content).strip()
        paragraphs = [part.strip() for part in normalized.split("\n\n") if part.strip()]
        chunks: list[str] = []
        current = ""

        for paragraph in paragraphs:
            if len(paragraph) > chunk_size:
                if current:
                    chunks.append(current)
                    current = ""
                start = 0
                while start < len(paragraph):
                    end = min(start + chunk_size, len(paragraph))
                    chunks.append(paragraph[start:end].strip())
                    if end == len(paragraph):
                        break
                    start = max(end - overlap, start + 1)
                continue

            candidate = f"{current}\n\n{paragraph}".strip()
            if current and len(candidate) > chunk_size:
                chunks.append(current)
                prefix = current[-overlap:].strip()
                current = f"{prefix}\n\n{paragraph}".strip()
            else:
                current = candidate

        if current:
            chunks.append(current)
        return chunks or [normalized]

    def add_document(
        self,
        *,
        tenant_id: str,
        domain: Domain,
        title: str,
        content: str,
        source_uri: str | None,
        metadata: dict,
    ) -> dict:
        return self.database.insert_document(
            tenant_id=tenant_id,
            domain=domain.value,
            title=title,
            source_uri=source_uri,
            metadata=metadata,
            chunks=self.chunk_text(content),
        )

    def search(
        self, *, tenant_id: str, domain: Domain, query: str, limit: int
    ) -> list[Citation]:
        query_tokens = tokenize(query)
        scored: list[tuple[float, dict]] = []
        for chunk in self.database.list_chunks(tenant_id, domain.value):
            score = cosine_similarity(query_tokens, tokenize(chunk["content"]))
            if score > 0:
                scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)

        return [
            Citation(
                reference=f"K{index}",
                document_id=chunk["document_id"],
                title=chunk["title"],
                excerpt=chunk["content"][:700],
                score=round(score, 4),
            )
            for index, (score, chunk) in enumerate(scored[:limit], start=1)
        ]

