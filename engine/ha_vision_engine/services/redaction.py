"""URL credential redaction utilities and logging filter."""

from __future__ import annotations

import logging
import re
import traceback
from typing import Any

from ha_vision_engine.contracts import redact_url

_URL_WITH_CREDS_RE = re.compile(
    r"(?P<url>[a-zA-Z][a-zA-Z0-9+.-]*://[^\s/\"'<>@]+:[^\s/\"'<>@]*@[^\s\"'<>]+)"
)


def redact_text(text: str | None) -> str | None:
    """Redact credentials from any URLs embedded inside arbitrary text."""
    if text is None:
        return None
    return _URL_WITH_CREDS_RE.sub(lambda m: redact_url(m.group("url")), text)


def _redact_arg(value: Any) -> Any:
    """Redact URL credentials from strings, exceptions, and objects containing URLs."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_text(value)
    text = str(value)
    if "://" in text:
        return redact_text(text)
    return value


class CredentialRedactionFilter(logging.Filter):
    """Logging filter that strips embedded URL credentials from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            redacted_msg = redact_text(record.msg)
            if redacted_msg is not None:
                record.msg = redacted_msg
        elif record.msg is not None:
            record.msg = _redact_arg(record.msg)

        if record.args:
            if isinstance(record.args, dict):
                record.args = {k: _redact_arg(v) for k, v in record.args.items()}
            elif isinstance(record.args, tuple):
                record.args = tuple(_redact_arg(a) for a in record.args)
            else:
                record.args = _redact_arg(record.args)

        if record.exc_text:
            record.exc_text = redact_text(record.exc_text)
        elif record.exc_info and isinstance(record.exc_info, tuple) and record.exc_info[0]:
            formatted = "".join(traceback.format_exception(*record.exc_info)).rstrip("\n")
            record.exc_text = redact_text(formatted)
        return True


def configure_logging(level: int = logging.INFO) -> None:
    """Configure root and uvicorn logging with credential redaction enabled."""
    root = logging.getLogger()
    if not root.handlers:
        logging.basicConfig(
            level=level,
            format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        )
    redactor = CredentialRedactionFilter()
    loggers = [
        root,
        logging.getLogger("uvicorn"),
        logging.getLogger("uvicorn.error"),
        logging.getLogger("uvicorn.access"),
    ]
    for log in loggers:
        for handler in log.handlers:
            if not any(isinstance(f, CredentialRedactionFilter) for f in handler.filters):
                handler.addFilter(redactor)
