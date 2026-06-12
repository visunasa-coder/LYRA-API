# Architecture

## Design rules

1. Clients depend on LYRA's `/v1` contract, never directly on model vendors.
2. Every protected resource belongs to a tenant.
3. Model output is advisory; high-impact actions use a separate approval flow.
4. Prompts and retrieved text are not written to audit logs by default.
5. Provider, storage, retrieval, identity, and policy layers are replaceable.

## Upgrade path

The local release uses SQLite and an in-process rate limiter. Production
deployment should replace these behind the existing service boundaries:

- PostgreSQL for transactional records and row-level tenant controls
- A vector store for semantic retrieval
- Redis or an API gateway for distributed rate limits
- OIDC/OAuth 2.1 identity with short-lived tokens
- A queue and isolated workers for approved automations
- OpenTelemetry traces, metrics, and centralized immutable audit storage
- A secrets manager or hardware-backed key service

Domain-specific applications should remain separate services or packages. They
should call LYRA through scoped service accounts, and each domain should have
its own data retention and access policy.

## Model quality

Accuracy comes from measurable controls rather than personality wording:

- Curated tenant knowledge with source identifiers
- Retrieval evaluation and citation checks
- Domain-specific validation suites
- Model comparison and fallback routing
- Confidence and uncertainty reporting
- Human review for consequential decisions
- Monitoring for drift, latency, cost, and policy failures

Human-like conversation is implemented as a transparent communication style.
LYRA must not claim consciousness, manipulate attachment, or hide that it is
software.

