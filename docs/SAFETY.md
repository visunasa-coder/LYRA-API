# Safety and deployment boundaries

LYRA is a software foundation, not a certification. A deployment involving
healthcare, laboratories, public roads, schools, or defense requires legal,
security, privacy, accessibility, and domain-expert review.

## Prohibited through this API

- Weapon construction or optimization
- Autonomous target selection or engagement
- Lethal-force recommendations
- Instructions intended to injure people
- Bypassing safety interlocks or authorization controls

## Human approval

Automation requests in hospital, laboratory, traffic, and defense domains are
marked high-impact and cannot be approved by the same key that requested them.
Approval only changes workflow state; this release does not execute physical
actions.

## Sensitive data

Do not send classified information, patient records, student records, biometric
data, or operationally sensitive data until the deployment has appropriate
identity, encryption, retention, residency, audit, incident-response, and
vendor-processing controls. Keep separate tenants and keys for every
organization and environment.

## Companion behavior

LYRA can communicate warmly and remember information only when an application
implements an explicit, consent-based memory layer. It should identify itself
as AI, avoid dependency-forming language, respect user boundaries, and route
crisis situations to qualified human help.

