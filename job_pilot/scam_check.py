"""Rule-based warning signs for fake job offers. Works offline; no AI needed.

The checker reports warning signs, not a definitive fraud verdict. An empty
result means only that these specific patterns were not detected.
"""

from __future__ import annotations

import re

_RULES: list[tuple[str, str]] = [
    (
        "Asks you to pay money. Genuine employers don't charge candidates.",
        r"(?:registration|processing|security|training|verification|joining|interview)\s+"
        r"(?:fee|fees|charge|charges|deposit|amount)|refundable\s+(?:deposit|amount|fee)|"
        r"\bpay\s+(?:rs\.?|inr|₹)\s*\d",
    ),
    (
        "Uses a free personal email address instead of a company one.",
        r"[\w.+-]+@(?:gmail|yahoo|hotmail|outlook|rediffmail|protonmail)\.[a-z.]+",
    ),
    ("Moves you to WhatsApp or Telegram.", r"\b(?:whats\s?app|telegram)\b|wa\.me/|t\.me/"),
    ("Asks for an OTP, PIN or bank or card details.", r"\b(?:otp|upi pin|cvv|bank (?:account )?details|card details)\b"),
    (
        "Promises a job without a proper selection process.",
        r"\bno interview\b|\bdirect (?:joining|selection)\b|\b(?:guaranteed|100%) (?:job|placement|selection)\b",
    ),
    (
        "Offers easy money for simple tasks.",
        r"earn[^.\n]{0,30}(?:per day|daily)|\b(?:like|rate|review)\s+(?:youtube )?(?:videos|hotels|products)\b",
    ),
]

# Negation is deliberately limited to the same sentence and a short distance
# before a matched indicator. This avoids a denial in an earlier sentence
# accidentally suppressing a later, separate warning sign.
_NEGATED_ACTION = re.compile(
    r"\b(?:never|do not|don't|does not|doesn't|will not|won't)\s+"
    r"(?:ask|charge|require|collect|request|demand|use|contact|move|share|send)\b"
    r"[^.!?;\n]{0,70}$",
    re.I,
)
_NO_FEE = re.compile(r"\bno\s+(?:registration|processing|security|training|verification|joining|interview)\s*$", re.I)


def _is_negated(text: str, match_start: int, category: str) -> bool:
    """Return True only for a local, category-relevant denial before the match."""
    prefix = text[max(0, match_start - 100):match_start]
    # Do not let a denial cross sentence or clause boundaries.
    prefix = re.split(r"[.!?;\n]", prefix)[-1]
    if _NEGATED_ACTION.search(prefix):
        return True
    if category == "fee" and _NO_FEE.search(prefix):
        return True
    return False


def check_posting(text: str) -> list[str]:
    """Return detected warning signs; an empty list does not prove a job is genuine."""
    if not isinstance(text, str) or not text.strip():
        return []

    found: list[str] = []
    for index, (warning, pattern) in enumerate(_RULES):
        category = "fee" if index == 0 else "other"
        for match in re.finditer(pattern, text, re.I):
            if not _is_negated(text, match.start(), category):
                found.append(warning)
                break
    return found
