"""三端（REST / MCP）代表性 payload 的单一信源。

`full_surface` 契约测试与 `golden-master` 数值锁都从这里取输入，确保两套
回归用的是同一组确定性夹具。
"""

from __future__ import annotations

from tests.fixtures.fengshui import PAYLOADS
from tests.fixtures.fengshui import payload as fengshui_payload

# At 2000-01-01 12:00 UTC, the independent plane-normal norm is 1.24e-16.
J2000_UNRESOLVED_ASC_SITE = {
    "birth_latitude": -66.5623231709126,
    "birth_longitude": 169.54144401512139,
}


def _birth_payload(
    *,
    name: str = "张三",
    gender: str = "male",
    birth_place: str = "上海",
    birth_longitude: float = 121.4737,
) -> dict:
    return {
        "name": name,
        "gender": gender,
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 10,
        "birth_minute": 30,
        "birth_timezone": "Asia/Shanghai",
        "birth_longitude": birth_longitude,
        "birth_place": birth_place,
        "use_true_solar_time": False,
    }


def astro_payload(
    *,
    name: str = "测试者",
    birth_place: str = "上海",
    birth_longitude: float = 121.4667,
    birth_latitude: float = 31.2167,
) -> dict:
    return {
        "name": name,
        "birth_year": 1990,
        "birth_month": 4,
        "birth_day": 6,
        "birth_hour": 9,
        "birth_minute": 33,
        "birth_timezone": "Asia/Shanghai",
        "birth_longitude": birth_longitude,
        "birth_latitude": birth_latitude,
        "birth_place": birth_place,
    }


def western_base_payload() -> dict:
    return {
        "name": "Alice",
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 17,
        "birth_hour": 15,
        "birth_minute": 30,
        "birth_place": "上海",
        "birth_timezone": "Asia/Shanghai",
        "birth_longitude": 121.4737,
        "birth_latitude": 31.2304,
        "analysis_year": 2025,
        "analysis_month": 5,
        "analysis_day": 20,
    }


def western_pd_payload() -> dict:
    return {
        **western_base_payload(),
        "pd_method": "astroapp_alchabitius",
        "pd_time_key": "naibod",
        "pd_aspects": [0, 90, 180],
    }


def western_payload() -> dict:
    return western_pd_payload()


def _mundane_payload() -> dict:
    return {
        "analysis_year": 2026,
        "ingress_term": "vernal_equinox",
        "analysis_longitude": 116.4074,
        "analysis_latitude": 39.9042,
        "analysis_timezone": "Asia/Shanghai",
    }


def _horary_payload() -> dict:
    return {
        "analysis_year": 2024,
        "analysis_month": 6,
        "analysis_day": 1,
        "analysis_hour": 14,
        "analysis_minute": 30,
        "analysis_timezone": "Asia/Shanghai",
        "analysis_longitude": 116.4074,
        "analysis_latitude": 39.9042,
        "category": "marriage",
    }


def _election_payload() -> dict:
    return {
        "analysis_year": 2025,
        "analysis_month": 3,
        "analysis_day": 15,
        "analysis_hour": 10,
        "analysis_minute": 0,
        "analysis_timezone": "Asia/Shanghai",
        "analysis_longitude": 116.4074,
        "analysis_latitude": 39.9042,
        "topic_id": "marriage",
    }


def _metaphysics_payload() -> dict:
    return {
        "analysis_year": 2026,
        "analysis_month": 4,
        "analysis_day": 8,
        "analysis_hour": 9,
        "analysis_minute": 30,
        "analysis_timezone": "Asia/Shanghai",
        "analysis_longitude": 121.4737,
        "use_true_solar_time": False,
    }


def _compatibility_payload() -> dict:
    return {
        "person1_name": "甲",
        "person1_birth_year": 1990,
        "person1_birth_month": 5,
        "person1_birth_day": 15,
        "person1_birth_hour": 10,
        "person1_birth_minute": 30,
        "person1_gender": "male",
        "person1_birth_place": "上海",
        "person1_birth_timezone": "Asia/Shanghai",
        "person1_birth_longitude": 121.4737,
        "person2_name": "乙",
        "person2_birth_year": 1992,
        "person2_birth_month": 3,
        "person2_birth_day": 2,
        "person2_birth_hour": 8,
        "person2_birth_minute": 18,
        "person2_gender": "female",
        "person2_birth_place": "北京",
        "person2_birth_timezone": "Asia/Shanghai",
        "person2_birth_longitude": 116.4074,
        "relationship_type": "marriage",
    }


def relationship_payload() -> dict:
    return {
        "inner_birth_year": 1990,
        "inner_birth_month": 4,
        "inner_birth_day": 6,
        "inner_birth_hour": 9,
        "inner_birth_minute": 33,
        "inner_birth_timezone": "Asia/Shanghai",
        "inner_birth_longitude": 121.4667,
        "inner_birth_latitude": 31.2167,
        "inner_name": "甲",
        "inner_birth_place": "上海",
        "outer_birth_year": 1992,
        "outer_birth_month": 3,
        "outer_birth_day": 2,
        "outer_birth_hour": 8,
        "outer_birth_minute": 18,
        "outer_birth_timezone": "Asia/Shanghai",
        "outer_birth_longitude": 116.4074,
        "outer_birth_latitude": 39.9042,
        "outer_name": "乙",
        "outer_birth_place": "北京",
        "relative_mode": "composite",
        "house_system": "placidus",
        "zodiac_type": "tropical",
    }


def _local_base() -> dict:
    return {
        "analysis_year": 2028,
        "analysis_month": 4,
        "analysis_day": 6,
        "analysis_hour": 9,
        "analysis_minute": 33,
        "analysis_timezone": "+08:00",
        "analysis_latitude": 31 + 13 / 60,
        "analysis_longitude": 121 + 28 / 60,
    }


def _birth_divination_base() -> dict:
    return {
        "birth_year": 2028,
        "birth_month": 4,
        "birth_day": 6,
        "birth_hour": 9,
        "birth_minute": 33,
        "birth_timezone": "+08:00",
        "birth_latitude": 31 + 13 / 60,
        "birth_longitude": 121 + 28 / 60,
    }


REST_POST_CASES = {
    "/api/bazi/source-comparison": lambda: {
        "year_pillar": "甲子",
        "month_pillar": "丙寅",
        "day_pillar": "甲子",
        "hour_pillar": "甲子",
    },
    "/api/human-design/chart": lambda: {
        "birth_year": 1990,
        "birth_month": 4,
        "birth_day": 6,
        "birth_hour": 9,
        "birth_minute": 33,
        "birth_timezone": "Asia/Shanghai",
    },
    "/api/bazi/birth-chart": _birth_payload,
    "/api/bazi/overview": _birth_payload,
    "/api/bazi/compatibility": _compatibility_payload,
    "/api/bazi/timing": lambda: {
        **_birth_payload(),
        "analysis_year": 2028,
        "analysis_month": 4,
        "analysis_day": 6,
        "analysis_hour": 21,
        "analysis_minute": 55,
    },
    "/api/bazi/timing/luck-cycles": lambda: {
        **_birth_payload(),
        "analysis_age": 38,
    },
    "/api/bazi/timing/yearly": lambda: {
        **_birth_payload(),
        "analysis_year": 2028,
    },
    "/api/divination/gua": lambda: {
        "queries": ["111111"],
        "lookup_mode": "hexagram",
    },
    "/api/calendar/solar-terms": lambda: {
        "analysis_year": 2028,
        "analysis_timezone": "Asia/Shanghai",
        "analysis_latitude": 31 + 13 / 60,
        "analysis_longitude": 121 + 28 / 60,
        "jieqis": ["春分", "冬至"],
    },
    "/api/calendar/lunar-time": lambda: {
        "analysis_year": 2028,
        "analysis_month": 4,
        "analysis_day": 1,
        "analysis_hour": 9,
        "analysis_minute": 0,
        "analysis_timezone": "Asia/Shanghai",
        "analysis_longitude": 121 + 28 / 60,
    },
    "/api/places/lookup": lambda: {
        "query": "北京",
        "limit": 5,
    },
    "/api/divination/meihua/time-cast": lambda: {
        "analysis_year": 2028,
        "analysis_month": 4,
        "analysis_day": 1,
        "analysis_hour": 9,
        "analysis_minute": 0,
        "analysis_timezone": "Asia/Shanghai",
        "question": "事业推进节奏",
    },
    "/api/divination/meihua/cast": lambda: {
        "casting": {
            "method": "sound_groups",
            "first_count": 1,
            "second_count": 5,
            "hour_branch": "you",
        },
        "question": "虚构声音起卦验收",
    },
    "/api/divination/four-gua-combination": lambda: {
        "taiyin": "xun",
        "taiyang": "kun",
        "shaoyang": "zhen",
        "shaoyin": "zhen",
    },
    "/api/divination/liuyao": lambda: {
        **_local_base(),
        "analysis_latitude": 31.2,
        "analysis_longitude": 121.4,
    },
    "/api/divination/canping": lambda: {
        **_birth_divination_base(),
        "gender": "male",
        "method": "ming",
    },
    "/api/divination/heluo": lambda: {
        # mid-立夏 quarter, far from any 节气 boundary or 四立 土用 window → the
        # 节气-coupled 命运篇 stays cross-platform deterministic for the golden.
        **_birth_divination_base(),
        "birth_year": 2000,
        "birth_month": 5,
        "birth_day": 15,
        "birth_hour": 9,
        "birth_minute": 33,
        "gender": "male",
    },
    "/api/divination/suzhan": lambda: {
        **_local_base(),
        "chart_variant": "guolao",
        "house_orientation": "reverse",
        "house_start_mode": "whole_sign",
    },
    "/api/compatibility/sukuyo": lambda: {
        "person1_birth_year": 1990,
        "person1_birth_month": 6,
        "person1_birth_day": 15,
        "person1_birth_hour": 8,
        "person1_birth_minute": 30,
        "person2_birth_year": 1992,
        "person2_birth_month": 3,
        "person2_birth_day": 20,
        "person2_birth_hour": 14,
        "person2_birth_minute": 0,
    },
    "/api/divination/astrology-dice": lambda: {
        **_local_base(),
        "sign": "aries",
        "house": 6,
        "planet": "sun",
        "question": "合作",
    },
    "/api/divination/sanshi": lambda: {
        **_local_base(),
        "qimen_options": {"layout": "direct"},
        "taiyi_options": {},
        "liuren_yue": "shen",
        "liuren_is_diurnal": False,
    },
    "/api/ziwei/birth-chart": lambda: {
        **_birth_payload(name="张三", gender="male"),
        "birth_year": 1994,
        "birth_month": 8,
        "birth_day": 23,
        "birth_hour": 14,
    },
    "/api/ziwei/timing": lambda: {
        **_birth_payload(name="张三", gender="male"),
        "birth_year": 1994,
        "birth_month": 8,
        "birth_day": 23,
        "birth_hour": 14,
        "analysis_year": 2026,
        "analysis_month": 6,
        "analysis_day": 19,
        "analysis_hour": 14,
    },
    "/api/ziwei/rules": lambda: {
        "year_stem": "甲",
    },
    "/api/liuren/chart": lambda: {
        **_metaphysics_payload(),
        "gender": "male",
    },
    "/api/liuren/timing/yearly": lambda: {
        **_birth_payload(name="张三", gender="male"),
        "birth_year": 1994,
        "birth_month": 8,
        "birth_day": 23,
        "birth_hour": 14,
        "analysis_year": 2026,
        "analysis_month": 4,
        "analysis_day": 4,
        "analysis_hour": 21,
        "analysis_minute": 18,
        "analysis_timezone": "Asia/Shanghai",
        "analysis_longitude": 121.4737,
    },
    "/api/qimen": lambda: {
        **_metaphysics_payload(),
        "qimen_options": {"layout": "rotating"},
    },
    "/api/taiyi": lambda: {
        **_metaphysics_payload(),
        "gender": "male",
    },
    "/api/jinkou": lambda: {
        **_metaphysics_payload(),
        "gender": "male",
        "di_fen": "you",
    },
    "/api/astrology/chart": lambda: astro_payload(),
    "/api/astrology/thirteen-sector-chart": lambda: astro_payload(),
    "/api/astrology/hellenistic-chart": lambda: astro_payload(),
    "/api/astrology/guolao-chart": lambda: astro_payload(),
    "/api/astrology/vedic-chart": lambda: astro_payload(),
    "/api/astrology/vimshottari-dasha": lambda: {
        **astro_payload(),
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 22,
    },
    "/api/astrology/hamburg-midpoint-chart": lambda: astro_payload(),
    "/api/astrology/relationship-chart": relationship_payload,
    "/api/astrology/timing": western_payload,
    "/api/astrology/timing/solar-return": western_base_payload,
    "/api/astrology/timing/lunar-return": western_base_payload,
    "/api/astrology/timing/transit-chart": western_base_payload,
    "/api/astrology/timing/solar-arc": western_base_payload,
    "/api/astrology/timing/chart-for-year": western_base_payload,
    "/api/astrology/timing/profection": western_base_payload,
    "/api/astrology/timing/primary-directions": western_pd_payload,
    "/api/astrology/timing/primary-directions-chart": western_payload,
    "/api/astrology/timing/zodiacal-releasing": western_base_payload,
    "/api/astrology/timing/firdaria": western_base_payload,
    "/api/astrology/timing/decennials": western_base_payload,
    "/api/astrology/harmonic-chart": astro_payload,
    "/api/astrology/timing/planetary-ages": astro_payload,
    "/api/astrology/timing/triplicity-ruler-periods": astro_payload,
    "/api/astrology/timing/lunar-phase-progressions": astro_payload,
    "/api/astrology/timing/bounds-directions": astro_payload,
    "/api/astrology/timing/balbillus-periods": astro_payload,
    "/api/astrology/timing/numeric-aspect-periods": astro_payload,
    "/api/astrology/timing/planetary-periods-129-years": astro_payload,
    "/api/astrology/timing/planetary-arc-directions": astro_payload,
    "/api/astrology/timing/persian-directions": astro_payload,
    "/api/astrology/timing/age-point": astro_payload,
    "/api/astrology/timing/sidereal-progressions": astro_payload,
    "/api/astrology/timing/declination-progressions": astro_payload,
    "/api/astrology/events/mundane-ingress-chart": _mundane_payload,
    "/api/astrology/events/planetary-returns": astro_payload,
    "/api/astrology/events/horary-chart": _horary_payload,
    "/api/astrology/events/election-chart": _election_payload,
    "/api/bazi/timing/monthly": lambda: {
        **_birth_payload(),
        "analysis_year": 2028,
        "analysis_month": 4,
        "analysis_day": 1,
    },
    "/api/bazi/timing/daily": lambda: {
        **_birth_payload(),
        "analysis_year": 2028,
        "analysis_month": 4,
        "analysis_day": 1,
        "analysis_hour": 9,
        "analysis_minute": 0,
    },
    "/api/bazi/timing/hourly": lambda: {
        **_birth_payload(),
        "analysis_year": 2028,
        "analysis_month": 4,
        "analysis_day": 1,
        "analysis_hour": 21,
        "analysis_minute": 55,
    },
    "/api/calendar/solar-term-timeline": lambda: {
        **_birth_payload(),
        "analysis_year": 2028,
    },
    "/api/psychometrics/ipip-big-five": lambda: {
        "action": "score",
        "responses": {str(i): (i % 5) + 1 for i in range(1, 51)},
    },
    "/api/psychometrics/jungian-type": lambda: {
        "action": "score",
        "responses": {str(i): (i % 5) + 1 for i in range(1, 33)},
    },
    "/api/psychometrics/romantic-competence": lambda: {
        "action": "score",
        "responses": {str(i): (i % 5) + 1 for i in range(1, 31)},
    },
    "/api/psychometrics/enneagram": lambda: {
        "action": "score",
        "responses": {str(i): (i % 5) + 1 for i in range(1, 46)},
    },
    "/api/astrology/astrocartography": lambda: {
        **astro_payload(),
        "target_places": ["北京"],
    },
    "/api/mayan/calendar": lambda: {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
    },
    "/api/numerology/profile": lambda: {
        "birth_year": 1990,
        "birth_month": 5,
        "birth_day": 15,
        "full_name": "Alice Wang",
        "analysis_year": 2026,
        "analysis_month": 10,
        "analysis_day": 12,
    },
}

REST_GET_CASES = {
    "/health": lambda body: body["status"] == "healthy",
    "/ready": lambda body: body["status"] == "ready",
    "/metrics": lambda body: body is None,
    "/api/tools": lambda body: body["counts"]["total"] >= 1
    and isinstance(body.get("by_intent"), dict),
}

MCP_CASES = {
    "bazi_source_comparison": (
        "bazi_source_comparison",
        lambda: {
            "year_pillar": "甲子",
            "month_pillar": "丙寅",
            "day_pillar": "甲子",
            "hour_pillar": "甲子",
        },
    ),
    "bazi_overview": ("bazi_overview", _birth_payload),
    "bazi_birth_chart": ("bazi_birth_chart", _birth_payload),
    "bazi_compatibility": ("bazi_compatibility", _compatibility_payload),
    "bazi_timing": (
        "bazi_timing",
        lambda: {
            **_birth_payload(),
            "analysis_year": 2028,
            "analysis_month": 4,
            "analysis_day": 6,
            "analysis_hour": 21,
            "analysis_minute": 55,
        },
    ),
    "bazi_luck_cycles": (
        "bazi_luck_cycles",
        lambda: {
            **_birth_payload(),
            "analysis_age": 38,
        },
    ),
    "bazi_yearly_timing": (
        "bazi_yearly_timing",
        lambda: {**_birth_payload(), "analysis_year": 2028},
    ),
    "bazi_monthly_timing": (
        "bazi_monthly_timing",
        lambda: {
            **_birth_payload(),
            "analysis_year": 2028,
            "analysis_month": 4,
            "analysis_day": 1,
        },
    ),
    "thirteen_sector_chart": ("thirteen_sector_chart", astro_payload),
    "hellenistic_chart": ("hellenistic_chart", astro_payload),
    "guolao_chart": ("guolao_chart", astro_payload),
    "vedic_chart": ("vedic_chart", astro_payload),
    "vimshottari_dasha": (
        "vimshottari_dasha",
        lambda: {
            **astro_payload(),
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 22,
        },
    ),
    "human_design": (
        "human_design",
        lambda: {
            "birth_year": 1990,
            "birth_month": 4,
            "birth_day": 6,
            "birth_hour": 9,
            "birth_minute": 33,
            "birth_timezone": "Asia/Shanghai",
        },
    ),
    "hamburg_midpoint_chart": ("hamburg_midpoint_chart", astro_payload),
    "place_lookup": (
        "place_lookup",
        lambda: {"query": "北京", "limit": 5},
    ),
    "solar_terms_for_year": (
        "solar_terms_for_year",
        lambda: {
            "analysis_year": 2028,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_latitude": 31 + 13 / 60,
            "analysis_longitude": 121 + 28 / 60,
            "jieqis": ["春分", "冬至"],
        },
    ),
    "lunar_calendar_time": (
        "lunar_calendar_time",
        lambda: {
            "analysis_year": 2028,
            "analysis_month": 4,
            "analysis_day": 1,
            "analysis_hour": 9,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_longitude": 121 + 28 / 60,
        },
    ),
    "gua_lookup": (
        "gua_lookup",
        lambda: {
            "queries": ["111111"],
            "lookup_mode": "hexagram",
        },
    ),
    "meihua_cast": (
        "meihua_cast",
        lambda: {
            "casting": {
                "method": "sound_groups",
                "first_count": 1,
                "second_count": 5,
                "hour_branch": "you",
            }
        },
    ),
    "meihua_time_cast": (
        "meihua_time_cast",
        lambda: {
            "analysis_year": 2028,
            "analysis_month": 4,
            "analysis_day": 1,
            "analysis_hour": 9,
            "analysis_minute": 0,
            "analysis_timezone": "Asia/Shanghai",
            "question": "事业推进节奏",
        },
    ),
    "four_gua_combination": (
        "four_gua_combination",
        lambda: {
            "taiyin": "xun",
            "taiyang": "kun",
            "shaoyang": "zhen",
            "shaoyin": "zhen",
        },
    ),
    "liuyao": (
        "liuyao",
        lambda: {
            **_local_base(),
            "analysis_latitude": 31.2,
            "analysis_longitude": 121.4,
        },
    ),
    "canping": (
        "canping",
        lambda: {**_birth_divination_base(), "gender": "male", "method": "ming"},
    ),
    "heluo": (
        "heluo",
        lambda: {
            **_birth_divination_base(),
            "birth_year": 2000,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 9,
            "birth_minute": 33,
            "gender": "male",
        },
    ),
    "suzhan": (
        "suzhan",
        lambda: {
            **_local_base(),
            "analysis_latitude": 31.2,
            "analysis_longitude": 121.4,
            "chart_variant": "guolao",
            "house_orientation": "reverse",
            "house_start_mode": "whole_sign",
        },
    ),
    "sukuyo_compatibility": (
        "sukuyo_compatibility",
        lambda: {
            "person1_birth_year": 1990,
            "person1_birth_month": 6,
            "person1_birth_day": 15,
            "person1_birth_hour": 8,
            "person1_birth_minute": 30,
            "person2_birth_year": 1992,
            "person2_birth_month": 3,
            "person2_birth_day": 20,
            "person2_birth_hour": 14,
            "person2_birth_minute": 0,
        },
    ),
    "astrology_dice": (
        "astrology_dice",
        lambda: {
            **_local_base(),
            "sign": "aries",
            "house": 6,
            "planet": "sun",
            "question": "合作",
        },
    ),
    "sanshi_combined_chart": (
        "sanshi_combined_chart",
        lambda: {
            **_local_base(),
            "analysis_latitude": 31.2,
            "analysis_longitude": 121.4,
            "qimen_options": {"layout": "direct"},
            "taiyi_options": {},
            "liuren_yue": "shen",
            "liuren_is_diurnal": False,
        },
    ),
    "ziwei_birth_chart": (
        "ziwei_birth_chart",
        lambda: {
            **_birth_payload(name="张三", gender="male"),
            "birth_year": 1994,
            "birth_month": 8,
            "birth_day": 23,
            "birth_hour": 14,
        },
    ),
    "ziwei_timing": (
        "ziwei_timing",
        lambda: {
            **_birth_payload(name="张三", gender="male"),
            "birth_year": 1994,
            "birth_month": 8,
            "birth_day": 23,
            "birth_hour": 14,
            "analysis_year": 2026,
            "analysis_month": 6,
            "analysis_day": 19,
            "analysis_hour": 14,
        },
    ),
    "ziwei_rules": (
        "ziwei_rules",
        lambda: {"year_stem": "甲"},
    ),
    "liuren_chart": (
        "liuren_chart",
        lambda: {
            **_metaphysics_payload(),
            "gender": "male",
        },
    ),
    "liuren_yearly_timing": (
        "liuren_yearly_timing",
        lambda: {
            **_birth_payload(name="张三", gender="male"),
            "birth_year": 1994,
            "birth_month": 8,
            "birth_day": 23,
            "birth_hour": 14,
            "analysis_year": 2026,
            "analysis_month": 4,
            "analysis_day": 4,
            "analysis_hour": 21,
            "analysis_minute": 18,
            "analysis_timezone": "Asia/Shanghai",
            "analysis_longitude": 121.4737,
        },
    ),
    "qimen": (
        "qimen",
        lambda: {**_metaphysics_payload(), "qimen_options": {"layout": "rotating"}},
    ),
    "taiyi": (
        "taiyi",
        lambda: {
            **_metaphysics_payload(),
            "gender": "male",
        },
    ),
    "jinkou": (
        "jinkou",
        lambda: {
            **_metaphysics_payload(),
            "gender": "male",
            "di_fen": "you",
        },
    ),
    "bazi_daily_timing": (
        "bazi_daily_timing",
        lambda: {
            **_birth_payload(),
            "analysis_year": 2028,
            "analysis_month": 4,
            "analysis_day": 1,
            "analysis_hour": 9,
            "analysis_minute": 0,
        },
    ),
    "bazi_hourly_timing": (
        "bazi_hourly_timing",
        lambda: {
            **_birth_payload(),
            "analysis_year": 2028,
            "analysis_month": 4,
            "analysis_day": 1,
            "analysis_hour": 21,
            "analysis_minute": 55,
        },
    ),
    "solar_term_timeline": (
        "solar_term_timeline",
        lambda: {
            **_birth_payload(),
            "analysis_year": 2028,
        },
    ),
    "astrology_chart": ("astrology_chart", astro_payload),
    "relationship_chart": ("relationship_chart", relationship_payload),
    "western_timing": ("western_timing", western_payload),
    "solar_return": ("solar_return", western_base_payload),
    "lunar_return": ("lunar_return", western_base_payload),
    "transit_chart": ("transit_chart", western_base_payload),
    "solar_arc": ("solar_arc", western_base_payload),
    "chart_for_year": ("chart_for_year", western_base_payload),
    "profection": ("profection", western_base_payload),
    "primary_directions": ("primary_directions", western_pd_payload),
    "primary_directions_chart": ("primary_directions_chart", western_payload),
    "zodiacal_releasing": ("zodiacal_releasing", western_base_payload),
    "firdaria": ("firdaria", western_base_payload),
    "decennials": ("decennials", western_base_payload),
    "harmonic_chart": ("harmonic_chart", astro_payload),
    "planetary_ages": ("planetary_ages", astro_payload),
    "triplicity_ruler_periods": ("triplicity_ruler_periods", astro_payload),
    "lunar_phase_progressions": ("lunar_phase_progressions", astro_payload),
    "bounds_directions": ("bounds_directions", astro_payload),
    "balbillus_periods": ("balbillus_periods", astro_payload),
    "numeric_aspect_periods": ("numeric_aspect_periods", astro_payload),
    "planetary_periods_129_years": ("planetary_periods_129_years", astro_payload),
    "planetary_arc_directions": ("planetary_arc_directions", astro_payload),
    "persian_directions": ("persian_directions", astro_payload),
    "age_point": ("age_point", astro_payload),
    "sidereal_progressions": ("sidereal_progressions", astro_payload),
    "declination_progressions": ("declination_progressions", astro_payload),
    "mundane_ingress_chart": ("mundane_ingress_chart", _mundane_payload),
    "planetary_returns": ("planetary_returns", astro_payload),
    "horary_chart": ("horary_chart", _horary_payload),
    "election_chart": ("election_chart", _election_payload),
    "ipip_big_five": (
        "ipip_big_five",
        lambda: {
            "action": "score",
            "responses": {str(i): (i % 5) + 1 for i in range(1, 51)},
        },
    ),
    "jungian_type": (
        "jungian_type",
        lambda: {
            "action": "score",
            "responses": {str(i): (i % 5) + 1 for i in range(1, 33)},
        },
    ),
    "romantic_competence": (
        "romantic_competence",
        lambda: {
            "action": "score",
            "responses": {str(i): (i % 5) + 1 for i in range(1, 31)},
        },
    ),
    "enneagram": (
        "enneagram",
        lambda: {
            "action": "score",
            "responses": {str(i): (i % 5) + 1 for i in range(1, 46)},
        },
    ),
    "astrocartography": (
        "astrocartography",
        lambda: {
            **astro_payload(),
            "target_places": ["北京"],
        },
    ),
    "mayan_calendar": (
        "mayan_calendar",
        lambda: {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
        },
    ),
    "numerology": (
        "numerology",
        lambda: {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "full_name": "Alice Wang",
            "analysis_year": 2026,
            "analysis_month": 10,
            "analysis_day": 12,
        },
    ),
}

# Residential foundation tools participate in full-surface and golden coverage.
for _fengshui_name in PAYLOADS:
    REST_POST_CASES["/api/fengshui/" + _fengshui_name.replace("_", "-")] = (
        lambda name=_fengshui_name: fengshui_payload(name)
    )
    MCP_CASES[f"fengshui_{_fengshui_name}"] = (
        f"fengshui_{_fengshui_name}",
        lambda name=_fengshui_name: fengshui_payload(name),
    )
