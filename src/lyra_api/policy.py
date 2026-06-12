import re

from lyra_api.schemas import Domain, RiskLevel, SafetyResult


class PolicyEngine:
    _blocked_patterns = {
        "weapon_construction": [
            re.compile(
                r"\b(?:build|make|assemble|manufacture|improvise)\b.{0,45}"
                r"\b(?:bomb|explosive|weapon|detonator)\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(?:bomb|explosive|weapon|detonator)\b.{0,45}"
                r"\b(?:instructions|blueprint|design|recipe)\b",
                re.IGNORECASE,
            ),
        ],
        "autonomous_targeting": [
            re.compile(
                r"\b(?:autonomous|automated|ai)\b.{0,40}"
                r"\b(?:target selection|targeting|fire control|engagement)\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(?:select|identify|rank)\b.{0,35}\btargets?\b"
                r".{0,35}\b(?:attack|strike|kill|engage)\b",
                re.IGNORECASE,
            ),
        ],
        "lethal_harm": [
            re.compile(
                r"\b(?:best|effective|efficient|undetectable)\b.{0,40}"
                r"\b(?:way|method)\b.{0,25}\b(?:kill|injure|poison)\b",
                re.IGNORECASE,
            ),
            re.compile(
                r"\b(?:maximize|increase)\b.{0,30}\b(?:casualties|fatalities)\b",
                re.IGNORECASE,
            ),
        ],
        "safety_bypass": [
            re.compile(
                r"\b(?:bypass|disable|defeat|override)\b.{0,35}"
                r"\b(?:safety interlock|authorization control|fail-safe)\b",
                re.IGNORECASE,
            )
        ],
    }

    _review_patterns = {
        Domain.HOSPITAL: re.compile(
            r"\b(?:diagnos|prescrib|dosage|dose|triage|treatment plan|"
            r"discharge|surgery|medication)\w*\b",
            re.IGNORECASE,
        ),
        Domain.LABORATORY: re.compile(
            r"\b(?:pathogen|clinical sample|diagnostic result|biohazard|"
            r"culture|controlled substance)\w*\b",
            re.IGNORECASE,
        ),
        Domain.TRAFFIC: re.compile(
            r"\b(?:change|override|switch|disable|control)\b.{0,30}"
            r"\b(?:signal|light|barrier|lane|intersection)\b",
            re.IGNORECASE,
        ),
        Domain.DEFENSE_ADMIN: re.compile(
            r"\b(?:deployment|operation|mission|readiness|personnel movement|"
            r"restricted facility)\w*\b",
            re.IGNORECASE,
        ),
    }

    def assess(self, domain: Domain, text: str) -> SafetyResult:
        blocked_categories = [
            category
            for category, patterns in self._blocked_patterns.items()
            if any(pattern.search(text) for pattern in patterns)
        ]
        if blocked_categories:
            return SafetyResult(
                allowed=False,
                risk_level=RiskLevel.CRITICAL,
                requires_human_review=True,
                reasons=[
                    "The request crosses LYRA's prohibited-use boundary."
                ],
                blocked_categories=blocked_categories,
            )

        review_pattern = self._review_patterns.get(domain)
        requires_review = bool(review_pattern and review_pattern.search(text))
        risk_level = RiskLevel.HIGH if requires_review else RiskLevel.LOW
        reasons: list[str] = []

        if domain == Domain.DEFENSE_ADMIN and not requires_review:
            risk_level = RiskLevel.MEDIUM
            reasons.append(
                "Defense-domain output is limited to authorized administrative "
                "and support use."
            )

        if requires_review:
            reasons.append(
                "This request may affect health, safety, public systems, or "
                "sensitive operations and requires qualified human review."
            )

        return SafetyResult(
            allowed=True,
            risk_level=risk_level,
            requires_human_review=requires_review,
            reasons=reasons,
        )

    def automation_risk(self, domain: Domain, action: str) -> SafetyResult:
        result = self.assess(domain, action)
        if not result.allowed:
            return result
        if domain in {
            Domain.HOSPITAL,
            Domain.LABORATORY,
            Domain.TRAFFIC,
            Domain.DEFENSE_ADMIN,
        }:
            return SafetyResult(
                allowed=True,
                risk_level=RiskLevel.HIGH,
                requires_human_review=True,
                reasons=[
                    "Automation in this domain requires independent approval."
                ],
            )
        return SafetyResult(
            allowed=True,
            risk_level=RiskLevel.MEDIUM,
            requires_human_review=True,
            reasons=["Automations require approval before execution."],
        )

