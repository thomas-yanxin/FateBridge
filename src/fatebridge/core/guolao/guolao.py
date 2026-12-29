"""Core Guolao Xingzong chart calculation: 7 luminaries, 4 extras, 命度, 身宫, 化曜, 33神煞, 恩用难仇."""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import datetime, timezone
from fractions import Fraction
from typing import Any, Literal

from fatebridge.core.astro import runtime
from fatebridge.core.astro.astrology_tables import (
    SIGN_LABELS_ZH,
)
from fatebridge.core.astro.birth import AstroBirthInfo, require_resolved_birth_timezone
from fatebridge.core.astro.geometry import _sign_name, _week_ruler
from fatebridge.core.astro.parts import _build_houses, _build_planet_record
from fatebridge.core.guolao import moira
from fatebridge.core.guolao.classical import (
    BODY_EN_BY_ZH,
    BODY_ZH_BY_EN,
    BRANCHES,
    ELEMENT_EN_BY_ZH,
    GOD_ZH_BY_EN,
    PALACE_BRANCHES,
    PALACE_LORDS,
    RELATION_EN_BY_ZH,
    SEVEN_LUMINARY_IDS,
    body_relation_role,
    compute_all_33_gods,
    counting_anchor,
    dongwei_daxian,
    en_yong_nan_chou_table,
    hua_yao_for_stem,
)
from fatebridge.core.guolao.classical import life_branch as compute_life_branch
from fatebridge.core.guolao.classical import palace_branches as compute_palace_branches
from fatebridge.core.guolao.classical import relation
from fatebridge.core.guolao.ephemeris import (
    MansionFrame,
    fast_lichun_year,
    is_zi_shen_precession_inverted,
    mansion_at,
    positions,
)
from fatebridge.utils.astro_vocab import (
    canonical_body_id,
    canonical_element_id,
    canonical_modality_id,
    canonical_sign_id,
)
from fatebridge.utils.civil_time import utc_calendar
from fatebridge.utils.data import year_ganzhi
from fatebridge.utils.timezones import validate_local_clock

POLICIES = (
    "term_instants",
    "source_solar_days_winter_exclusive",
    "source_solar_days_winter_inclusive",
)

RULESET = "guolao_classical_v8"
EDITION = "tohoku_luwei_10020000001141"

LifeDegreeMethod = Literal["sun_degree_in_palace", "ascendant"]


def _season(solar_longitude: float) -> str:
    angle = solar_longitude % 360
    if 315 <= angle or angle < 45:
        return "spring"
    if 45 <= angle < 135:
        return "summer"
    if 135 <= angle < 225:
        return "autumn"
    return "winter"


def _jie_month_branch(tropical_sun_longitude: float) -> str:
    idx = int(((tropical_sun_longitude - 315.0) % 360.0) // 30.0)
    return "寅卯辰巳午未申酉戌亥子丑"[idx]


def _utc_label(birth: AstroBirthInfo) -> str:
    if birth.is_leap_second:
        return birth.utc_isoformat
    return utc_calendar(birth.recorded_datetime or birth.local_datetime).isoformat()


def fractional_birth_year(birth: AstroBirthInfo) -> float:
    """Return exact fractional UTC Gregorian year of birth for Dongwei Daxian."""
    if birth.is_leap_second:
        utc_dt = birth.effective_utc_calendar.as_datetime()
    else:
        dt = birth.recorded_datetime or birth.local_datetime
        utc_dt = utc_calendar(dt).as_datetime()
    if utc_dt is not None:
        yr = utc_dt.year
        start = datetime(yr, 1, 1, tzinfo=timezone.utc)
        end = datetime(yr + 1, 1, 1, tzinfo=timezone.utc)
        return yr + (utc_dt - start).total_seconds() / (end - start).total_seconds()
    return float((birth.recorded_datetime or birth.local_datetime).year)


def _canonical_guolao_body_id(name: str) -> str:
    if name in BODY_EN_BY_ZH:
        return BODY_EN_BY_ZH[name]
    return canonical_body_id(name)


def body_placement(
    name: str,
    state: dict[str, Any],
    boundaries: list[dict[str, Any]],
    ayanamsha: float,
    *,
    mansion_frame: MansionFrame = "modern_equatorial",
) -> dict[str, Any]:
    """Place a planet or lunar extra into a 12-palace longitude and 28-mansion frame."""
    body_id = _canonical_guolao_body_id(name)
    chinese = BODY_ZH_BY_EN.get(body_id, name)
    source_longitude = Fraction(state["longitude"])
    right_ascension = Fraction(state["right_ascension"])
    if state.get("derived_from") == "luo_hou":
        source_longitude = (Fraction(state["derivation_source_longitude"]) + 180) % 360
        right_ascension = (
            Fraction(state["derivation_source_right_ascension"]) + 180
        ) % 360
    exact = (source_longitude - Fraction(ayanamsha)) % 360
    index = int(exact // 30)
    longitude = min(float(exact), math.nextafter(float(30 * (index + 1)), -math.inf))
    coord = (
        exact
        if mansion_frame in ("modern_ecliptic", "shoushi_ecliptic")
        else right_ascension
    )
    mansion = mansion_at(coord, boundaries, frame=mansion_frame)
    lord = PALACE_LORDS[index]
    return {
        "id": body_id,
        "label_zh": chinese,
        **state,
        "zodiac_longitude": longitude,
        "palace_branch": PALACE_BRANCHES[index],
        "palace_lord": lord,
        "mansion": mansion,
        "in_own_palace": chinese == lord,
        "in_own_mansion": chinese == mansion["degree_lord"],
    }


def _life_mansion(
    life_longitude: float,
    ayanamsha: float,
    obliquity: float,
    boundaries: list[dict[str, Any]],
    mansion_frame: MansionFrame,
    *,
    is_tropical: bool = False,
) -> dict[str, Any]:
    """Compute the 28-mansion placement of 命度 in the selected mansion frame."""
    if mansion_frame in ("modern_ecliptic", "shoushi_ecliptic"):
        coord = (life_longitude - ayanamsha) % 360.0 if is_tropical else life_longitude
    else:
        tropical_lon = (
            life_longitude % 360.0
            if is_tropical
            else (life_longitude + ayanamsha) % 360.0
        )
        ra, _, _ = runtime.swe.cotrans((tropical_lon, 0.0, 1.0), -obliquity)
        coord = ra % 360.0
    return mansion_at(coord, boundaries, frame=mansion_frame)


def build_chart(
    birth: AstroBirthInfo,
    *,
    hsys: str | None = None,
    zodiacal: int | str | None = None,
    seasonal_anchor_policy: str | None = None,
    mansion_frame: MansionFrame = "modern_equatorial",
    life_degree_method: LifeDegreeMethod = "sun_degree_in_palace",
    moira_profile: Any = None,
    moira_provider: Any = None,
) -> dict[str, Any]:
    """Build a complete fast (<10 ms) Guolao Xingzong natal chart."""
    if seasonal_anchor_policy is not None and seasonal_anchor_policy not in POLICIES:
        raise ValueError("未知果老安命交节政策")
    if life_degree_method not in ("sun_degree_in_palace", "ascendant"):
        raise ValueError("life_degree_method 须为 sun_degree_in_palace 或 ascendant")
    require_resolved_birth_timezone(birth.timezone_source)
    validate_local_clock(
        birth.local_datetime, clock_label="出生钟时", allow_ambiguous=True
    )
    if birth.recorded_datetime is not None and not birth.is_leap_second:
        birth = replace(
            birth,
            local_datetime=birth.recorded_datetime,
            utc_datetime=utc_calendar(birth.recorded_datetime).as_datetime(),
        )

    raw = positions(birth, hsys=hsys, zodiacal=zodiacal, mansion_frame=mansion_frame)
    shift = raw["ayanamsha"]
    layout = raw["zodiac_house_layout"]
    asc, mc = layout["ascendant"], layout["midheaven"]
    hi, zi = raw["house_info"], raw["zodiac_info"]
    cusps = layout["house_cusps"]

    planets: list[dict[str, Any]] = []
    mansions: list[dict[str, Any]] = []
    signs: dict[str, int] = {}
    bodies: list[dict[str, Any]] = []

    for name, state in list(raw["states"].items()) + list(raw["extra"].items()):
        body = body_placement(
            name, state, raw["boundaries"], shift, mansion_frame=mansion_frame
        )
        body_id = body["id"]
        chinese = body["label_zh"]
        signs[chinese] = int(body["zodiac_longitude"] // 30)
        mansion = body["mansion"]
        mansions.append({"id": body_id, **mansion})
        bodies.append(body)
        if body_id in SEVEN_LUMINARY_IDS:
            record = _build_planet_record(
                body_id,
                state["longitude"],
                state["latitude"],
                asc,
                hi["key"],
                house_cusps=cusps,
                sidereal=zi["sidereal"],
                ayanamsha=shift,
                zodiac_longitude=body["zodiac_longitude"],
                longitude_speed=state.get("longitude_speed"),
                declination=state.get("declination"),
                obliquity=raw.get("obliquity"),
                houses_resolved=bool(cusps),
            )
            record["id"] = body_id
            record["sign"] = canonical_sign_id(record["sign"])
            record["element"] = canonical_element_id(record["element"])
            record["modality"] = canonical_modality_id(record["modality"])
            record["dignity"] = {}
            record["su28"] = mansion["su28"]
            planets.append(record)

    # 命宫 & 命度
    use_solar_clock = bool(
        birth.applied_true_solar and birth.solar_datetime is not None
    )
    life_clock = birth.solar_datetime if use_solar_clock else birth.local_datetime
    assert life_clock is not None
    hour_branch = BRANCHES[((life_clock.hour + 1) // 2) % 12]
    birth_clock = life_clock.isoformat() if use_solar_clock else birth.local_isoformat
    clock_basis = "apparent_solar_clock" if use_solar_clock else "recorded_civil_clock"
    sun_body = next(b for b in bodies if b["id"] == "sun")
    moon_body = next(b for b in bodies if b["id"] == "moon")
    tropical_sun_lon = raw["states"]["sun"]["longitude"] % 360.0
    sun_branch = PALACE_BRANCHES[int(tropical_sun_lon // 30)]
    anchor = counting_anchor(
        tropical_sun_lon,
        seasonal_anchor_policy=seasonal_anchor_policy,
    )
    life_branch = compute_life_branch(sun_branch, hour_branch, anchor)
    life_idx = PALACE_BRANCHES.index(life_branch)
    life_lord = PALACE_LORDS[life_idx]

    sun_deg_in_palace = tropical_sun_lon % 30.0
    if life_degree_method == "ascendant" and asc is not None:
        life_lon = asc % 360.0
        life_deg_in_palace = life_lon % 30.0
        life_mansion = _life_mansion(
            life_lon, shift, raw["obliquity"], raw["boundaries"], mansion_frame
        )
        degree_status = "resolved_ascendant"
    else:
        life_lon = (life_idx * 30.0 + sun_deg_in_palace) % 360.0
        life_deg_in_palace = life_lon % 30.0
        life_mansion = _life_mansion(
            life_lon,
            shift,
            raw["obliquity"],
            raw["boundaries"],
            mansion_frame,
            is_tropical=True,
        )
        degree_status = (
            "fallback_sun_degree_no_ascendant"
            if life_degree_method == "ascendant"
            else "resolved"
        )

    life = {
        "longitude": round(life_lon, 6),
        "degree_in_palace": round(
            (
                sun_deg_in_palace
                if life_degree_method == "sun_degree_in_palace"
                else life_deg_in_palace
            ),
            6,
        ),
        "branch": life_branch,
        "palace_lord": life_lord,
        "mansion": life_mansion,
        "degree_lord": life_mansion["degree_lord"],
        "method": "source_hour_count_and_life_degree_v1",
        "life_degree_method": life_degree_method,
        "sun_palace_branch": sun_branch,
        "sun_palace_basis": (
            "tropical_seasonal_30_degree_palaces"
            if zi["sidereal"]
            else "selected_30_degree_palaces"
        ),
        "birth_hour_branch": hour_branch,
        "birth_clock": birth_clock,
        "clock_basis": clock_basis,
        "counting_anchor_branch": anchor,
        "seasonal_anchor_policy": seasonal_anchor_policy
        or "tropical_term_instants_half_open_270_300_90_105",
        "degree_status": degree_status,
    }

    # 身宫 (Body Palace = Moon palace in Guolao Xingzong)
    body_palace = {
        "branch": moon_body["palace_branch"],
        "palace_lord": moon_body["palace_lord"],
        "longitude": round(moon_body["zodiac_longitude"], 6),
        "degree_in_palace": round(moon_body["zodiac_longitude"] % 30.0, 6),
        "mansion": moon_body["mansion"],
        "degree_lord": moon_body["mansion"]["degree_lord"],
        "basis": "moon_palace_classic_guolao",
    }

    # Fast LiChun Year Pillar + 十干化曜 + 33 神煞
    selected_year = fast_lichun_year(birth.local_datetime, raw["julian_day_tt"])
    year_stem, year_branch = year_ganzhi(selected_year)
    month_branch = _jie_month_branch(raw["states"]["sun"]["longitude"])
    is_day = raw["solar_altitude"] >= 0
    hua_yao = hua_yao_for_stem(year_stem)
    all_33_gods = compute_all_33_gods(
        year_stem=year_stem,
        year_branch=year_branch,
        month_branch=month_branch,
        hour_branch=hour_branch,
        is_day=is_day,
        sun_branch=sun_branch,
        moon_branch=moon_body["palace_branch"],
    )
    gods_sign_idx: dict[str, int | list[int]] = {
        name: (
            [PALACE_BRANCHES.index(b) for b in br]
            if isinstance(br, list)
            else PALACE_BRANCHES.index(br)
        )
        for name, br in all_33_gods.items()
    }

    # 恩用难仇 (by 命宫主 & 命度主) + 12 functional palaces
    en_yong_nan_chou = {
        "life_palace_lord": life_lord,
        "life_degree_lord": life_mansion["degree_lord"],
        "by_life_palace": en_yong_nan_chou_table(life_lord),
        "by_life_degree": en_yong_nan_chou_table(life_mansion["degree_lord"]),
    }
    for key in ("by_life_palace", "by_life_degree"):
        if not en_yong_nan_chou[key]:
            en_yong_nan_chou[f"{key}_unavailable_reason"] = (
                "主星不在五行生克表中，本口径不计算恩用难仇。"
            )

    branches_map = compute_palace_branches(life_branch)
    branch_to_palace = {br: name for name, br in branches_map.items()}
    for b in bodies:
        b["natal_functional_palace"] = branch_to_palace[b["palace_branch"]]
        body_slug = b["id"]
        yao = hua_yao["by_body"].get(body_slug)
        b["hua_yao"] = [yao] if yao else []
        b["role_vs_life_lord"] = body_relation_role(life_lord, b["label_zh"])
        b["role_vs_degree_lord"] = body_relation_role(
            life_mansion["degree_lord"], b["label_zh"]
        )

    palace_records = []
    for name, br in branches_map.items():
        idx = PALACE_BRANCHES.index(br)
        lord = PALACE_LORDS[idx]
        palace_records.append(
            {
                "palace": name,
                "branch": br,
                "lord": lord,
                "lord_sign_index": signs[lord],
                "lord_relations": {
                    ELEMENT_EN_BY_ZH[p]: RELATION_EN_BY_ZH[relation(lord, p)]
                    for p in "木火土金水"
                },
                "gods_in_palace": [
                    g
                    for g, g_br in all_33_gods.items()
                    if (br in g_br if isinstance(g_br, list) else g_br == br)
                ],
            }
        )

    # 洞微百六限 (100.5-year natal sequence)
    effective_birth_utc = (
        birth.effective_utc_calendar.as_datetime()
        if birth.is_leap_second
        else (birth.utc_datetime or utc_calendar(birth.local_datetime).as_datetime())
    )
    dongwei = dongwei_daxian(
        life_branch_str=life_branch,
        sun_degree_in_palace=sun_deg_in_palace,
        birth_year=fractional_birth_year(birth),
        birth_utc=effective_birth_utc,
    )

    moira_god_signidx = {
        GOD_ZH_BY_EN[slug]: (idx[0] if isinstance(idx, list) else idx)
        for slug, idx in gods_sign_idx.items()
    }
    current_season = _season(raw["states"]["sun"]["longitude"])
    patterns = moira.calculate(
        {
            "life_sign_idx": life_idx,
            "planet_signidx": signs,
            "god_signidx": moira_god_signidx,
            "is_day": is_day,
            "is_winter": current_season == "winter",
        }
    )
    for pattern in patterns:
        pattern["classical_acceptance"] = False
        pattern["basis"] = (
            "moira_compatibility_with_source_hour_count_and_research_placements"
        )

    selected_noble = "tian_gui" if is_day else "yu_gui"
    god_positions = {
        "year_stem": year_stem,
        "year_branch": year_branch,
        "month_branch": month_branch,
        "year_boundary_basis": "fast_solar_315_lichun",
        "branches": all_33_gods,
        "aliases": {"tian_gui": "天乙（昼贵）", "yu_gui": "玉堂（夜贵）"},
        "selected_noble": selected_noble,
        "selected_noble_branch": all_33_gods[selected_noble],
        "source_id": EDITION,
        "locator": "馆藏卷1–2·神煞全表",
    }

    moon_mansion = next(m for m in mansions if m["id"] == "moon")

    def angle(value: float | None) -> dict[str, Any]:
        if value is None:
            return {"longitude": None, "sign": None, "sign_zh": None}
        sign = canonical_sign_id(_sign_name(value))
        return {"longitude": value, "sign": sign, "sign_zh": SIGN_LABELS_ZH[sign]}

    return {
        "person_info": {
            "name": birth.name,
            "birth_place": birth.birth_place,
            "birth_timezone": birth.timezone,
            "birth_longitude": birth.longitude,
            "birth_latitude": birth.latitude,
            "birth_datetime": birth.local_isoformat,
            "utc_datetime": _utc_label(birth),
            **(
                {"solar_datetime": birth.solar_datetime.isoformat()}
                if use_solar_clock and birth.solar_datetime is not None
                else {}
            ),
            "true_solar": {
                "applied": bool(birth.applied_true_solar),
                "correction_minutes": birth.solar_correction_minutes,
                "changes_instant": False,
            },
        },
        "chart_profile": {
            "chart_type": "guolao_chart",
            "zodiac": zi["zodiac"],
            "zodiac_label_zh": zi["label_zh"],
            "ayanamsa_degrees": shift,
            "house_system": hi["key"],
            "house_system_code": hi["value"],
            "house_system_label_zh": hi["label_zh"],
            "house_system_source": hi.get("source", "explicit"),
            "tradition": True,
            "engine_precision": "ephemeris_runtime_model",
            "engine_backend": "swisseph_api",
            "ephemeris_model": raw["models"][0] if len(raw["models"]) == 1 else "mixed",
        },
        "angles": {"ascendant": angle(asc), "midheaven": angle(mc)},
        "houses": _build_houses(asc, hi["key"], house_cusps=cusps) if cusps else [],
        "planets": planets,
        "lunar_mansion_system": (
            "yuanshi_054_shoushi_1281"
            if mansion_frame.startswith("shoushi_")
            else "modern_research_anchors_v1"
        ),
        "mansion_frame": mansion_frame,
        "zi_shen_precession_inverted": is_zi_shen_precession_inverted(
            raw["boundaries"], mansion_frame
        ),
        "weekday_ruler": canonical_body_id(_week_ruler(birth.local_datetime)),
        "planetary_mansions": mansions,
        "moon_mansion": moon_mansion["su28"],
        "si_yu_sign_index": {
            "yue_bei": signs["孛"],
            "luo_hou": signs["罗"],
            "ji_du": signs["计"],
            "zi_qi": signs["炁"],
        },
        "god_sign_index": gods_sign_idx,
        "god_positions": god_positions,
        "hua_yao": hua_yao,
        "en_yong_nan_chou": en_yong_nan_chou,
        "dongwei_daxian": dongwei,
        "body_palace": body_palace,
        "life_palace": life,
        "palaces": palace_records,
        "moira_patterns": patterns,
        "bodies": bodies,
        "timing": {"status": "not_requested"},
        "conditions": {
            "is_day": is_day,
            "solar_altitude": raw["solar_altitude"],
            "day_night_basis": "geocentric_solar_center_geometric_altitude_ge_0_no_refraction",
            "season": current_season,
            "season_basis": "northern_solar_terms_315_45_135_225",
        },
        "profile": {
            "ruleset_id": RULESET,
            "pattern_model_id": moira.PATTERN_MODEL_ID,
            "calendar": "proleptic_gregorian",
            "utc_datetime": _utc_label(birth),
            "julian_day_tt": raw["julian_day_tt"],
            "julian_day_ut1": raw["julian_day_ut1"],
            "time_conversion": raw["time_conversion"],
            "future_leap_seconds_assumed_unchanged": raw[
                "future_leap_seconds_assumed_unchanged"
            ],
            "ephemeris_models": raw["models"],
            "mansion_unit": (
                "365.2575 du"
                if mansion_frame.startswith("shoushi_")
                else "360 modern degrees"
            ),
            "astronomical_house_role": "angles_houses_and_planets_house_are_reference_only_not_functional_palaces",
            "astronomical_house_frame": (
                "selected_lahiri_sidereal_zodiac"
                if zi["sidereal"]
                else "tropical_zodiac"
            ),
            "astronomical_house_method": layout["method"],
            "reference_geometry": layout["availability"],
            "functional_palace_basis": "source_reverse_twelve_palaces_from_hour_count_life_branch",
        },
        "mansion_boundaries": raw["boundaries"],
        "validation": {
            "classical_acceptance_passed": False,
            "full_marks_established": False,
            "limitations": [
                "古籍善本逐例全文核验尚未完成，当前输出为程序化研究模型参考结果。",
                "modern_equatorial/modern_ecliptic 与古度授时历宿界存在岁差及觜参次序差异。",
            ],
        },
    }
