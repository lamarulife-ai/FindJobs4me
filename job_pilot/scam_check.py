"""Rule-based warning signs for fake job offers. Works offline; no AI needed."""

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
_NEGATED = re.compile(r"\b(?:no|not|never|without|don'?t|do not|zero)\b[^.\n]{0,40}$", re.I)


def check_posting(text: str) -> list[str]:
    """Return a warning for each sign found. An empty list does not prove a job is genuine."""
    found: list[str] = []
    for warning, pattern in _RULES:
        for match in re.finditer(pattern, text, re.I):
            # "We never charge a registration fee" is not a request for money.
            if not _NEGATED.search(text[: match.start()]):
                found.append(warning)
                break
    return found
