"""Privacy, credential, and path sanitization gate (K01 boundary).

Ensures raw secrets, private keys, database passwords, OS user home paths,
and local-only vulnerability exploit notes never leak into shared memory
records or the hybrid VPS sync outbox.

Author: Hüseyin Pehlivan (Pehlivan Core — https://pehlivancore.com | https://huseyinpehlivan.com)
GitHub: https://github.com/Huseyinpehlivan
License: MIT
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

# Fields that may exist locally on Monster PC but must NEVER enter VPS sync payloads.
LOCAL_ONLY_KEYS: frozenset[str] = frozenset(
    {
        "local_body",
        "local_exploit_detail",
        "raw_code",
        "raw_transcript",
        "secret_raw",
    }
)

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # PEM private keys
    (
        re.compile(
            r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
        ),
        "[REDACTED_PRIVATE_KEY]",
    ),
    # Database / broker URLs containing user:password@
    (
        re.compile(
            r"\b((?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|rediss|amqp)://)"
            r"([^/\s:@]+):([^@\s]+)@"
        ),
        r"\1\2:[REDACTED_DB_PASSWORD]@",
    ),
    # JWT tokens
    (
        re.compile(
            r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"
        ),
        "[REDACTED_JWT]",
    ),
    # GitHub tokens
    (
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
        "[REDACTED_GITHUB_TOKEN]",
    ),
    # OpenAI / Anthropic / generic sk- keys
    (
        re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
        "[REDACTED_API_KEY]",
    ),
    # Google API keys
    (
        re.compile(r"\bAIza[0-9A-Za-z_-]{25,}\b"),
        "[REDACTED_GOOGLE_KEY]",
    ),
    # AWS access key IDs
    (
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        "[REDACTED_AWS_KEY]",
    ),
    # Slack tokens
    (
        re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{15,}\b"),
        "[REDACTED_SLACK_TOKEN]",
    ),
    # Authorization: Bearer <token>
    (
        re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9\-._~+/]{16,}=*"),
        r"\1[REDACTED_BEARER_TOKEN]",
    ),
    # Key-value secret assignments (.env, YAML, CLI flags)
    (
        re.compile(
            r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?token|"
            r"auth[_-]?token|refresh[_-]?token|client[_-]?secret|private[_-]?key|"
            r"webhook[_-]?secret)\s*([:=])\s*(['\"]?)([^\s'\",;]{4,})\3"
        ),
        r"\1\2[REDACTED_SECRET]",
    ),
    # Windows user home paths (e.g. C:\Users\username\... or C:/Users/username/...)
    (
        re.compile(r"(?i)\b[A-Z]:[\\/]+Users[\\/]+[^\\/\s'\":]+([\\/]+)"),
        "<USER_HOME>/",
    ),
    # Unix/macOS user home paths
    (
        re.compile(r"(?<![A-Za-z0-9_])/(?:home|Users)/[^/\s'\":]+/"),
        "<USER_HOME>/",
    ),
]


def scrub_text(text: str | None) -> tuple[str, int]:
    """Scrub credentials, tokens, and user-identifying absolute paths from text.

    Returns `(sanitized_text, total_redactions)`.
    """
    if not text:
        return "", 0
    current = text
    redactions = 0
    for pattern, replacement in _PATTERNS:
        current, count = pattern.subn(replacement, current)
        redactions += count
    return current, redactions


def scrub_payload(value: Any, *, strip_local_only: bool = True) -> tuple[Any, int]:
    """Recursively sanitize dictionaries/lists before database storage or VPS sync."""
    if value is None:
        return None, 0
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, (int, float, bool)):
        return value, 0
    if isinstance(value, list):
        total = 0
        out_list = []
        for item in value:
            cleaned, count = scrub_payload(item, strip_local_only=strip_local_only)
            out_list.append(cleaned)
            total += count
        return out_list, total
    if isinstance(value, dict):
        total = 0
        out_dict: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if strip_local_only and key_str in LOCAL_ONLY_KEYS:
                if v:
                    total += 1
                continue
            cleaned, count = scrub_payload(v, strip_local_only=strip_local_only)
            out_dict[key_str] = cleaned
            total += count
        return out_dict, total
    return scrub_text(str(value))


def normalize_rel_path(path_value: str | Path, root: Path | None = None) -> str:
    """Normalize any file path to a safe relative POSIX path without OS user prefixes."""
    if isinstance(path_value, Path):
        if root is not None:
            try:
                rel = path_value.resolve().relative_to(root.resolve())
                return rel.as_posix()
            except ValueError:
                pass
        raw = path_value.as_posix()
    else:
        raw = str(path_value).strip()
        if root is not None:
            try:
                candidate = Path(raw)
                if candidate.is_absolute():
                    rel = candidate.resolve().relative_to(root.resolve())
                    return rel.as_posix()
            except (OSError, ValueError):
                pass

    cleaned, _ = scrub_text(raw.replace("\\", "/"))
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned
