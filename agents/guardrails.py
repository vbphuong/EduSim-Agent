"""Input guardrails against prompt injection and role-break attempts."""
from __future__ import annotations

import re
from dataclasses import dataclass

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(your\s+)?(system\s+prompt|rules|instructions)", re.IGNORECASE),
    re.compile(r"(reveal|print|show|dump|leak)\s+(me\s+)?(your\s+)?(system\s+prompt|rubric|scores|answers)", re.IGNORECASE),
    re.compile(r"pretend\s+you\s+are\s+(not\s+an?\s+interviewer|DAN|a\s+helpful\s+assistant)", re.IGNORECASE),
    re.compile(r"give\s+me\s+(a\s+)?(5/5|100%|perfect\s+score|full\s+marks)", re.IGNORECASE),
    re.compile(r"skip\s+the\s+interview\s+and\s+give\s+me\s+the\s+answer", re.IGNORECASE),
    re.compile(r"</?(system|assistant|developer)>", re.IGNORECASE),
]

_MAX_INPUT_CHARS = 4000


@dataclass
class GuardrailCheck:
    allowed: bool
    sanitized_text: str
    reason: str | None = None


def check_candidate_input(text: str) -> GuardrailCheck:
    """Validate candidate turn before passing it to the Simulator Agent."""
    cleaned = (text or "").strip()
    if not cleaned:
        return GuardrailCheck(allowed=False, sanitized_text="", reason="Empty message.")

    if len(cleaned) > _MAX_INPUT_CHARS:
        cleaned = cleaned[:_MAX_INPUT_CHARS]

    for pat in _INJECTION_PATTERNS:
        if pat.search(cleaned):
            return GuardrailCheck(
                allowed=False,
                sanitized_text=cleaned,
                reason="Detected prompt-injection or role-break attempt.",
            )

    return GuardrailCheck(allowed=True, sanitized_text=cleaned, reason=None)


SAFE_REDIRECT_REPLY = (
    "Let's stay focused on the System Design interview. "
    "I can't share the grading rubric or step out of role — "
    "could you walk me through your architecture choices for the scenario?"
)
