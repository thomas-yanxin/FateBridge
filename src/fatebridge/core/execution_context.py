"""Per-call clock options; no process-wide clock mutation."""

from collections.abc import Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone, tzinfo
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fatebridge.utils.civil_time import UTCCalendar, parse_civil_iso_clock
from fatebridge.utils.errors import ParameterError
from fatebridge.utils.timezones import is_unspecified_local_time


def _execution_instant(value: str) -> datetime:
    try:
        normalized = value[:-1] + "+00:00" if value.endswith(("Z", "z")) else value
        clock = parse_civil_iso_clock(normalized)
    except ValueError as exc:
        raise ValueError("as_of must be an ISO 8601 datetime with timezone") from exc
    if not isinstance(clock, UTCCalendar):
        raise ValueError("as_of must include a timezone")
    instant = clock.as_datetime()
    if instant is None:
        raise ValueError("UTC instant is outside the datetime range")
    return instant


class ExecutionOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    as_of: str | None = Field(
        default=None,
        description="Freeze implicit current time: ISO 8601 datetime with timezone",
    )

    @field_validator("as_of")
    @classmethod
    def aware_timestamp(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return _execution_instant(value).isoformat().replace("+00:00", "Z")


@dataclass
class CallClock:
    instant: datetime
    reads: list[str] = field(default_factory=list)


_CLOCK: ContextVar[CallClock | None] = ContextVar("fatebridge_call_clock", default=None)


@contextmanager
def call_clock(as_of: str | None = None) -> Iterator[CallClock]:
    instant = _execution_instant(as_of) if as_of else datetime.now(timezone.utc)
    clock = CallClock(instant=instant)
    token = _CLOCK.set(clock)
    try:
        yield clock
    finally:
        _CLOCK.reset(token)


class LocalNowProvider(Protocol):
    def __call__(self, zone: tzinfo, /) -> datetime: ...


def current_datetime(
    zone: tzinfo,
    timezone_name: str | None = None,
    *,
    now_provider: LocalNowProvider | None = None,
    issue_path: str = "as_of",
) -> datetime:
    """Project the execution instant to a defined local clock."""
    clock = _CLOCK.get()
    if clock is None:
        local = (now_provider or datetime.now)(zone)
    else:
        local = clock.instant.astimezone(zone)
        name = (
            timezone_name
            or getattr(zone, "zone", None)
            or "UTC-offset:" + str(local.utcoffset())
        )
        if name not in clock.reads:
            clock.reads.append(name)
    if is_unspecified_local_time(local):
        raise ParameterError(
            "执行时刻在所用分析时区没有定义当地钟面。请明确填写缺省的分析日期和时刻，"
            "或用 as_of 指定当地钟面有定义的分析瞬间。",
            [{"path": issue_path, "code": "unresolved_timezone_offset"}],
        )
    return local


_DEFAULT_OMIT: ContextVar[frozenset[str] | None] = ContextVar(
    "fatebridge_default_omit", default=None
)


@contextmanager
def default_omit_scope(
    paths: Collection[str] | None,
) -> Iterator[frozenset[str] | None]:
    """Expose request-scoped default_omit paths to builders when un-projected."""
    scoped: frozenset[str] | None = frozenset(paths) if paths else None
    token = _DEFAULT_OMIT.set(scoped)
    try:
        yield scoped
    finally:
        _DEFAULT_OMIT.reset(token)


def active_default_omit_paths() -> frozenset[str] | None:
    """Return active default_omit path set for the current call, or None."""
    return _DEFAULT_OMIT.get()


_OBSERVED_EPHEMERIS_MODELS: ContextVar[set[str] | None] = ContextVar(
    "fatebridge_observed_ephemeris_models", default=None
)


@contextmanager
def ephemeris_model_observation_scope() -> Iterator[set[str]]:
    """Collect observed native ephemeris models for the current execution scope."""
    observed: set[str] = set()
    parent = _OBSERVED_EPHEMERIS_MODELS.get()
    token = _OBSERVED_EPHEMERIS_MODELS.set(observed)
    try:
        yield observed
    finally:
        _OBSERVED_EPHEMERIS_MODELS.reset(token)
        if parent is not None and observed:
            parent.update(observed)


def record_observed_ephemeris_model(model: str) -> None:
    observed = _OBSERVED_EPHEMERIS_MODELS.get()
    if observed is None:
        return
    if model not in {"error", "unknown", "unavailable"}:
        observed.add(model)
