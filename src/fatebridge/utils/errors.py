"""Caller-facing error envelopes and runtime diagnostics."""

from __future__ import annotations

import difflib
import logging
from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import datetime
from traceback import walk_tb
from typing import Annotated, Any, Literal, get_args, get_origin

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails, PydanticCustomError

from fatebridge.utils.typing_utils import (
    UNION_ORIGINS,
    non_none_branches,
    unwrap_annotated,
)

logger = logging.getLogger(__name__)

AUTH_ERROR_CODE: Literal["authentication_required"] = "authentication_required"
DEPENDENCY_ERROR_CODE: Literal["dependency_missing"] = "dependency_missing"
EPHEMERIS_CALCULATION_ERROR_CODE: Literal["ephemeris_calculation_failed"] = (
    "ephemeris_calculation_failed"
)
EPHEMERIS_DOWNLOAD_ERROR_CODE: Literal["ephemeris_download_failed"] = (
    "ephemeris_download_failed"
)
EPHEMERIS_SOURCE_ERROR_CODE: Literal["ephemeris_source_inconsistent"] = (
    "ephemeris_source_inconsistent"
)
INTERNAL_ERROR_CODE: Literal["internal_error"] = "internal_error"
NUMEROLOGY_SOURCE_ERROR_CODE: Literal["numerology_source_inconsistent"] = (
    "numerology_source_inconsistent"
)
TIMEOUT_ERROR_CODE: Literal["timeout"] = "timeout"
UNKNOWN_TOOL_ERROR_CODE: Literal["unknown_tool"] = "unknown_tool"
USAGE_ERROR_CODE: Literal["usage_error"] = "usage_error"
VALIDATION_ERROR_CODE: Literal["validation_error"] = "validation_error"

ErrorCode = Literal[
    "authentication_required",
    "dependency_missing",
    "ephemeris_calculation_failed",
    "ephemeris_download_failed",
    "ephemeris_source_inconsistent",
    "forbidden",
    "internal_error",
    "method_not_allowed",
    "not_found",
    "numerology_source_inconsistent",
    "rate_limited",
    "timeout",
    "unknown_tool",
    "usage_error",
    "validation_error",
]
ERROR_CODES: frozenset[str] = frozenset(get_args(ErrorCode))
UNRESOLVED_OFFSET_MESSAGE = (
    "unresolved local time：该日期的时区规则标记当地UT偏移未知，不能按零偏移计算；"
    "请提供已核实的出生钟时偏移。"
)


class DomainSourceError(Exception):
    """Base for source/configuration errors that callers cannot fix via birth inputs."""

    reason: str

    def as_result(self) -> dict[str, Any]:
        raise NotImplementedError


class NumerologySourceError(DomainSourceError, RuntimeError):
    """A source/configuration inconsistency cannot be fixed by changing a birth input."""

    MESSAGES = {
        "invalid_month_source_data": "河洛卦月来源数据未能通过一致性核对。",
        "invalid_pillar_link_source_data": "河洛卷七起月起时来源数据未能通过一致性核对。",
        "invalid_heluo_header_collation": "河洛爻辞校勘来源缺失或未能通过一致性核对。",
        "invalid_heluo_commentary_collation": "河洛注文校勘来源缺失或未能通过一致性核对。",
        "invalid_heluo_poem_collation": "河洛卷三诗诀校勘来源缺失或未能通过一致性核对。",
        "invalid_canping_schedule_collation": "参评配运原句或版本出处未能通过来源一致性核对。",
        "invalid_canping_text_source": "参评文字来源缺失或无法解析，需维护者核查。",
        "invalid_canping_text_collation": "参评主本原文或校勘身份与已核修订不符，需维护者核查。",
        "runtime_canping_schedule_profile_conflict": "参评配运来源回执与实际方法不一致，需维护者核查。",
        "runtime_canping_schedule_binding_conflict": "参评配运释文、来源角色或时钟回执不一致，需维护者核查。",
        "invalid_heluo_clock_source": "河洛卷一百刻与寄时原句来源未能通过一致性核对。",
        "runtime_heluo_jiehou_context_conflict": "内部节气名、象限或时刻证据不一致，需维护者核查节候上下文。",
        "runtime_heluo_year_context_conflict": "内部岁运年标签与出生年柱不一致，需维护者核查计算上下文。",
        "runtime_heluo_yuanqi_context_conflict": "内部年命元气映射或同阶段卦体不一致，需维护者核查计算上下文。",
        "runtime_heluo_solar_context_conflict": "河洛所用节气、至点或四立来源与当前历法上下文不一致，需维护者核查。",
        "runtime_numerology_clock_input_conflict": "二数出生钟时分量回执与原始请求或实际计算不一致，需维护者核查。",
        "runtime_pillar_link_conflict": "内部四柱与所核起月起时规则不一致，需维护者核查计算来源。",
        "runtime_month_assignment_conflict": "卦属月计算表与已核原页冲突。",
        "runtime_assignment_conflict": "河洛纳甲实际正纳／借用与所核原页位置冲突。",
        "hexagram_mismatch": "河洛纳甲原页卦名与本次六爻不一致。",
    }

    def __init__(self, reason: str) -> None:
        if reason not in self.MESSAGES:
            raise RuntimeError("Unknown numerology source consistency reason")
        self.reason = reason
        super().__init__(self.MESSAGES[reason])

    def as_result(self) -> dict[str, Any]:
        return {
            "error": str(self),
            "error_code": NUMEROLOGY_SOURCE_ERROR_CODE,
            "status_code": 503,
            "retryable": False,
            "issues": [{"path": "runtime.numerology_sources", "code": self.reason}],
        }


class EphemerisCalculationError(RuntimeError):
    """A loaded native ephemeris calculation failed without a verified cause."""


class EphemerisSourceError(DomainSourceError, ValueError):
    """Safe, enumerated data-consistency failure; no paths or personal input."""

    MESSAGES = {
        "solar_native_unavailable": "Selected native solar model could not solve the requested crossing (years >3002 without Swiss files require DE441 via 'fatebridge fetch-data de441'); no linear approximation is returned",
        "solar_native_context_unavailable": "Native solar refinement could not verify its actual compressed-file source contexts",
        "solar_term_source_unverified": "Solar-term crossing lacks a verified current model and source record; no approximate boundary is returned",
        "earth_attitude_model_unavailable": "Native nutation and obliquity required for Earth attitude are unavailable",
        "horizon_direction_model_unavailable": "Eastern horizon direction requires a valid coherent native house-angle model",
        "house_projection_precision_unavailable": "House-plane direction or its half-open house could not be resolved at the available working precision",
        "horizon_direction_precision_unavailable": "Eastern horizon endpoint direction could not be resolved at the available working precision",
        "swiss_dependency_unavailable": "A SWIEPH physical observation lacks complete observed planet and Moon file coverage; its top-level flag cannot exclude an analytical Moon dependency",
        "ren_solar_term_point_inconsistent": "Consumed Liu Ren or Jin Kou solar-term numerical TT evidence does not match its bracket or civil instant",
        "solar_de440_invalid": "DE440 solar coefficients are missing, corrupt, or inconsistent with their declared source",
        "solar_de440_missing": "Required DE440 solar coefficient archive is missing. Download it with 'fatebridge fetch-data de440_solar', set FATEBRIDGE_DE440_SOLAR_DIR, or enable FATEBRIDGE_AUTO_DOWNLOAD_EPHEMERIS=1",
        "ephemeris_download_failed": "Failed to download or verify required ephemeris data from the configured release source",
        "solar_analytic_invalid": "Packaged analytic solar or frame coefficients are missing, corrupt, or differ from the reviewed ERFA source",
        "solar_swiss_files_required": "Explicit Swiss solar mode requires a solved crossing from Swiss planet and Moon files; analytical or linear fallback is not allowed",
        "solar_swiss_range": "Explicit Swiss solar mode does not cover the requested derived solar boundary; no shortened horizon or substitute model is returned",
        "solar_de440_range": "DE440 solar coefficients do not cover the requested TDB epoch including light time",
        "solar_spk_unavailable": "Selected solar SPK file is unavailable",
        "solar_spk_invalid": "Selected solar SPK requires valid type2 Earth, Earth-Moon barycenter and Sun segments in J2000 frame 1",
        "solar_spk_range": "Selected solar SPK does not cover the required TDB interval including solar light time",
        "solar_spk_changed": "Selected solar SPK changed during calculation",
        "solar_vsop2013_unavailable": "Selected VSOP2013 model manifest or library is unavailable",
        "solar_vsop2013_invalid": "Selected VSOP2013 bytes, initialized ABI, source profile or platform do not match the build receipt",
        "solar_vsop2013_changed": "Selected VSOP2013 manifest or library changed during calculation",
        "solar_vsop2013_range": "Selected VSOP2013 model is outside its declared working TT interval",
        "solar_vsop2013_calculation": "VSOP2013 Sun calculation returned invalid coordinates, source state or physical options",
        "solar_aa1996_unavailable": "Selected AA1996 model manifest or library is unavailable",
        "solar_aa1996_invalid": "Selected AA1996 model bytes, ABI, source profile or platform do not match the build receipt",
        "solar_aa1996_changed": "Selected AA1996 manifest or library changed during calculation",
        "solar_aa1996_range": "Selected AA1996 model is outside its declared working TT interval",
        "solar_aa1996_calculation": "AA1996 Sun calculation returned non-finite values or unexpected physical options",
        "birth_clock_source_mismatch": "Birth-clock conversion and physical calculation use inconsistent Sun sources or time-scale mappings; resolve the original clock under one coherent configuration",
        "timezone_rules_unavailable": "Declared named timezone data could not be read",
        "timezone_rules_invalid": "Declared named timezone data is not a valid TZif rule set",
        "event_clock_source_mismatch": "Event-clock conversion and native chart use inconsistent observed Sun sources or physical time axes",
        "observer_source_window_incoherent": "A geometric observer sample violates its declared epoch, coordinate contract or unchanged center-file window",
        "lunar_source_window_incoherent": "Selected lunar source intervals do not cover the complete reception light path",
        "compressed_endpoint_unresolved": "Compressed ephemeris endpoint could not be recalculated inside a consistent adjacent file context",
        "dependency_source_window_incoherent": "Physical reception and retarded dependency do not share an unchanged observed file context",
        "compressed_endpoint_unverified": "Compressed ephemeris endpoint selection is not verified for the loaded native version",
        "coordinate_contract_changed": "Native ephemeris returned a different coordinate frame or correction convention than requested",
        "coordinate_values_unavailable": "Ephemeris coordinates are missing, nonfinite, or outside their valid domain",
        "opaque_solar_barycentric_unavailable": "Opaque-Sun apparent positions could not obtain their native barycentric states",
        "opaque_solar_requires_barycentric_files": "Opaque-Sun apparent positions require actual barycentric file states; analytical fallback is not accepted",
        "light_cone_not_bracketed": "Source light cone could not be bracketed at adjacent representable epochs",
        "coordinate_motion_unavailable": "Native ephemeris did not provide the requested finite longitude motion",
        "jpl_filename_invalid": "Strict JPL kernel must be a short basename in the configured ephemeris search path",
        "jpl_file_unavailable": "Selected strict JPL kernel could not be opened",
        "jpl_kernel_invalid": "Selected strict JPL kernel is not a complete supported DE441 direct-access file",
        "jpl_kinematics_invalid": "Selected DE441 source record or analytic kinematic inputs are invalid",
        "de441_archive_missing": "Required DE441 coefficient chunk is missing. Set FATEBRIDGE_DE441_DIR to the matching release's coefficient archive directory",
        "jpl_kinematics_outside_source": "Requested analytic kinematics are outside the selected DE441 source interval",
        "jpl_mixed_request": "Strict JPL mode cannot mix an explicit analytical ephemeris request",
        "jpl_swiss_file_requirement_conflict": 'Explicit JPL selection cannot satisfy ephemeris_policy="require_data_files"; that policy requires Swiss compressed data files',
        "human_design_swiss_files_required": "Human Design requires Swiss Ephemeris compressed data files (.se1); install them with 'fatebridge fetch-ephe --profile human_design' or configure SE_EPHE_PATH",
        "jyotish_swiss_files_required": "Jyotish require_data_files mode requires Swiss Ephemeris data files (.se1); install them or configure SE_EPHE_PATH",
        "jpl_native_fallback": "Native calculation downgraded from the selected strict JPL kernel",
        "jpl_native_failed": "Native calculation failed with the selected strict JPL kernel",
        "invalid_range": "Invalid physical ephemeris file range",
        "slot_changed": "Physical ephemeris file slot changed",
        "unavailable_during": "Physical ephemeris file became unavailable during factor calculation",
        "changed_during": "Physical ephemeris file changed during factor calculation",
        "model_changed": "Physical ephemeris model changed across calculation points; install complete ephemeris segments for the declared interval and reload the runtime",
        "edition_changed": "Physical ephemeris DE header editions changed across birth-time samples",
        "changed_across": "Physical ephemeris file changed across birth-time samples",
        "solar_configuration_changed": "Ephemeris configuration changed during the Sun calculation batch",
        "solar_natal_source_mismatch": "Natal Sun source differs between the native chart and the direction calculation",
        "mixed_pair_sample_epoch_mismatch": "Native and solar birth-time samples do not share the same effective instant and TT epoch; rebuild a coherent sample set",
        "comparative_geometry_inputs": "Comparative geometry requires a coherent native factor set and the complete same-run birth-time grid, including the matching nominal TT epoch",
        "source_pattern_inputs": "Source-pattern assessment requires finite native factors and a valid reference-angle definition",
        "day_meridian_inputs": "Day-meridian inputs must match the complete same-run native grid, reference definitions, UTC/TT epochs and actual Sun observation roles",
        "physical_configuration_changed": "Ephemeris configuration changed during physical chart calculation",
        "coordinate_model_changed": "Physical ephemeris model differs between ecliptic and equatorial coordinates",
        "nominal_source_mismatch": "Physical ephemeris source differs between the nominal chart and recalculated same-epoch factors",
        "fictitious_identity": "Fictitious element slot does not identify the requested Hamburg factor; cannot label an unrelated orbit as a Hamburg factor",
        "ayanamsha_unavailable": "Native sidereal ayanamsha calculation is unavailable",
        "required_swiss_backend_unavailable": "Required Swiss Ephemeris data files are unavailable; analytical Moshier fallback is disallowed when require_swiss_files=true",
    }

    def __init__(self, reason: str) -> None:
        if reason not in self.MESSAGES:
            raise ValueError("Unknown physical-ephemeris consistency reason")
        self.reason = reason
        super().__init__(self.MESSAGES[reason])

    def as_result(self) -> dict[str, Any]:
        return {
            "error": str(self),
            "error_code": EPHEMERIS_SOURCE_ERROR_CODE,
            "status_code": 503,
            "retryable": False,
            "issues": [{"path": "runtime.ephemeris_data", "code": self.reason}],
        }


class ValidationIssue(BaseModel):
    """A field or domain rule the caller can use to diagnose a failure."""

    path: str
    code: str
    message: str | None = None
    constraints: dict[str, object] | None = None


class ErrorEnvelope(BaseModel):
    error: Any
    error_code: ErrorCode
    retryable: bool
    issues: list[ValidationIssue] | None = None
    run_metadata: dict[str, Any] | None = None


class ParameterError(ValueError):
    """A caller-correctable parameter failure with public field paths."""

    def __init__(
        self,
        message: str,
        issues: list[dict[str, object]],
        *,
        status_code: int = 422,
        error_code: ErrorCode = VALIDATION_ERROR_CODE,
    ) -> None:
        super().__init__(message)
        self.issues = issues
        self.status_code = status_code
        self.error_code = error_code

    def as_result(self) -> dict[str, Any]:
        return {
            "error": str(self),
            "error_code": self.error_code,
            "status_code": self.status_code,
            "retryable": False,
            "issues": self.issues,
        }


def prefix_parameter_error(exc: ParameterError, prefix: str) -> ParameterError:
    """Prefix unprefixed birth_* field paths in a partner/party ParameterError."""
    if not prefix:
        return exc
    prefixed_issues: list[dict[str, object]] = []
    for issue in exc.issues:
        item = dict(issue)
        raw_path = item.get("path")
        if (
            isinstance(raw_path, str)
            and raw_path.startswith("birth_")
            and not raw_path.startswith(prefix)
        ):
            item["path"] = f"{prefix}{raw_path}"
        prefixed_issues.append(item)
    msg = str(exc)
    for token in (
        "birth_utc_offset",
        "birth_timezone",
        "birth_longitude",
        "birth_latitude",
        "birth_place",
        "birth_hour",
        "birth_minute",
        "birth_second",
        "birth_date",
        "birth_time",
    ):
        if token in msg and f"{prefix}{token}" not in msg:
            msg = msg.replace(token, f"{prefix}{token}")
    return ParameterError(
        msg,
        prefixed_issues,
        status_code=exc.status_code,
        error_code=exc.error_code,
    )


def prefix_local_clock_error(exc: LocalClockError, prefix: str) -> LocalClockError:
    """Prefix unprefixed birth_* field paths in a partner/party LocalClockError."""
    if not prefix:
        return exc
    prefixed_issues: list[dict[str, object]] | None = None
    if exc.issues is not None:
        prefixed_issues = []
        for issue in exc.issues:
            item = dict(issue)
            raw_path = item.get("path")
            if (
                isinstance(raw_path, str)
                and raw_path.startswith("birth_")
                and not raw_path.startswith(prefix)
            ):
                item["path"] = f"{prefix}{raw_path}"
            prefixed_issues.append(item)
    msg = str(exc)
    for token in (
        "birth_utc_offset",
        "birth_timezone",
        "birth_longitude",
        "birth_latitude",
        "birth_place",
        "birth_hour",
        "birth_minute",
        "birth_second",
        "birth_date",
        "birth_time",
    ):
        if token in msg and f"{prefix}{token}" not in msg:
            msg = msg.replace(token, f"{prefix}{token}")
    return LocalClockError(
        exc.code,
        msg,
        exc.moment,
        issues=prefixed_issues,
    )


class LocalClockError(ValueError):
    """Non-existent or ambiguous civil local clock moment in a timezone."""

    def __init__(
        self,
        code: str,
        message: str,
        moment: datetime,
        *,
        issues: list[dict[str, object]] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.moment = moment
        self.issues = issues


_SEMANTIC_TOOL_ALIASES: dict[str, tuple[str, ...]] = {
    "western_chart": ("astrology_chart", "western_specialized_chart"),
    "natal_chart": (
        "astrology_chart",
        "bazi_birth_chart",
        "ziwei_birth_chart",
        "vedic_chart",
    ),
    "birth_chart": (
        "bazi_birth_chart",
        "astrology_chart",
        "ziwei_birth_chart",
        "vedic_chart",
    ),
    "bazi": ("bazi_birth_chart", "bazi_timing", "bazi_compatibility"),
    "ziwei": ("ziwei_birth_chart", "ziwei_timing", "ziwei_compatibility"),
    "vedic": ("vedic_chart", "vimshottari_dasha", "vedic_compatibility"),
    "vedic_natal": ("vedic_chart",),
    "mbti": ("jungian_type",),
    "big_five": ("ipip_big_five",),
    "synastry": ("relationship_chart", "bazi_compatibility"),
    "composite": ("relationship_chart",),
    "almanac": ("almanac_window",),
    "zeji": ("almanac_window", "date_window_search"),
    "fengshui": (
        "fengshui_assess",
        "fengshui_school_analysis",
        "fengshui_flying_stars",
    ),
    "horary": ("western_event_chart",),
    "lunar": ("lunar_to_solar",),
    "rectification": ("birth_time_rectification",),
    "birth_rectification": ("birth_time_rectification",),
    "timeline": ("cross_tradition_timeline", "solar_term_timeline"),
    "life_numerology": ("numerology",),
    "life_numerology_profile": ("numerology",),
    "life_numerology_timing": ("numerology",),
    "tertiary_progression": ("western_progression",),
    "composite_tertiary": ("relationship_chart",),
    "ephemeris_calendar": ("sky_calendar",),
    "zodiac": ("chinese_zodiac",),
}


def unknown_tool_issue(
    tool: str,
    candidates: Iterable[str],
    *,
    path: str = "tool",
) -> dict[str, object]:
    """Build the shared unknown-tool diagnostic issue with semantic + fuzzy suggestions."""
    candidate_set = set(candidates)
    candidate_list = sorted(candidate_set)
    normalized = tool.strip().lower().replace("-", "_").replace(" ", "_")
    semantic = [
        item
        for item in _SEMANTIC_TOOL_ALIASES.get(normalized, ())
        if item in candidate_set
    ]
    fuzzy = difflib.get_close_matches(tool, candidate_list, n=5, cutoff=0.4)
    suggestions = list(dict.fromkeys([*semantic, *fuzzy]))[:5]
    issue: dict[str, object] = {"path": path, "code": UNKNOWN_TOOL_ERROR_CODE}
    if suggestions:
        issue["constraints"] = {"suggestions": suggestions}
    return issue


def unknown_tool_error(
    tool: str,
    candidates: Iterable[str],
    *,
    path: str = "tool",
) -> ParameterError:
    """Build the shared 404 ParameterError for unknown tool names."""
    return ParameterError(
        f"未知工具: {tool}",
        [unknown_tool_issue(tool, candidates, path=path)],
        status_code=404,
        error_code=UNKNOWN_TOOL_ERROR_CODE,
    )


_EXTRA_FIELD_SYNONYMS: dict[str, tuple[str, ...]] = {
    "params": ("arguments", "defaults", "context"),
    "input": ("arguments", "context", "subjects"),
    "payload": ("arguments", "context", "calls"),
    "args": ("arguments",),
    "kwargs": ("arguments",),
    "birth_place_name": ("birth_place",),
    "place_name": ("analysis_place", "birth_place"),
    "place": ("analysis_place", "birth_place"),
    "dob": ("birth_date",),
    "birthdate": ("birth_date",),
    "birthday": ("birth_date",),
    "birth_time_range": ("birth_time_window",),
    "window": ("birth_time_window",),
    "sex": ("gender",),
    "question": ("topic",),
    "query": ("q", "topic"),
    "q_text": ("q",),
    "date": ("birth_date", "analysis_date", "target_date"),
    "time": ("birth_time", "analysis_time"),
    "datetime": ("analysis_datetime",),
    "start_date": ("window_start", "start_year"),
    "end_date": ("window_end", "end_year"),
    "person1": ("person1_birth_date", "inner_birth_date"),
    "person2": ("person2_birth_date", "outer_birth_date"),
    "return_place": ("analysis_place",),
    "return_longitude": ("analysis_longitude",),
    "return_latitude": ("analysis_latitude",),
    "return_timezone": ("analysis_timezone",),
    "timezone": ("birth_timezone", "analysis_timezone"),
    "timezone_name": ("analysis_timezone", "birth_timezone"),
    "tz": ("analysis_timezone", "birth_timezone"),
    "lon": ("analysis_longitude", "birth_longitude"),
    "lng": ("analysis_longitude", "birth_longitude"),
    "lat": ("analysis_latitude", "birth_latitude"),
    "longitude": ("analysis_longitude", "birth_longitude"),
    "latitude": ("analysis_latitude", "birth_latitude"),
    "utc_offset": ("analysis_utc_offset", "birth_utc_offset"),
    "year": ("analysis_year", "birth_year"),
    "month": ("analysis_month", "birth_month"),
    "day": ("analysis_day", "birth_day"),
    "hour": ("analysis_hour", "birth_hour"),
    "minute": ("analysis_minute", "birth_minute"),
    "second": ("analysis_second", "birth_second"),
}


def _non_none_raw_branches(annotation: object) -> list[object]:
    """Flatten top-level union branches while preserving outer Annotated metadata."""
    if get_origin(annotation) in UNION_ORIGINS:
        branches: list[object] = []
        for member in get_args(annotation):
            if member is type(None):
                continue
            branches.extend(_non_none_raw_branches(member))
        return branches
    return [annotation]


def _match_discriminated_union_members(
    cursor_types: Sequence[object], tag: str
) -> list[object]:
    """If cursor_types contains a discriminated union matching tag, return its matched members."""
    matched: list[object] = []
    for candidate in cursor_types:
        for branch in _non_none_raw_branches(candidate):
            if get_origin(branch) is not Annotated:
                continue
            args = get_args(branch)
            base = args[0]
            discriminator: str | None = None
            for meta in args[1:]:
                disc = getattr(meta, "discriminator", None)
                if isinstance(disc, str):
                    discriminator = disc
                    break
            if discriminator is None:
                continue
            for member in non_none_branches(base):
                if not (isinstance(member, type) and issubclass(member, BaseModel)):
                    continue
                field_info = member.model_fields.get(discriminator)
                if field_info is None or field_info.annotation is None:
                    continue
                lit_type = unwrap_annotated(field_info.annotation)
                if get_origin(lit_type) is Literal and tag in get_args(lit_type):
                    matched.append(member)
    return matched


def _resolve_loc_and_fields(
    root_model: type[BaseModel] | None,
    loc: tuple[str | int, ...],
) -> tuple[tuple[str | int, ...], set[str] | None]:
    """Walk Pydantic error loc, stripping synthetic discriminator tags and resolving container fields."""
    if root_model is None:
        return loc, None
    cursor_types: list[object] = [root_model]
    public_loc: list[str | int] = []
    container_types: list[object] | None = None

    for idx, part in enumerate(loc):
        is_last = idx == len(loc) - 1
        if isinstance(part, str):
            matched_members = _match_discriminated_union_members(cursor_types, part)
            if matched_members:
                # Discriminator tag added by Pydantic is not a caller-facing path segment.
                cursor_types = matched_members
                if is_last:
                    container_types = cursor_types
                continue
        if is_last:
            container_types = cursor_types
            public_loc.append(part)
            break
        public_loc.append(part)
        next_types: list[object] = []
        expanded_cursor: list[object] = []
        for candidate in cursor_types:
            expanded_cursor.extend(non_none_branches(candidate))
        for candidate in expanded_cursor:
            if isinstance(part, int):
                origin = get_origin(candidate)
                if origin in (list, Sequence, set, frozenset):
                    args = get_args(candidate)
                    if args:
                        next_types.append(args[0])
                elif origin is tuple:
                    args = get_args(candidate)
                    if len(args) == 2 and args[1] is Ellipsis:
                        next_types.append(args[0])
                    elif 0 <= part < len(args):
                        next_types.append(args[part])
                continue
            part_str = str(part)
            if isinstance(candidate, type) and issubclass(candidate, BaseModel):
                field_info = candidate.model_fields.get(part_str)
                if field_info is None:
                    for candidate_field in candidate.model_fields.values():
                        if candidate_field.alias == part_str:
                            field_info = candidate_field
                            break
                if field_info is not None and field_info.annotation is not None:
                    next_types.append(field_info.annotation)
                continue
            origin = get_origin(candidate)
            if origin in (dict, Mapping):
                args = get_args(candidate)
                if len(args) == 2:
                    next_types.append(args[1])
        if not next_types:
            public_loc.extend(loc[idx + 1 :])
            return tuple(public_loc), None
        cursor_types = next_types

    if container_types is None:
        return tuple(public_loc), None
    fields: set[str] = set()
    for candidate in container_types:
        for concrete in non_none_branches(candidate):
            if isinstance(concrete, type) and issubclass(concrete, BaseModel):
                fields.update(concrete.model_fields.keys())
    return tuple(public_loc), (fields or None)


def validation_error_result(
    error: ValidationError,
    *,
    allowed_fields: Collection[str] | None = None,
    root_model: type[BaseModel] | None = None,
) -> dict[str, Any]:
    """Return validator feedback to the caller without attaching the input body."""
    return validation_issues_result(
        error.errors(include_input=False, include_url=False),
        allowed_fields=allowed_fields,
        root_model=root_model,
    )


_NON_CONSTRAINT_CTX_KEYS = frozenset(
    {
        "error",
        "path",
        "class_name",
        "reason",
        "input_type",
        "strict",
        "discriminator",
    }
)


def _is_json_constraint_value(value: object) -> bool:
    if value is None or isinstance(value, (str, int, float, bool)):
        return True
    if isinstance(value, (list, tuple)):
        return all(_is_json_constraint_value(item) for item in value)
    if isinstance(value, dict):
        return all(
            isinstance(k, str) and _is_json_constraint_value(v)
            for k, v in value.items()
        )
    return False


def validation_issues_result(
    entries: Sequence[ErrorDetails],
    *,
    allowed_fields: Collection[str] | None = None,
    root_model: type[BaseModel] | None = None,
) -> dict[str, Any]:
    # note (Pydantic): Keep typed native source faults carried in ctx.error.
    for item in entries:
        cause = (item.get("ctx") or {}).get("error")
        if isinstance(cause, EphemerisSourceError):
            return cause.as_result()
    issues: list[dict[str, object]] = []
    message = "请求参数无效"
    for item in entries:
        loc = item["loc"]
        context = item.get("ctx") or {}
        code = item["type"]
        public_loc, resolved_target_fields = _resolve_loc_and_fields(
            root_model, tuple(loc)
        )
        path = ".".join(str(part) for part in public_loc)
        cause = context.get("error")
        if isinstance(cause, ParameterError):
            issues.extend(
                {
                    "message": str(cause),
                    **issue,
                    "path": (
                        f"{path}.{issue['path']}"
                        if (
                            path
                            and issue["path"]
                            and issue["path"] != "request"
                            and path != str(issue["path"])
                            and not path.endswith(f".{issue['path']}")
                        )
                        else (path or issue["path"])
                    ),
                }
                for issue in cause.issues
            )
            continue
        constraints: dict[str, object] = {
            key: value
            for key, value in context.items()
            if key not in _NON_CONSTRAINT_CTX_KEYS and _is_json_constraint_value(value)
        }
        extra_hint: str | None = None
        if code == "extra_forbidden" and public_loc:
            target_fields = resolved_target_fields
            if target_fields is None and allowed_fields and len(public_loc) == 1:
                target_fields = set(allowed_fields)
            if target_fields:
                sorted_fields = sorted(target_fields)
                constraints["allowed_fields"] = sorted_fields
                if "suggestions" not in constraints:
                    unknown_name = str(public_loc[-1])
                    synonym_hits = [
                        candidate
                        for candidate in _EXTRA_FIELD_SYNONYMS.get(
                            unknown_name.lower(), ()
                        )
                        if candidate in target_fields
                    ]
                    fuzzy_hits = difflib.get_close_matches(
                        unknown_name, sorted_fields, n=5, cutoff=0.5
                    )
                    suggestions = list(dict.fromkeys([*synonym_hits, *fuzzy_hits]))[:5]
                    if {"tool", "arguments"}.issubset(
                        target_fields
                    ) and not synonym_hits:
                        if "subject" in target_fields:
                            extra_hint = "工具专属参数应放在 calls[].arguments 对象内"
                        elif "as_of" in target_fields:
                            extra_hint = "工具专属参数应放在 arguments 对象内"
                        if extra_hint:
                            constraints["hint"] = extra_hint
                        if "arguments" not in suggestions:
                            suggestions = ["arguments", *suggestions][:5]
                    if suggestions:
                        constraints["suggestions"] = suggestions
        if field := context.get("path"):
            field_str = str(field)
            if not path:
                path = field_str
            elif path != field_str and not path.endswith(f".{field_str}"):
                path = f"{path}.{field_str}"
        issue_message = item["msg"]
        if extra_hint:
            issue_message = f"{issue_message}（{extra_hint}）"
        if code == "json_invalid":
            path = "request"
            if loc:
                constraints["position"] = loc[0]
            if cause:
                issue_message = f"{issue_message}: {cause}"
        elif code == "value_error" and isinstance(cause, ValueError):
            issue_message = str(cause) or issue_message
        if message == "请求参数无效" and code in {
            "unsupported_house_system",
            "invalid_house_system",
            "invalid_house_code",
            "unresolved_timezone_offset",
        }:
            message = issue_message
        issue: dict[str, object] = {
            "path": path or "request",
            "code": code,
            "message": issue_message,
        }
        if constraints:
            issue["constraints"] = constraints
        issues.append(issue)
    return {
        "error": message,
        "error_code": VALIDATION_ERROR_CODE,
        "status_code": 422,
        "retryable": False,
        "issues": issues,
    }


def handle_calculation_error(
    error: Exception,
    operation: str,
    *,
    allowed_fields: Collection[str] | None = None,
    root_model: type[BaseModel] | None = None,
) -> dict[str, Any]:
    """Return caller diagnostics and log only exception identity and stack locations."""
    if isinstance(error, ValidationError):
        return validation_error_result(
            error, allowed_fields=allowed_fields, root_model=root_model
        )
    if isinstance(error, ParameterError):
        return error.as_result()
    if isinstance(error, DomainSourceError):
        logger.error(f"{operation} failed ({type(error).__name__}: {error.reason})")
        return error.as_result()

    if (
        isinstance(error, PydanticCustomError)
        and error.type == "unresolved_timezone_offset"
    ):
        return {
            "error": UNRESOLVED_OFFSET_MESSAGE,
            "error_code": VALIDATION_ERROR_CODE,
            "status_code": 422,
            "retryable": False,
            "issues": [{"path": "request", "code": error.type}],
        }

    if isinstance(error, LocalClockError):
        return {
            "error": str(error).strip() or f"{operation}输入无效",
            "error_code": VALIDATION_ERROR_CODE,
            "status_code": 400,
            "retryable": False,
            "issues": (
                list(error.issues)
                if error.issues
                else [{"path": "request", "code": error.code}]
            ),
        }

    if isinstance(error, ValueError):
        payload: dict[str, Any] = {
            "error": str(error).strip() or f"{operation}输入无效",
            "error_code": VALIDATION_ERROR_CODE,
            "status_code": 400,
            "retryable": False,
        }
        error_issues = getattr(error, "issues", None)
        if isinstance(error_issues, list) and error_issues:
            payload["issues"] = error_issues
        return payload

    cause = error.__cause__ or error
    frames = " -> ".join(
        f"{frame.f_globals.get('__name__')}.{frame.f_code.co_name}:{line}"
        for frame, line in walk_tb(cause.__traceback__)
    )
    logger.error(f"{operation} failed ({type(cause).__name__}) {frames}")
    code: ErrorCode
    if isinstance(error, EphemerisCalculationError):
        message, code, status, retryable = (
            "原生星历计算失败，请检查运行环境",
            EPHEMERIS_CALCULATION_ERROR_CODE,
            503,
            False,
        )
    elif isinstance(error, ModuleNotFoundError):
        message, code, status, retryable = (
            "所需依赖缺失，请检查运行环境",
            DEPENDENCY_ERROR_CODE,
            503,
            False,
        )
    elif isinstance(error, TimeoutError):
        message, code, status, retryable = (
            "处理超时，请稍后重试",
            TIMEOUT_ERROR_CODE,
            504,
            True,
        )
    elif type(error).__name__ == "OutputContractError":
        message, code, status, retryable = (
            "输出契约校验失败，非暂时性故障，请检查输入或联系维护者",
            INTERNAL_ERROR_CODE,
            500,
            False,
        )
    else:
        message, code, status, retryable = (
            "内部计算错误，非暂时性故障",
            INTERNAL_ERROR_CODE,
            500,
            False,
        )
    return {
        "error": f"{operation}{message}",
        "error_code": code,
        "status_code": status,
        "retryable": retryable,
    }


def usage_error_payload(
    message: str, *, issues: list[dict[str, object]] | None = None
) -> dict[str, Any]:
    """Return the shared CLI/transport usage-error envelope."""
    payload: dict[str, Any] = {
        "error": message,
        "error_code": USAGE_ERROR_CODE,
        "status_code": 400,
        "retryable": False,
    }
    if issues:
        payload["issues"] = list(issues)
    return payload


def error_response_payload(data: dict[str, Any], operation: str) -> dict[str, Any]:
    """The shared JSON error envelope used by all transports."""
    return {
        "error": data["error"],
        "error_code": data.get("error_code", INTERNAL_ERROR_CODE),
        "status_code": data.get("status_code", 500),
        "retryable": data.get("retryable", False),
        "operation": operation,
        **({"issues": data["issues"]} if "issues" in data else {}),
        **({"run_metadata": data["run_metadata"]} if "run_metadata" in data else {}),
    }
