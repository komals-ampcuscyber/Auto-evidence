"""Redact sensitive values from logs and error output."""

import json
import logging
import re
from typing import Any

from app.services.credentials.validator import SENSITIVE_FIELD_NAMES

_REDACTED = "***REDACTED***"

# Patterns for common secret formats in unstructured text
_SECRET_PATTERNS = [
    re.compile(r"(AKIA[0-9A-Z]{16})"),
    re.compile(r"(eyJ[a-zA-Z0-9_-]+\.eyJ[a-zA-Z0-9_-]+\.[a-zA-Z0-9_-]+)"),  # JWT
    re.compile(r"-----BEGIN [A-Z ]+-----[\s\S]*?-----END [A-Z ]+-----"),
]


def redact_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy with sensitive fields redacted."""
    result: dict[str, Any] = {}
    for key, value in data.items():
        key_lower = key.lower()
        if key_lower.endswith("_reference"):
            result[key] = value
        elif key_lower in SENSITIVE_FIELD_NAMES or any(
            s in key_lower for s in ("secret", "token", "password", "private_key", "api_key")
        ):
            result[key] = _REDACTED
        elif isinstance(value, dict):
            result[key] = redact_dict(value)
        elif isinstance(value, list):
            result[key] = [
                redact_dict(v) if isinstance(v, dict) else _REDACTED if isinstance(v, str) and len(v) > 20 else v
                for v in value
            ]
        else:
            result[key] = value
    return result


def sanitize_message(message: str) -> str:
    """Redact secrets embedded in free-form text."""
    sanitized = message
    for pattern in _SECRET_PATTERNS:
        sanitized = pattern.sub(_REDACTED, sanitized)
    return sanitized


class SecretRedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, dict):
            record.msg = redact_dict(record.msg)
        elif isinstance(record.msg, str):
            record.msg = sanitize_message(record.msg)
        if record.args:
            record.args = tuple(
                redact_dict(a) if isinstance(a, dict)
                else sanitize_message(a) if isinstance(a, str)
                else a
                for a in record.args
            )
        return True


def install_secret_log_filter() -> None:
    """Attach redaction filter to root and uvicorn loggers."""
    filt = SecretRedactionFilter()
    logging.getLogger().addFilter(filt)
    logging.getLogger("uvicorn").addFilter(filt)
    logging.getLogger("uvicorn.access").addFilter(filt)


def safe_json(data: dict[str, Any]) -> str:
    """Serialize dict for safe logging."""
    return json.dumps(redact_dict(data))
