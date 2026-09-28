"""Pure text redaction shared by planning context and model adapters."""

import re

_REDACTIONS = (
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+"),
    re.compile(r"(?i)\bCookie\s*:\s*[^\n\r]+"),
    re.compile(r"\b[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
    re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
)


def redact_sensitive(text: str) -> tuple[str, int]:
    count = 0
    for pattern in _REDACTIONS:
        text, matches = pattern.subn("[REDACTED]", text)
        count += matches
    return text, count
