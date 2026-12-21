"""URL credential redaction utilities and logging filter."""

from __future__ import annotations

import logging
import re

from ha_vision_engine.contracts import redact_url

_URL_WITH_CREDS_RE = re.compile(
    r"(?P<url>[a-zA-Z][a-zA-Z0-9+.-]*://[^\s/\"'<>@]+:[^\s/\"'<>@]*@[^\s\"'<>]+)"
)


def redact_text(text: str | None) -> str | None:
    """Redact credentials from any URLs embedded inside arbitrary text."""
    if text is None:
        return None
    return _URL_WITH_CREDS_RE.sub(lambda m: redact_url(m.group("url")), text)


class CredentialRedactionFilter(logging.Filter):
    """Logging filter that strips embedded URL credentials from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg) or record.msg
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: redact_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_text(a) if isinstance(a, str) else a for a in record.args
                )
        return True


def configure_logging(level: int = logging.INFO) -> None:
    """Configure root logging with credential redaction enabled."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=level,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
    redactor = CredentialRedactionFilter()
    for handler in root.handlers:
        if not any(isinstance(f, CredentialRedactionFilter) for f in handler.filters):
            handler.addFilter(redactor)
