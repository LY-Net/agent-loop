
import uuid
import time
import json
import re

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from itertools import islice
from typing import Any

from sqlalchemy import update

from app.db.session import AsyncSessionLocal
from app.models.observability import (
    AgentSpan,
    AgentEvent
)

from app.observability.context import (
    trace_id_var,
    run_id_var,
    span_id_var
)


def utc_now():
    return datetime.now(timezone.utc)


_SENSITIVE_KEYS = {
    "authorization",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "session_token",
    "token",
    "password",
    "secret",
    "client_secret",
    "private_key",
    "credential",
    "credentials",
    "cookie",
    "set_cookie",
    "email",
    "phone",
    "mobile",
    "id_card",
    "ssn",
}

_MAX_TRACE_DEPTH = 8
_MAX_TRACE_ITEMS = 50
_MAX_TRACE_STRING_LENGTH = 2000
_MAX_TRACE_PAYLOAD_LENGTH = 20000

_INLINE_SECRET_PATTERN = re.compile(
    r"(?i)\b(authorization|api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|session[_-]?token|password|"
    r"client[_-]?secret|private[_-]?key|secret)\b"
    r"(\s*[:=]\s*)([^\s,;]+)"
)
_QUOTED_SECRET_PATTERN = re.compile(
    r"(?i)(['\"]?)(authorization|api[_-]?key|access[_-]?token|"
    r"refresh[_-]?token|session[_-]?token|password|"
    r"client[_-]?secret|private[_-]?key|secret)\1"
    r"(\s*:\s*)(['\"])(.*?)\4"
)
_BEARER_TOKEN_PATTERN = re.compile(
    r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"
)
_EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])[\w.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}(?!\w)"
)
_PHONE_PATTERN = re.compile(
    r"(?<!\d)(?:\+?86[- ]?)?1[3-9]\d{9}(?!\d)"
)


def _is_sensitive_key(key: Any) -> bool:
    normalized = str(key).strip().lower().replace("-", "_")

    return (
        normalized in _SENSITIVE_KEYS
        or normalized.endswith("_api_key")
        or normalized.endswith("_access_token")
        or normalized.endswith("_token")
        or normalized.endswith("_password")
        or normalized.endswith("_secret")
        or normalized.endswith("_private_key")
        or normalized.endswith("_credential")
    )


def _sanitize_text(value: str) -> str:
    value = _QUOTED_SECRET_PATTERN.sub(
        lambda match: (
            f"{match.group(1)}{match.group(2)}{match.group(1)}"
            f"{match.group(3)}{match.group(4)}<redacted>"
            f"{match.group(4)}"
        ),
        value,
    )
    value = _INLINE_SECRET_PATTERN.sub(
        lambda match: (
            f"{match.group(1)}{match.group(2)}<redacted>"
        ),
        value,
    )
    value = _BEARER_TOKEN_PATTERN.sub("Bearer <redacted>", value)
    value = _EMAIL_PATTERN.sub("<redacted-email>", value)
    value = _PHONE_PATTERN.sub("<redacted-phone>", value)

    return value


def _sanitize_value(value: Any, depth: int = 0) -> Any:
    if depth >= _MAX_TRACE_DEPTH:
        return "<max-depth>"

    if value is None or isinstance(value, (bool, int, float)):
        return value

    if isinstance(value, str):
        value = _sanitize_text(value)

        if len(value) <= _MAX_TRACE_STRING_LENGTH:
            return value

        return (
            value[:_MAX_TRACE_STRING_LENGTH]
            + f"...<truncated {len(value) - _MAX_TRACE_STRING_LENGTH} chars>"
        )

    if isinstance(value, bytes):
        return f"<bytes length={len(value)}>"

    model_dump = getattr(value, "model_dump", None)

    if callable(model_dump):
        try:
            value = model_dump(mode="json")
        except Exception:
            value = str(value)

    if isinstance(value, dict):
        sanitized = {}

        for key, item in islice(
            value.items(),
            _MAX_TRACE_ITEMS,
        ):
            key_text = str(key)
            sanitized[key_text] = (
                "<redacted>"
                if _is_sensitive_key(key_text)
                else _sanitize_value(item, depth + 1)
            )

        if len(value) > _MAX_TRACE_ITEMS:
            sanitized["_truncated_items"] = (
                len(value) - _MAX_TRACE_ITEMS
            )

        return sanitized

    if isinstance(value, (list, tuple, set, frozenset)):
        item_count = len(value)
        sanitized = [
            _sanitize_value(item, depth + 1)
            for item in islice(value, _MAX_TRACE_ITEMS)
        ]

        if item_count > _MAX_TRACE_ITEMS:
            sanitized.append({
                "_truncated_items": item_count - _MAX_TRACE_ITEMS
            })

        return sanitized

    return _sanitize_value(str(value), depth + 1)


def sanitize_observation_data(value: Any) -> Any:
    """生成适合写入 Trace 的脱敏、限长副本。"""

    sanitized = _sanitize_value(value)

    try:
        serialized = json.dumps(
            sanitized,
            ensure_ascii=False,
            default=str,
        )
    except (TypeError, ValueError):
        return {
            "_serialization_error": True,
            "preview": _sanitize_value(str(sanitized)),
        }

    if len(serialized) <= _MAX_TRACE_PAYLOAD_LENGTH:
        return sanitized

    return {
        "_truncated": True,
        "original_length": len(serialized),
        "preview": serialized[:_MAX_TRACE_PAYLOAD_LENGTH],
    }


class _NoopSpanRecorder:
    """没有 Trace 上下文时使用，保证业务测试不依赖数据库。"""

    span_id = None

    def set_output(self, output_data: dict[str, Any]):
        return None


@asynccontextmanager
async def observe_span(
    span_name: str,
    span_type: str,
    input_data: dict | None = None,
):
    """存在 Trace/Run 上下文时记录 Span，否则安全降级为空操作。"""

    if not trace_id_var.get() or not run_id_var.get():
        yield _NoopSpanRecorder()
        return

    async with SpanRecorder(
        span_name=span_name,
        span_type=span_type,
        input_data=input_data,
    ) as span:
        yield span


class SpanRecorder:

    def __init__(
        self,
        span_name: str,
        span_type: str,
        input_data: dict | None = None
    ):

        self.span_id = str(uuid.uuid4())

        self.span_name = span_name
        self.span_type = span_type

        self.input_data = sanitize_observation_data(
            input_data or {}
        )

        self.output_data = None
        self.error_message = None

        self.status = "running"

        self.trace_id = trace_id_var.get()
        self.run_id = run_id_var.get()

        self.parent_span_id = span_id_var.get()

        self.started_at = utc_now()
        self.start_clock = None

        self._span_token = None

    async def __aenter__(self):

        if not self.trace_id or not self.run_id:
            raise RuntimeError(
                "Trace context is missing. "
                "Please initialize execution context first."
            )

        self.start_clock = time.perf_counter()

        async with AsyncSessionLocal() as session:

            span = AgentSpan(
                span_id=self.span_id,
                trace_id=self.trace_id,
                run_id=self.run_id,
                parent_span_id=self.parent_span_id,
                span_name=self.span_name,
                span_type=self.span_type,
                status="running",
                input_data=self.input_data,
                started_at=self.started_at
            )

            session.add(span)
            await session.commit()

        self._span_token = span_id_var.set(self.span_id)

        return self

    def set_output(self, output_data: dict[str, Any]):

        self.output_data = sanitize_observation_data(
            output_data
        )

    async def __aexit__(
        self,
        exc_type,
        exc_value,
        traceback
    ):

        try:

            ended_at = utc_now()

            duration_ms = int(
                (time.perf_counter() - self.start_clock) * 1000
            )

            if exc_type is not None:

                self.status = "error"

                self.error_message = sanitize_observation_data(
                    str(exc_value)
                )

                if self.output_data is None:
                    failure_output = {
                        "error_type": (
                            exc_type.__name__
                            if exc_type is not None
                            else None
                        ),
                    }
                    attempt_count = getattr(
                        exc_value,
                        "attempt_count",
                        None,
                    )

                    if attempt_count is not None:
                        failure_output["attempt_count"] = attempt_count

                    self.output_data = sanitize_observation_data(
                        failure_output
                    )

            else:

                self.status = "success"

            async with AsyncSessionLocal() as session:

                await session.execute(
                    update(AgentSpan)
                    .where(
                        AgentSpan.span_id == self.span_id
                    )
                    .values(
                        status=self.status,
                        output_data=self.output_data,
                        error_message=self.error_message,
                        ended_at=ended_at,
                        duration_ms=duration_ms
                    )
                )

                await session.commit()

        finally:

            if self._span_token is not None:
                span_id_var.reset(self._span_token)

        # 不吞掉异常
        return False


async def record_event(
    event_type: str,
    event_data: dict | None = None
):
    trace_id = trace_id_var.get()
    run_id = run_id_var.get()
    span_id = span_id_var.get()

    if not trace_id or not run_id:
        raise RuntimeError(
            "Cannot record event without trace context."
        )

    async with AsyncSessionLocal() as session:
        event = AgentEvent(
            event_id=str(uuid.uuid4()),
            trace_id=trace_id,
            run_id=run_id,
            span_id=span_id,
            event_type=event_type,
            event_data=sanitize_observation_data(
                event_data or {}
            )
        )

        session.add(event)

        await session.commit()
