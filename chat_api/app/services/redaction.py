"""Regex-based PII redaction.

Runs in the chat API request path. Redacted text is what we:
  - send to the LLM
  - store in `messages.content`
  - echo back to the UI

Covers structured PII (email, phone, SSN, card, IBAN, IP) and credentials
(API keys, JWTs, bearer tokens). Name/address redaction needs NER and is
out of scope here — we lean on the regex layer.
"""
import re

# Order matters: more specific patterns first.
_PATTERNS: list[tuple[re.Pattern, str]] = [
    # JWTs — three base64url segments separated by dots; eyJ... is the common header start
    (re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"), "<JWT>"),

    # Provider API keys
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "<API_KEY>"),        # OpenAI/Anthropic/OpenRouter
    (re.compile(r"\bgsk_[A-Za-z0-9]{20,}\b"), "<API_KEY>"),         # Groq
    (re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"), "<API_KEY>"),       # Google
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "<AWS_ACCESS_KEY>"),      # AWS
    (re.compile(r"\bghp_[A-Za-z0-9]{30,}\b"), "<API_KEY>"),         # GitHub PAT
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "<API_KEY>"), # Slack

    # Bearer/Authorization tokens (header style)
    (re.compile(r"(?i)\b(?:Bearer|Token|Authorization:\s*Bearer)\s+[A-Za-z0-9._\-/+=]{20,}"), "<TOKEN>"),

    # Email
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<EMAIL>"),

    # US SSN — XXX-XX-XXXX (avoid matching dates)
    (re.compile(r"\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b"), "<SSN>"),

    # Credit card (very common 13-19 digit pattern, allowing - or space separators)
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "<CREDIT_CARD>"),

    # IBAN (very loose — 2 letters + 13–32 alphanumerics)
    (re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b"), "<IBAN>"),

    # Phone — international or US styles. Loose; will sometimes catch other digit blobs.
    (re.compile(
        r"(?<![\w-])(?:\+?\d{1,3}[ .-]?)?(?:\(\d{2,4}\)[ .-]?)?\d{3,4}[ .-]?\d{3,4}(?![\w-])"
    ), "<PHONE>"),

    # IPv4
    (re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b"), "<IP>"),
]


def redact(text: str | None) -> str | None:
    """Apply all patterns. Idempotent."""
    if not text:
        return text
    out = text
    for pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    return out
