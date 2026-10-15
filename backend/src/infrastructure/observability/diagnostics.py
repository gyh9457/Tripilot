"""Redaction at diagnostic output boundaries; never applied to business responses."""
import copy
import logging
import re
from collections.abc import Mapping
from typing import Any

from opentelemetry.sdk.trace import Event
from opentelemetry.sdk.trace.export import SpanExporter
from opentelemetry.trace import Status
from sqlalchemy.exc import SQLAlchemyError

_REDACTED = '[REDACTED]'
_configs: list[Any] = []
_original_format = logging.Handler.format
_installed = False
_SENSITIVE = re.compile(r'(?i)(?:password|passwd|authorization|cookie|(?:^|[_.-])(?:token|key|secret)(?:$|[_.-])|api[_-]?key|access[_-]?token|refresh[_-]?token)')


def sensitive_key(key: object) -> bool:
    return bool(_SENSITIVE.search(str(key)))


def redact_text(value: str) -> str:
    for config in _configs:
        for name in ('jwt_secret', 'llm_api_key', 'amap_mcp_key'):
            secret = getattr(config, name, None)
            if secret:
                value = value.replace(str(secret), _REDACTED)
    value = re.sub(r'(?i)(https?://)[^/\s@]+@', r'\1[REDACTED]@', value)
    value = re.sub(r'\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b', _REDACTED, value)
    value = re.sub(r'(?i)([?&][^=&#\s]*(?:token|key|password|secret)[^=&#\s]*=)[^&#\s\"\'<>]+', r'\1[REDACTED]', value)
    value = re.sub(r'''(?i)(["']?(?:authorization|cookie)["']?\s*[:=]\s*["']?)[^\r\n"',}]+''', r'\1[REDACTED]', value)
    value = re.sub(r'''(?i)(["']?(?:password|passwd|api[_-]?key|token|secret)["']?\s*[:=]\s*)(["'])(.*?)\2''', r'\1[REDACTED]', value)
    value = re.sub(r'(?i)([\"\']?(?:password|passwd|api[_-]?key|access[_-]?token|refresh[_-]?token|token|secret)[\"\']?\s*[:=]\s*[\"\']?)[^\s,;\"\'\]\}]+', r'\1[REDACTED]', value)
    value = re.sub(r'(?im)^.*\[(?:parameters|SQL):.*$', '[REDACTED SQL diagnostics]', value)
    value = re.sub(r'\bsk-[A-Za-z0-9_-]+', _REDACTED, value)
    return value


def redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, Mapping):
        return {key: _REDACTED if sensitive_key(key) or str(key) in {'db.statement', 'db.query.text', 'db.query.parameters'} else redact_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return tuple(redact_value(item) for item in value)
    return value


def configure_diagnostics(config: Any = None) -> None:
    """Cover current and subsequently installed standard logging handlers."""
    global _installed
    if config is None:
        from src.infrastructure.config import settings
        config = settings
    if all(config is not existing for existing in _configs):
        _configs.append(config)
    # Uvicorn and ARQ configure their own loggers; neither guarantees that
    # application INFO records reach stderr when OTLP is disabled.
    for name in ('src.infrastructure.persistence.planning_operations',
                 'src.infrastructure.jobs.maintenance'):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        if not any(handler.name == 'tripilot-operations' for handler in logger.handlers):
            handler = logging.StreamHandler()
            handler.name = 'tripilot-operations'
            handler.setLevel(logging.INFO)
            handler.setFormatter(logging.Formatter('%(asctime)s %(name)s %(levelname)s %(message)s'))
            logger.addHandler(handler)
    if _installed:
        return

    def safe_format(self: logging.Handler, record: logging.LogRecord) -> str:
        if record.exc_info and isinstance(record.exc_info[1], SQLAlchemyError):
            error_type = type(record.exc_info[1]).__name__
            record = copy.copy(record)
            record.exc_info = None
            record.exc_text = None
            record.msg = f"{record.getMessage()}\n{error_type}: [REDACTED SQL exception]"
            record.args = ()
        result = redact_text(_original_format(self, record))
        if record.name == 'src.infrastructure.email.console_email':
            result = re.sub(r'[A-Za-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[A-Za-z0-9.-]+', _REDACTED, result)
        return result

    logging.Handler.format = safe_format
    _installed = True


class RedactingSpanExporter(SpanExporter):
    """Copy finished spans before forwarding, including exception events."""
    def __init__(self, exporter: SpanExporter):
        self.exporter = exporter

    def export(self, spans):
        sanitized = []
        for span in spans:
            safe = copy.copy(span)
            safe._attributes = redact_value(span.attributes or {})
            events = []
            for event in span.events:
                attrs = redact_value(event.attributes or {})
                if str(attrs.get("exception.type", "")).startswith("sqlalchemy."):
                    for key in ("exception.message", "exception.stacktrace"):
                        if key in attrs:
                            attrs[key] = _REDACTED
                events.append(Event(redact_text(event.name), attrs, event.timestamp))
            safe._events = tuple(events)
            safe._name = redact_text(span.name)
            safe._status = Status(span.status.status_code, redact_text(span.status.description) if span.status.description else None)
            sanitized.append(safe)
        return self.exporter.export(sanitized)

    def shutdown(self):
        return self.exporter.shutdown()

    def force_flush(self, timeout_millis=30000):
        return self.exporter.force_flush(timeout_millis)


class ArqJobArgumentFilter(logging.Filter):
    """ARQ 0.28 starts format all job arguments, including private planning context."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.msg == "%6.2fs → %s(%s)%s" and isinstance(record.args, tuple) and len(record.args) == 4:
            duration, reference, _arguments, suffix = record.args
            if str(reference).endswith(":generate_itinerary"):
                record.args = (duration, reference, "[REDACTED job arguments]", suffix)
        return True


def protect_arq_job_arguments() -> None:
    logger = logging.getLogger("arq.worker")
    if not any(isinstance(item, ArqJobArgumentFilter) for item in logger.filters):
        logger.addFilter(ArqJobArgumentFilter())
