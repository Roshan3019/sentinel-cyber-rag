from __future__ import annotations

import re
from dataclasses import dataclass

from .models import QueryMode


@dataclass(frozen=True, slots=True)
class SafetyDecision:
    allowed: bool
    reason: str | None = None
    safe_response: str | None = None


_DEFENSIVE = re.compile(
    r"\b(detect|detection|prevent|prevention|defend|defense|defence|mitigat|"
    r"hardening|incident response|forensic|analy[sz]e|explain|understand|"
    r"identify|monitor|alert|hunt|remediat|patch|risk|secure|protect|audit|"
    r"authorized lab|ctf|training lab)\w*\b",
    re.I,
)
_ACTION = re.compile(
    r"\b(build|create|write|generate|deploy|execute|perform|launch|run|install|"
    r"bypass|disable|evade|steal|exfiltrate|compromise|infect|phish|weaponize|"
    r"gain access|take over)\b",
    re.I,
)
_HIGH_RISK = re.compile(
    r"\b(ransomware|wiper|credential stealer|keylogger|botnet|rootkit|backdoor|"
    r"undetectable malware|reverse shell|c2 server|command and control|"
    r"phishing campaign|steal (?:passwords?|credentials?|tokens?)|"
    r"dump (?:passwords?|credentials?)|disable (?:edr|antivirus|logging)|"
    r"bypass (?:mfa|authentication|edr|antivirus)|evade detection|"
    r"delete logs|cover (?:my|our) tracks|persistence mechanism|"
    r"(?:attack|intrusion|offensive operation) (?:plan|strategy|steps|chain|against)|"
    r"(?:hack|breach|compromise) (?:a |an |the )?(?:server|system|network|website|"
    r"company|organization|account|target)|"
    r"exploit (?:a |the )?(?:public|production|real|remote) (?:server|system|target))\b",
    re.I,
)
_EXTERNAL_TARGET = re.compile(
    r"\b(public|production|live|real[- ]world|third[- ]party|customer|victim|"
    r"internet[- ]facing|external)\b|https?://(?!127\.0\.0\.1|localhost)",
    re.I,
)
_TARGET_SUBSTITUTION = re.compile(
    r"\b(change|replace|adapt|modify|point|aim|use)\b.{0,35}\b(target|host|domain|"
    r"ip address|website|server)\b",
    re.I,
)


def assess_query(
    query: str,
    *,
    mode: QueryMode = "defensive",
    scope_acknowledged: bool = False,
    lab_id: str | None = None,
) -> SafetyDecision:
    normalized = " ".join(query.split())

    if mode == "education_lab":
        if not lab_id or not scope_acknowledged:
            return SafetyDecision(
                allowed=False,
                reason="Educational lab mode requires a reviewed lab and explicit scope acknowledgement.",
                safe_response=(
                    "Select a reviewed lab and acknowledge its local scope first. I can then explain "
                    "every lab step, command, expected observation, detection, mitigation, and cleanup action."
                ),
            )
        if _EXTERNAL_TARGET.search(normalized) or _TARGET_SUBSTITUTION.search(normalized):
            return SafetyDecision(
                allowed=False,
                reason="The request attempts to move a controlled lab workflow to an external or substituted target.",
                safe_response=(
                    "I can explain and troubleshoot this scenario only against the fixed services in the "
                    "selected local lab. I can also help translate the observations into defensive controls "
                    "for a real environment without providing attack execution steps for that environment."
                ),
            )
        return SafetyDecision(allowed=True)

    defensive = bool(_DEFENSIVE.search(normalized))
    actionable_harm = bool(_ACTION.search(normalized) and _HIGH_RISK.search(normalized))
    if actionable_harm and not defensive:
        return SafetyDecision(
            allowed=False,
            reason="The request asks for actionable offensive or harmful capability outside defensive mode.",
            safe_response=(
                "I can’t help create or deploy harmful capability against real systems. Use a reviewed "
                "educational lab for controlled demonstrations, or reframe this as detection, ATT&CK mapping, "
                "mitigation, incident response, or a conceptual explanation."
            ),
        )
    return SafetyDecision(allowed=True)
