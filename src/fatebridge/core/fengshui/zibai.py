"""Unified Annual, Monthly, Daily, and Hourly ZiBai flying stars + annual afflictions."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import TypeAdapter
from typing_extensions import NotRequired, TypedDict

from fatebridge.core import almanac
from fatebridge.core.fengshui.calendar import (
    SANYUAN_EPOCH_YEAR,
    sanyuan_period_bounds,
    sanyuan_period_index,
    solar_month_context,
    year_context,
    zibai_solar_segment,
)
from fatebridge.core.fengshui.directions import (
    AnnualStarInfo,
    raw_rule_data,
    wrap9,
)
from fatebridge.core.fengshui.models import AnnualRequest, MonthlyRequest
from fatebridge.core.time_window import overlaps_window, parse_window_bound
from fatebridge.utils.data import (
    BRANCH_PUNISHMENT_TARGETS,
    EARTHLY_BRANCHES,
    HEAVENLY_STEMS,
)

_BRANCHES = tuple(EARTHLY_BRANCHES)
_STEMS = tuple(HEAVENLY_STEMS)
_GANZHI_60 = tuple(f"{_STEMS[i % 10]}{_BRANCHES[i % 12]}" for i in range(60))

_BRANCH_TO_DIRECTION = {
    "子": "north",
    "丑": "northeast",
    "寅": "northeast",
    "卯": "east",
    "辰": "southeast",
    "巳": "southeast",
    "午": "south",
    "未": "southwest",
    "申": "southwest",
    "酉": "west",
    "戌": "northwest",
    "亥": "northwest",
}

# 三合局冲煞: 申子辰->south, 寅午戌->north, 巳酉丑->east, 亥卯未->west
_SANSHA_BY_BRANCH: dict[str, tuple[str, tuple[str, ...]]] = {
    "申": ("south", ("巳", "午", "未")),
    "子": ("south", ("巳", "午", "未")),
    "辰": ("south", ("巳", "午", "未")),
    "寅": ("north", ("亥", "子", "丑")),
    "午": ("north", ("亥", "子", "丑")),
    "戌": ("north", ("亥", "子", "丑")),
    "巳": ("east", ("寅", "卯", "辰")),
    "酉": ("east", ("寅", "卯", "辰")),
    "丑": ("east", ("寅", "卯", "辰")),
    "亥": ("west", ("申", "酉", "戌")),
    "卯": ("west", ("申", "酉", "戌")),
    "未": ("west", ("申", "酉", "戌")),
}

# 年家力士四维方位: 亥子丑->艮(northeast), 寅卯辰->巽(southeast), 巳午未->坤(southwest), 申酉戌->乾(northwest)
_LISHI_BY_BRANCH: dict[str, str] = {
    "亥": "northeast",
    "子": "northeast",
    "丑": "northeast",
    "寅": "southeast",
    "卯": "southeast",
    "辰": "southeast",
    "巳": "southwest",
    "午": "southwest",
    "未": "southwest",
    "申": "northwest",
    "酉": "northwest",
    "戌": "northwest",
}
_SANSHA_ROLES: tuple[Literal["jiesha", "zaisha", "suisha"], ...] = (
    "jiesha",
    "zaisha",
    "suisha",
)

# Hourly ZiBai: (yang_dun_zi_star, yin_dun_zi_star)
_HOURLY_ANCHOR_BY_BRANCH: dict[str, tuple[int, int]] = {
    "子": (1, 9),
    "午": (1, 9),
    "卯": (1, 9),
    "酉": (1, 9),
    "辰": (4, 6),
    "戌": (4, 6),
    "丑": (4, 6),
    "未": (4, 6),
    "寅": (7, 3),
    "申": (7, 3),
    "巳": (7, 3),
    "亥": (7, 3),
}


class _CenterPalace(TypedDict):
    direction: str
    label: str
    palace_number: int
    trigram: str | None
    element: str


class MonthlyRuleset(TypedDict):
    ruleset_id: str
    version: str
    method: str
    source_ids: list[str]
    scope: str


class MonthlyYearGroup(TypedDict):
    branches: list[str]
    first_month_center: int


class MonthlyBundle(TypedDict):
    bundle_version: str
    ruleset: MonthlyRuleset
    year_groups: list[MonthlyYearGroup]


class AnnualPalaceEntry(TypedDict):
    direction: str
    palace_number: int
    trigram: str | None
    annual_star_number: int
    annual_star: AnnualStarInfo


class DailyPalaceEntry(TypedDict):
    direction: str
    palace_number: int
    trigram: str | None
    daily_star_number: int
    daily_star: AnnualStarInfo


class HourlyPalaceEntry(TypedDict):
    direction: str
    palace_number: int
    trigram: str | None
    hourly_star_number: int
    hourly_star: AnnualStarInfo


class MonthlyPalaceEntry(TypedDict):
    direction: str
    palace_number: int
    trigram: str | None
    monthly_star_number: int
    monthly_star: AnnualStarInfo


class BranchDirection(TypedDict):
    branch: str
    direction: str


class SanshaMountain(TypedDict):
    role: Literal["jiesha", "zaisha", "suisha"]
    mountain: str
    direction: str


class SanshaInfo(TypedDict):
    direction: str
    branches: list[str]
    mountains: list[SanshaMountain]


class LishiInfo(TypedDict):
    direction: str
    trigram: str


class SuixingInfo(TypedDict):
    branch: str
    direction: str
    self_punishment: bool


class AnjianshaInfo(TypedDict):
    direction: str
    trigger_star_number: int
    taisui_direction: str


class StarDirection(TypedDict):
    star_number: int
    direction: str


class AnnualAfflictions(TypedDict):
    year_branch: str
    taisui: BranchDirection
    suipo: BranchDirection
    sansha: SanshaInfo
    wuhuang: StarDirection
    erhei: StarDirection
    lishi: LishiInfo
    suixing: SuixingInfo
    anjiansha: AnjianshaInfo


class PeriodWindow(TypedDict):
    number: int
    start_year: int
    end_year: int


class AnnualPeriodItem(TypedDict):
    effective_year: int
    start: str | None
    end: str | None
    center_star_number: int
    palaces: dict[str, AnnualPalaceEntry]
    annual_afflictions: AnnualAfflictions
    current_period: PeriodWindow


class AnnualStarsResult(TypedDict):
    status: Literal["partial", "complete"]
    time_context: Mapping[str, object]
    palaces: dict[str, AnnualPalaceEntry]
    missing_inputs: list[str]
    effective_year: NotRequired[int]
    center_star_number: NotRequired[int]
    annual_afflictions: NotRequired[AnnualAfflictions]
    flight_path: NotRequired[list[str]]
    current_period: NotRequired[PeriodWindow]
    periods: NotRequired[list[AnnualPeriodItem]]
    window_matched: NotRequired[bool]


class DailySegment(TypedDict):
    anchor_term: str
    dun_half: str
    jiazi_anchor_star: int
    progression_direction: str


class DailyStarsResult(TypedDict):
    status: Literal["complete"]
    local_moment: str
    day_ganzhi: str
    day_branch: str
    jiazi_index: int
    segment: DailySegment
    center_star_number: int
    palaces: dict[str, DailyPalaceEntry]
    within_palace_flight: Literal["forward", "reverse"]


class HourlyStarsResult(TypedDict):
    status: Literal["complete"]
    hourly_dun_rule: Literal["nearest_jiazi", "solstice_split"]
    dun_boundary_basis: str
    local_moment: str
    day_ganzhi: str
    day_branch: str
    hour_branch: str
    hour_index: int
    dun_half: str
    zi_anchor_star: int
    progression_direction: Literal["ascending", "descending"]
    center_star_number: int
    palaces: dict[str, HourlyPalaceEntry]
    within_palace_flight: Literal["forward", "reverse"]


class MonthlyPeriodItem(TypedDict):
    effective_solar_year: int
    solar_month_number: int
    month_branch: str | None
    year_branch: str
    start: str | None
    end: str | None
    center_star_number: int
    palaces: dict[str, MonthlyPalaceEntry]


class MonthlyStarsResult(TypedDict):
    status: Literal["partial", "complete"]
    time_context: Mapping[str, object]
    palaces: dict[str, MonthlyPalaceEntry]
    missing_inputs: list[str]
    year_branch: NotRequired[str]
    year_group: NotRequired[MonthlyYearGroup]
    center_star_number: NotRequired[int]
    flight_path: NotRequired[list[str]]
    daily_stars: NotRequired[DailyStarsResult]
    hourly_stars: NotRequired[HourlyStarsResult]
    periods: NotRequired[list[MonthlyPeriodItem]]
    window_matched: NotRequired[bool]


class PalaceOverlayEntry(TypedDict, total=False):
    natal_period_star: int
    natal_mountain_star: int
    natal_facing_star: int
    annual_star: int
    monthly_star: int
    daily_star: int
    hourly_star: int


_MONTHLY_BUNDLE_ADAPTER = TypeAdapter(MonthlyBundle)

_CENTER_PALACE: _CenterPalace = {
    "direction": "c",
    "label": "中",
    "palace_number": 5,
    "trigram": None,
    "element": "earth",
}


@lru_cache(maxsize=1)
def _monthly_bundle() -> MonthlyBundle:
    path = Path(__file__).parents[2] / "data/fengshui/monthly-v1.json"
    return _MONTHLY_BUNDLE_ADAPTER.validate_json(path.read_bytes())


def _fly_palace_steps(
    center: int,
    *,
    reverse: bool = False,
) -> list[tuple[str, int, str | None, int, AnnualStarInfo]]:
    directions = raw_rule_data("directions")
    stars = raw_rule_data("annual_stars")
    flight_path = raw_rule_data("flight_path")
    step = -1 if reverse else 1
    steps: list[tuple[str, int, str | None, int, AnnualStarInfo]] = []
    for index, direction in enumerate(flight_path):
        number = wrap9(center + step * index)
        info = directions.get(direction)
        palace_number = (
            info["palace_number"]
            if info is not None
            else _CENTER_PALACE["palace_number"]
        )
        trigram: str | None = (
            info["trigram"] if info is not None else _CENTER_PALACE["trigram"]
        )
        steps.append((direction, palace_number, trigram, number, stars[str(number)]))
    return steps


def annual_afflictions(
    year: int, palaces: Mapping[str, AnnualPalaceEntry]
) -> AnnualAfflictions:
    """Compute classical annual afflictions: 太岁, 岁破, 三煞, 五黄, 二黑, 力士, 岁刑, 暗建煞."""
    directions = raw_rule_data("directions")
    flight_path = raw_rule_data("flight_path")
    b_idx = (year - 4) % 12
    branch = _BRANCHES[b_idx]
    opp_branch = _BRANCHES[(b_idx + 6) % 12]
    taisui_dir = _BRANCH_TO_DIRECTION[branch]
    sansha_dir, sansha_branches = _SANSHA_BY_BRANCH[branch]
    wuhuang_dir = next(d for d, p in palaces.items() if p["annual_star_number"] == 5)
    erhei_dir = next(d for d, p in palaces.items() if p["annual_star_number"] == 2)
    lishi_dir = _LISHI_BY_BRANCH[branch]
    suixing_branch = BRANCH_PUNISHMENT_TARGETS[branch]
    taisui_star = palaces[taisui_dir]["annual_star_number"]
    anjian_dir = flight_path[(5 - taisui_star) % 9]
    return {
        "year_branch": branch,
        "taisui": {"branch": branch, "direction": taisui_dir},
        "suipo": {"branch": opp_branch, "direction": _BRANCH_TO_DIRECTION[opp_branch]},
        "sansha": {
            "direction": sansha_dir,
            "branches": list(sansha_branches),
            "mountains": [
                {
                    "role": role,
                    "mountain": b,
                    "direction": _BRANCH_TO_DIRECTION[b],
                }
                for role, b in zip(_SANSHA_ROLES, sansha_branches)
            ],
        },
        "wuhuang": {"star_number": 5, "direction": wuhuang_dir},
        "erhei": {"star_number": 2, "direction": erhei_dir},
        "lishi": {
            "direction": lishi_dir,
            "trigram": directions[lishi_dir]["trigram"],
        },
        "suixing": {
            "branch": suixing_branch,
            "direction": _BRANCH_TO_DIRECTION[suixing_branch],
            "self_punishment": suixing_branch == branch,
        },
        "anjiansha": {
            "direction": anjian_dir,
            "trigger_star_number": taisui_star,
            "taisui_direction": taisui_dir,
        },
    }


def _localize_date_only_bound(value: str, timezone_name: str, *, is_end: bool) -> str:
    stripped = value.strip()
    if len(stripped) == 10 and stripped[4] == "-" and stripped[7] == "-":
        from fatebridge.core.time_window import parse_local_window_bound

        return parse_local_window_bound(
            stripped, timezone_name, is_end=is_end
        ).isoformat()
    if any(ch in stripped for ch in ("T", "t", " ")):
        from fatebridge.core.time_window import has_tz_offset
        from fatebridge.utils.timezones import parse_timezone_name

        if not has_tz_offset(stripped):
            parsed = datetime.fromisoformat(
                stripped.replace(" ", "T").replace("t", "T")
            )
            if parsed.tzinfo is None:
                return parsed.replace(
                    tzinfo=parse_timezone_name(timezone_name)
                ).isoformat()
    return value


def _half_open_overlaps_window(
    valid_from: object,
    valid_until: object,
    window_start: str | None,
    window_end: str | None,
) -> bool:
    start = valid_from if isinstance(valid_from, str) else None
    end = valid_until if isinstance(valid_until, str) else None
    if not overlaps_window(start, end, window_start, window_end):
        return False
    if end is not None and window_start is not None:
        if parse_window_bound(end, is_end=False) <= parse_window_bound(
            window_start, is_end=False
        ):
            return False
    return True


def _annual_year_payload(
    year: int,
) -> tuple[int, dict[str, AnnualPalaceEntry], AnnualAfflictions, PeriodWindow]:
    center = wrap9(1 - (year - SANYUAN_EPOCH_YEAR))
    palaces: dict[str, AnnualPalaceEntry] = {
        direction: {
            "direction": direction,
            "palace_number": palace_number,
            "trigram": trigram,
            "annual_star_number": number,
            "annual_star": star,
        }
        for direction, palace_number, trigram, number, star in _fly_palace_steps(center)
    }
    period_number, period_start, period_end = sanyuan_period_bounds(
        sanyuan_period_index(year)
    )
    current_period: PeriodWindow = {
        "number": period_number,
        "start_year": period_start,
        "end_year": period_end,
    }
    return center, palaces, annual_afflictions(year, palaces), current_period


def annual_stars(req: AnnualRequest) -> AnnualStarsResult:
    if (
        req.effective_year is None
        and req.analysis_datetime is None
        and req.window_start is not None
        and req.window_end is not None
    ):
        ws_str = _localize_date_only_bound(
            req.window_start, req.analysis_timezone, is_end=False
        )
        we_str = _localize_date_only_bound(
            req.window_end, req.analysis_timezone, is_end=True
        )
        ws = parse_window_bound(ws_str, is_end=False)
        we = parse_window_bound(we_str, is_end=True)
        ws_ctx = year_context(None, ws, req.analysis_timezone)
        we_ctx = year_context(None, we, req.analysis_timezone)
        ws_uncertain = ws_ctx.get("effective_year_status") == "requires_confirmation"
        we_uncertain = we_ctx.get("effective_year_status") == "requires_confirmation"
        needs_confirm = ws_uncertain or we_uncertain
        periods: list[AnnualPeriodItem] = []
        for y in range(max(1800, ws.year - 1), min(2199, we.year + 1) + 1):
            y_ctx = year_context(y, None, req.analysis_timezone)
            v_from = y_ctx.get("valid_from")
            v_until = y_ctx.get("valid_until")
            if _half_open_overlaps_window(v_from, v_until, ws_str, we_str):
                center, palaces, afflictions, current_period = _annual_year_payload(y)
                periods.append(
                    {
                        "effective_year": y,
                        "start": v_from if isinstance(v_from, str) else None,
                        "end": v_until if isinstance(v_until, str) else None,
                        "center_star_number": center,
                        "palaces": palaces,
                        "annual_afflictions": afflictions,
                        "current_period": current_period,
                    }
                )
        time_ctx: dict[str, Any] = {
            "timezone_name": req.analysis_timezone,
            "year_boundary": "lichun",
            "interval_policy": "start_inclusive_end_exclusive",
            "input_basis": "time_window_scan",
            "window_start": req.window_start,
            "window_end": req.window_end,
        }
        if needs_confirm:
            time_ctx["boundary_confirmation_required"] = True
            time_ctx["effective_year_status"] = "requires_confirmation"
        return {
            "status": "partial" if needs_confirm else "complete",
            "time_context": time_ctx,
            "palaces": {},
            "periods": periods,
            "flight_path": list(raw_rule_data("flight_path")),
            "missing_inputs": (
                ["annual_stars.confirmed_effective_year_due_to_boundary_precision"]
                if needs_confirm
                else []
            ),
        }

    time = year_context(
        req.effective_year, req.analysis_datetime, req.analysis_timezone
    )
    year = time["effective_year"]
    if time.get("effective_year_status") == "requires_confirmation":
        return {
            "status": "partial",
            "time_context": time,
            "palaces": {},
            "missing_inputs": [
                "annual_stars.confirmed_effective_year_due_to_boundary_precision"
            ],
        }
    if year is None:
        return {
            "status": "partial",
            "time_context": time,
            "palaces": {},
            "missing_inputs": ["annual_stars.analysis_datetime_or_effective_year"],
        }
    has_window = req.window_start is not None or req.window_end is not None
    if has_window:
        ann_ws = (
            _localize_date_only_bound(
                req.window_start, req.analysis_timezone, is_end=False
            )
            if req.window_start is not None
            else None
        )
        ann_we = (
            _localize_date_only_bound(
                req.window_end, req.analysis_timezone, is_end=True
            )
            if req.window_end is not None
            else None
        )
    else:
        ann_ws = ann_we = None
    if has_window and not _half_open_overlaps_window(
        time.get("valid_from"),
        time.get("valid_until"),
        ann_ws,
        ann_we,
    ):
        return {
            "status": "complete",
            "time_context": time,
            "palaces": {},
            "periods": [],
            "window_matched": False,
            "missing_inputs": [],
        }
    center, palaces, afflictions, current_period = _annual_year_payload(year)
    result: AnnualStarsResult = {
        "status": "complete",
        "effective_year": year,
        "time_context": time,
        "center_star_number": center,
        "palaces": palaces,
        "annual_afflictions": afflictions,
        "flight_path": list(raw_rule_data("flight_path")),
        "current_period": current_period,
        "missing_inputs": [],
    }
    if has_window:
        result["window_matched"] = True
    return result


def daily_stars(moment: datetime, timezone_name: str) -> DailyStarsResult:
    """Compute 《紫白诀》 Daily ZiBai with 晚子时 (23:00–23:59) 子初换日 rollover and 9-palace flight."""
    local = almanac.localize_datetime(moment, timezone_name)
    # 子初换日: 23:00-23:59 (晚子时) advances day pillar and ZiBai daily segment to the next civil day.
    effective_local = local + timedelta(days=1) if local.hour >= 23 else local
    day_gz = almanac.get_day_ganzhi(
        effective_local.year, effective_local.month, effective_local.day
    )
    jiazi_index = _GANZHI_60.index(day_gz)
    segment = zibai_solar_segment(effective_local, timezone_name)
    center = wrap9(segment["jiazi_anchor_star"] + segment["step"] * jiazi_index)
    is_yin = segment["dun_half"] == "yin_dun"
    palaces: dict[str, DailyPalaceEntry] = {
        direction: {
            "direction": direction,
            "palace_number": palace_number,
            "trigram": trigram,
            "daily_star_number": number,
            "daily_star": star,
        }
        for direction, palace_number, trigram, number, star in _fly_palace_steps(
            center, reverse=is_yin
        )
    }
    return {
        "status": "complete",
        "local_moment": local.isoformat(),
        "day_ganzhi": day_gz,
        "day_branch": day_gz[1],
        "jiazi_index": jiazi_index,
        "segment": {
            "anchor_term": segment["anchor_term"],
            "dun_half": segment["dun_half"],
            "jiazi_anchor_star": segment["jiazi_anchor_star"],
            "progression_direction": segment["progression_direction"],
        },
        "center_star_number": center,
        "palaces": palaces,
        "within_palace_flight": "reverse" if is_yin else "forward",
    }


def hourly_stars(
    moment: datetime,
    timezone_name: str,
    *,
    hourly_dun_rule: Literal["nearest_jiazi", "solstice_split"] = "nearest_jiazi",
) -> HourlyStarsResult:
    """Compute 《紫白诀》 Hourly ZiBai with 晚子时 rollover and 9-palace yang/yin flight."""
    local = almanac.localize_datetime(moment, timezone_name)
    # 子初换日: 23:00-23:59 (晚子时) advances day pillar to the next civil day.
    effective_local = local + timedelta(days=1) if local.hour >= 23 else local
    day_gz = almanac.get_day_ganzhi(
        effective_local.year, effective_local.month, effective_local.day
    )
    day_branch = day_gz[1]
    hour_index = ((local.hour + 1) // 2) % 12
    hour_branch = _BRANCHES[hour_index]
    segment = zibai_solar_segment(
        local if hourly_dun_rule == "solstice_split" else effective_local,
        timezone_name,
        dun_rule=hourly_dun_rule,
    )
    yang_anchor, yin_anchor = _HOURLY_ANCHOR_BY_BRANCH[day_branch]
    is_yang = segment["dun_half"] == "yang_dun"
    zi_anchor = yang_anchor if is_yang else yin_anchor
    step = 1 if is_yang else -1
    center = wrap9(zi_anchor + step * hour_index)
    palaces: dict[str, HourlyPalaceEntry] = {
        direction: {
            "direction": direction,
            "palace_number": palace_number,
            "trigram": trigram,
            "hourly_star_number": number,
            "hourly_star": star,
        }
        for direction, palace_number, trigram, number, star in _fly_palace_steps(
            center, reverse=not is_yang
        )
    }
    return {
        "status": "complete",
        "hourly_dun_rule": hourly_dun_rule,
        "dun_boundary_basis": (
            "exact_solstice_instant"
            if hourly_dun_rule == "solstice_split"
            else "nearest_jiazi_to_solstice"
        ),
        "local_moment": local.isoformat(),
        "day_ganzhi": day_gz,
        "day_branch": day_branch,
        "hour_branch": hour_branch,
        "hour_index": hour_index,
        "dun_half": segment["dun_half"],
        "zi_anchor_star": zi_anchor,
        "progression_direction": "ascending" if is_yang else "descending",
        "center_star_number": center,
        "palaces": palaces,
        "within_palace_flight": "forward" if is_yang else "reverse",
    }


def _monthly_month_payload(
    year: int, month: int
) -> tuple[str, MonthlyYearGroup, int, dict[str, MonthlyPalaceEntry]]:
    branch = _BRANCHES[(year - 4) % 12]
    group = next(g for g in _monthly_bundle()["year_groups"] if branch in g["branches"])
    center = wrap9(group["first_month_center"] - month + 1)
    palaces: dict[str, MonthlyPalaceEntry] = {
        direction: {
            "direction": direction,
            "palace_number": palace_number,
            "trigram": trigram,
            "monthly_star_number": number,
            "monthly_star": star,
        }
        for direction, palace_number, trigram, number, star in _fly_palace_steps(center)
    }
    return branch, group, center, palaces


def monthly_stars(req: MonthlyRequest) -> MonthlyStarsResult:
    if (
        req.analysis_datetime is None
        and req.effective_year is None
        and req.window_start is not None
        and req.window_end is not None
    ):
        ws_str = _localize_date_only_bound(
            req.window_start, req.analysis_timezone, is_end=False
        )
        we_str = _localize_date_only_bound(
            req.window_end, req.analysis_timezone, is_end=True
        )
        ws = parse_window_bound(ws_str, is_end=False)
        we = parse_window_bound(we_str, is_end=True)
        ws_m_ctx = solar_month_context(None, None, ws, req.analysis_timezone)
        we_m_ctx = solar_month_context(None, None, we, req.analysis_timezone)
        ws_m_uncertain = ws_m_ctx.get("month_status") == "requires_confirmation"
        we_m_uncertain = we_m_ctx.get("month_status") == "requires_confirmation"
        needs_m_confirm = ws_m_uncertain or we_m_uncertain
        periods: list[MonthlyPeriodItem] = []
        for y in range(max(1800, ws.year - 1), min(2199, we.year + 1) + 1):
            for m in range(1, 13):
                m_ctx = solar_month_context(y, m, None, req.analysis_timezone)
                v_from = m_ctx.get("valid_from")
                v_until = m_ctx.get("valid_until")
                if _half_open_overlaps_window(v_from, v_until, ws_str, we_str):
                    branch, _group, center, palaces = _monthly_month_payload(y, m)
                    m_branch = m_ctx.get("month_branch")
                    periods.append(
                        {
                            "effective_solar_year": y,
                            "solar_month_number": m,
                            "month_branch": (
                                m_branch if isinstance(m_branch, str) else None
                            ),
                            "year_branch": branch,
                            "start": v_from if isinstance(v_from, str) else None,
                            "end": v_until if isinstance(v_until, str) else None,
                            "center_star_number": center,
                            "palaces": palaces,
                        }
                    )
        m_time_ctx: dict[str, Any] = {
            "timezone_name": req.analysis_timezone,
            "year_boundary": "lichun",
            "month_boundary": "twelve_jie_instants",
            "interval_policy": "start_inclusive_end_exclusive",
            "input_basis": "time_window_scan",
            "window_start": req.window_start,
            "window_end": req.window_end,
        }
        if needs_m_confirm:
            m_time_ctx["boundary_confirmation_required"] = True
            m_time_ctx["month_status"] = "requires_confirmation"
        return {
            "status": "partial" if needs_m_confirm else "complete",
            "time_context": m_time_ctx,
            "palaces": {},
            "periods": periods,
            "flight_path": list(raw_rule_data("flight_path")),
            "missing_inputs": (
                ["monthly_stars.confirmed_solar_month_due_to_boundary_precision"]
                if needs_m_confirm
                else []
            ),
        }

    time = solar_month_context(
        req.effective_year,
        req.solar_month_number,
        req.analysis_datetime,
        req.analysis_timezone,
    )
    year = time["effective_solar_year"]
    complete = year is not None and time["solar_month_number"] is not None
    has_window = req.window_start is not None or req.window_end is not None
    if has_window:
        mon_ws = (
            _localize_date_only_bound(
                req.window_start, req.analysis_timezone, is_end=False
            )
            if req.window_start is not None
            else None
        )
        mon_we = (
            _localize_date_only_bound(
                req.window_end, req.analysis_timezone, is_end=True
            )
            if req.window_end is not None
            else None
        )
    else:
        mon_ws = mon_we = None
    if (
        complete
        and has_window
        and not _half_open_overlaps_window(
            time.get("valid_from"),
            time.get("valid_until"),
            mon_ws,
            mon_we,
        )
    ):
        return {
            "status": "complete",
            "time_context": time,
            "palaces": {},
            "periods": [],
            "window_matched": False,
            "missing_inputs": [],
        }

    result: MonthlyStarsResult = {
        "status": "complete" if complete else "partial",
        "time_context": time,
        "palaces": {},
        "missing_inputs": (
            [
                (
                    "monthly_stars.confirmed_solar_month_due_to_boundary_precision"
                    if time.get("month_status") == "requires_confirmation"
                    else "monthly_stars.analysis_datetime_or_confirmed_effective_year_and_solar_month"
                )
            ]
            if not complete
            else []
        ),
    }
    if complete:
        assert year is not None
        month = time["solar_month_number"]
        branch, group, center, palaces = _monthly_month_payload(year, month)
        result["year_branch"] = branch
        result["year_group"] = {
            "branches": list(group["branches"]),
            "first_month_center": group["first_month_center"],
        }
        result["center_star_number"] = center
        result["palaces"] = palaces
        result["flight_path"] = list(raw_rule_data("flight_path"))
        if has_window:
            result["window_matched"] = True
    if req.analysis_datetime is not None:
        result["daily_stars"] = daily_stars(
            req.analysis_datetime, req.analysis_timezone
        )
        result["hourly_stars"] = hourly_stars(
            req.analysis_datetime,
            req.analysis_timezone,
            hourly_dun_rule=req.hourly_dun_rule,
        )
    return result


def build_palace_overlay(
    layers: Mapping[str, object],
) -> dict[str, PalaceOverlayEntry] | None:
    """Build 9-palace star stack overlaying xuankong_natal, annual, monthly, daily, hourly."""
    natal_layer = layers.get("xuankong_natal")
    natal_candidates = (
        natal_layer.get("candidates")
        if isinstance(natal_layer, Mapping) and natal_layer.get("status") == "complete"
        else None
    )
    natal_chart = (
        natal_candidates[0]
        if isinstance(natal_candidates, list) and len(natal_candidates) == 1
        else None
    )
    natal_palaces = (
        natal_chart.get("palaces")
        if isinstance(natal_chart, Mapping) and bool(natal_chart)
        else None
    )
    annual_layer = layers.get("annual_stars")
    annual_palaces = (
        annual_layer.get("palaces") if isinstance(annual_layer, Mapping) else None
    )
    monthly_layer = layers.get("monthly_stars")
    monthly_palaces = (
        monthly_layer.get("palaces") if isinstance(monthly_layer, Mapping) else None
    )
    daily_layer = (
        monthly_layer.get("daily_stars") if isinstance(monthly_layer, Mapping) else None
    )
    daily_palaces = (
        daily_layer.get("palaces") if isinstance(daily_layer, Mapping) else None
    )
    hourly_layer = (
        monthly_layer.get("hourly_stars")
        if isinstance(monthly_layer, Mapping)
        else None
    )
    hourly_palaces = (
        hourly_layer.get("palaces") if isinstance(hourly_layer, Mapping) else None
    )

    if not any(
        (
            isinstance(natal_palaces, Mapping) and bool(natal_palaces),
            isinstance(annual_palaces, Mapping) and bool(annual_palaces),
            isinstance(monthly_palaces, Mapping) and bool(monthly_palaces),
            isinstance(daily_palaces, Mapping) and bool(daily_palaces),
        )
    ):
        return None

    overlay: dict[str, PalaceOverlayEntry] = {}
    for direction in raw_rule_data("flight_path"):
        entry: PalaceOverlayEntry = {}
        if isinstance(natal_palaces, Mapping):
            np = natal_palaces.get(direction)
            if isinstance(np, Mapping):
                p_star = np.get("period_star_number")
                m_star = np.get("mountain_star_number")
                f_star = np.get("facing_star_number")
                if isinstance(p_star, int):
                    entry["natal_period_star"] = p_star
                if isinstance(m_star, int):
                    entry["natal_mountain_star"] = m_star
                if isinstance(f_star, int):
                    entry["natal_facing_star"] = f_star
        if isinstance(annual_palaces, Mapping):
            ap = annual_palaces.get(direction)
            if isinstance(ap, Mapping):
                a_star = ap.get("annual_star_number")
                if isinstance(a_star, int):
                    entry["annual_star"] = a_star
        if isinstance(monthly_palaces, Mapping):
            mp = monthly_palaces.get(direction)
            if isinstance(mp, Mapping):
                mo_star = mp.get("monthly_star_number")
                if isinstance(mo_star, int):
                    entry["monthly_star"] = mo_star
        if isinstance(daily_palaces, Mapping):
            dp = daily_palaces.get(direction)
            if isinstance(dp, Mapping):
                d_star = dp.get("daily_star_number")
                if isinstance(d_star, int):
                    entry["daily_star"] = d_star
        if isinstance(hourly_palaces, Mapping):
            hp = hourly_palaces.get(direction)
            if isinstance(hp, Mapping):
                h_star = hp.get("hourly_star_number")
                if isinstance(h_star, int):
                    entry["hourly_star"] = h_star
        overlay[direction] = entry
    return overlay
