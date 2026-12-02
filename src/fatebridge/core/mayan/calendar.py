"""Pure-integer Mayan Calendar calculation engine: Dreamspell 13-Moon & Classic GMT 584283."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import JsonValue

from fatebridge.utils.errors import ParameterError

METHOD_ID = "fatebridge.mayan_calendar.v1"
LEAP_DAY_POLICY: Literal["hunab_ku_0_0_no_kin_advance"] = "hunab_ku_0_0_no_kin_advance"
DREAMSPELL_ANCHOR_DATE = "2013-07-26"
DREAMSPELL_ANCHOR_KIN = 164
GMT_CORRELATION_CONSTANT = 584283
CLASSIC_EPOCH_JDN = 584283

# 0.0.0.0.0 = 4 Ahaw 8 Kumk'u, Lord of the Night G9
_CLASSIC_EPOCH_TZOLKIN_KIN = 160  # 4 Ahaw in 1..260 (1 Imix = 1, 13 Ahaw = 260)
_CLASSIC_EPOCH_HAAB_DOY = 17 * 20 + 8  # 8 Kumk'u = day 348 of 0..364
_CLASSIC_EPOCH_NIGHT_LORD = 9  # G9

# Cumulative days before each month in a 365-day non-leap Dreamspell year.
_NO_LEAP_MONTH_CUM: tuple[int, ...] = (
    0,
    31,
    59,
    90,
    120,
    151,
    181,
    212,
    243,
    273,
    304,
    334,
)
_JUL26_DOY_365 = _NO_LEAP_MONTH_CUM[6] + 25  # 206
_ANCHOR_ABS_365 = 2013 * 365 + _JUL26_DOY_365

ColorType = Literal["red", "white", "blue", "yellow"]
DirectionType = Literal["east", "north", "west", "south"]
ClanType = Literal["blood", "truth", "sky", "fire"]
TimeCellType = Literal["input", "store", "process", "output", "matrix"]
DimensionalPulsarType = Literal["time_4d", "life_1d", "sense_2d", "mind_3d"]
OvertonePulsarType = Literal["1_6_11", "2_7_12", "3_8_13", "4_9", "5_10"]
EarthFamilyType = Literal["cardinal", "core", "signal", "gateway", "polar"]
OracleRoleType = Literal["destiny", "guide", "analog", "antipode", "occult"]
LordOfNightType = Literal["G1", "G2", "G3", "G4", "G5", "G6", "G7", "G8", "G9"]

_COLORS: tuple[ColorType, ...] = ("red", "white", "blue", "yellow")
_DIRECTIONS: tuple[DirectionType, ...] = ("east", "north", "west", "south")
_CLAN_BY_COLOR: dict[ColorType, tuple[ClanType, str, str]] = {
    "red": ("blood", "Blood", "血族"),
    "white": ("truth", "Truth", "真相族"),
    "blue": ("sky", "Sky", "天空族"),
    "yellow": ("fire", "Fire", "火族"),
}
_TIME_CELLS: tuple[tuple[TimeCellType, str, str], ...] = (
    ("input", "Input", "输入"),
    ("store", "Store", "储存"),
    ("process", "Process", "处理"),
    ("output", "Output", "输出"),
    ("matrix", "Matrix", "矩阵"),
)
_DIMENSIONAL_PULSARS: tuple[DimensionalPulsarType, ...] = (
    "time_4d",
    "life_1d",
    "sense_2d",
    "mind_3d",
)
_OVERTONE_PULSARS: tuple[OvertonePulsarType, ...] = (
    "1_6_11",
    "2_7_12",
    "3_8_13",
    "4_9",
    "5_10",
)
_EARTH_FAMILIES: tuple[EarthFamilyType, ...] = (
    "polar",
    "cardinal",
    "core",
    "signal",
    "gateway",
)


@dataclass(frozen=True)
class _ToneSpec:
    number: int
    code: str
    name_en: str
    name_zh: str


@dataclass(frozen=True)
class _SealSpec:
    number: int
    code: str
    name_en: str
    name_zh: str
    maya_name: str
    color: ColorType
    direction: DirectionType
    earth_family: EarthFamilyType
    clan: ClanType
    clan_name_en: str
    clan_name_zh: str


@dataclass(frozen=True)
class _CastleSpec:
    number: int
    code: str
    name_en: str
    name_zh: str
    color: Literal["red", "white", "blue", "yellow", "green"]


@dataclass(frozen=True)
class _PlasmaSpec:
    number: int
    code: str
    name_en: str
    name_zh: str


@dataclass(frozen=True)
class _ClassicDaySignSpec:
    number: int
    code: str
    maya_name: str
    name_zh: str


@dataclass(frozen=True)
class _HaabMonthSpec:
    index: int
    code: str
    maya_name: str
    name_zh: str
    is_wayeb: bool


_TONES: tuple[_ToneSpec, ...] = (
    _ToneSpec(1, "magnetic", "Magnetic", "磁性"),
    _ToneSpec(2, "lunar", "Lunar", "月亮"),
    _ToneSpec(3, "electric", "Electric", "电力"),
    _ToneSpec(4, "self_existing", "Self-Existing", "自我存在"),
    _ToneSpec(5, "overtone", "Overtone", "超频"),
    _ToneSpec(6, "rhythmic", "Rhythmic", "韵律"),
    _ToneSpec(7, "resonant", "Resonant", "共振"),
    _ToneSpec(8, "galactic", "Galactic", "银河"),
    _ToneSpec(9, "solar", "Solar", "太阳"),
    _ToneSpec(10, "planetary", "Planetary", "行星"),
    _ToneSpec(11, "spectral", "Spectral", "光谱"),
    _ToneSpec(12, "crystal", "Crystal", "水晶"),
    _ToneSpec(13, "cosmic", "Cosmic", "宇宙"),
)

_SEAL_DEFINITIONS: tuple[tuple[int, str, str, str, str], ...] = (
    (1, "red_dragon", "Red Dragon", "红龙", "Imix"),
    (2, "white_wind", "White Wind", "白风", "Ik"),
    (3, "blue_night", "Blue Night", "蓝夜", "Akbal"),
    (4, "yellow_seed", "Yellow Seed", "黄种子", "Kan"),
    (5, "red_serpent", "Red Serpent", "红蛇", "Chicchan"),
    (6, "white_worldbridger", "White Worldbridger", "白世界桥", "Cimi"),
    (7, "blue_hand", "Blue Hand", "蓝手", "Manik"),
    (8, "yellow_star", "Yellow Star", "黄星星", "Lamat"),
    (9, "red_moon", "Red Moon", "红月", "Muluc"),
    (10, "white_dog", "White Dog", "白狗", "Oc"),
    (11, "blue_monkey", "Blue Monkey", "蓝猴", "Chuen"),
    (12, "yellow_human", "Yellow Human", "黄人", "Eb"),
    (13, "red_skywalker", "Red Skywalker", "红天行者", "Ben"),
    (14, "white_wizard", "White Wizard", "白巫师", "Ix"),
    (15, "blue_eagle", "Blue Eagle", "蓝鹰", "Men"),
    (16, "yellow_warrior", "Yellow Warrior", "黄战士", "Cib"),
    (17, "red_earth", "Red Earth", "红地球", "Caban"),
    (18, "white_mirror", "White Mirror", "白镜", "Etznab"),
    (19, "blue_storm", "Blue Storm", "蓝风暴", "Cauac"),
    (20, "yellow_sun", "Yellow Sun", "黄太阳", "Ahau"),
)


def _build_seal_spec(
    num: int, code: str, name_en: str, name_zh: str, maya_name: str
) -> _SealSpec:
    chromatic_color = _COLORS[((num - 5) % 20) // 5]
    clan_code, clan_en, clan_zh = _CLAN_BY_COLOR[chromatic_color]
    return _SealSpec(
        number=num,
        code=code,
        name_en=name_en,
        name_zh=name_zh,
        maya_name=maya_name,
        color=_COLORS[(num - 1) % 4],
        direction=_DIRECTIONS[(num - 1) % 4],
        earth_family=_EARTH_FAMILIES[num % 5],
        clan=clan_code,
        clan_name_en=clan_en,
        clan_name_zh=clan_zh,
    )


_SEALS: tuple[_SealSpec, ...] = tuple(
    _build_seal_spec(num, code, name_en, name_zh, maya_name)
    for num, code, name_en, name_zh, maya_name in _SEAL_DEFINITIONS
)

_CASTLES: tuple[_CastleSpec, ...] = (
    _CastleSpec(
        1,
        "red_eastern_castle_of_turning",
        "Red Eastern Castle of Turning",
        "红东转折城堡",
        "red",
    ),
    _CastleSpec(
        2,
        "white_northern_castle_of_crossing",
        "White Northern Castle of Crossing",
        "白北跨越城堡",
        "white",
    ),
    _CastleSpec(
        3,
        "blue_western_castle_of_burning",
        "Blue Western Castle of Burning",
        "蓝西蜕变城堡",
        "blue",
    ),
    _CastleSpec(
        4,
        "yellow_southern_castle_of_giving",
        "Yellow Southern Castle of Giving",
        "黄南收获城堡",
        "yellow",
    ),
    _CastleSpec(
        5,
        "green_central_castle_of_enchantment",
        "Green Central Castle of Enchantment",
        "绿中魔法城堡",
        "green",
    ),
)

_PLASMAS: tuple[_PlasmaSpec, ...] = (
    _PlasmaSpec(1, "dali", "Dali", "达利"),
    _PlasmaSpec(2, "seli", "Seli", "瑟利"),
    _PlasmaSpec(3, "gamma", "Gamma", "伽马"),
    _PlasmaSpec(4, "kali", "Kali", "卡利"),
    _PlasmaSpec(5, "alpha", "Alpha", "阿尔法"),
    _PlasmaSpec(6, "limi", "Limi", "利米"),
    _PlasmaSpec(7, "silio", "Silio", "西利奥"),
)

_CLASSIC_DAY_SIGNS: tuple[_ClassicDaySignSpec, ...] = (
    _ClassicDaySignSpec(1, "imix", "Imix'", "伊米什"),
    _ClassicDaySignSpec(2, "ik", "Ik'", "伊克"),
    _ClassicDaySignSpec(3, "akbal", "Ak'b'al", "阿克巴尔"),
    _ClassicDaySignSpec(4, "kan", "K'an", "坎"),
    _ClassicDaySignSpec(5, "chikchan", "Chikchan", "奇克昌"),
    _ClassicDaySignSpec(6, "kimi", "Kimi", "基米"),
    _ClassicDaySignSpec(7, "manik", "Manik'", "马尼克"),
    _ClassicDaySignSpec(8, "lamat", "Lamat", "拉马特"),
    _ClassicDaySignSpec(9, "muluk", "Muluk", "穆卢克"),
    _ClassicDaySignSpec(10, "ok", "Ok", "奥克"),
    _ClassicDaySignSpec(11, "chuwen", "Chuwen", "丘温"),
    _ClassicDaySignSpec(12, "eb", "Eb'", "埃布"),
    _ClassicDaySignSpec(13, "ben", "B'en", "本"),
    _ClassicDaySignSpec(14, "ix", "Ix", "伊什"),
    _ClassicDaySignSpec(15, "men", "Men", "门"),
    _ClassicDaySignSpec(16, "kib", "K'ib'", "基布"),
    _ClassicDaySignSpec(17, "kaban", "Kab'an", "卡班"),
    _ClassicDaySignSpec(18, "etznab", "Etz'nab'", "埃茨纳布"),
    _ClassicDaySignSpec(19, "kawak", "Kawak", "卡瓦克"),
    _ClassicDaySignSpec(20, "ahaw", "Ahaw", "阿豪"),
)

_HAAB_MONTHS: tuple[_HaabMonthSpec, ...] = (
    _HaabMonthSpec(1, "pop", "Pop", "波普月", False),
    _HaabMonthSpec(2, "wo", "Wo'", "沃月", False),
    _HaabMonthSpec(3, "sip", "Sip", "西普月", False),
    _HaabMonthSpec(4, "sotz", "Sotz'", "索茨月", False),
    _HaabMonthSpec(5, "sek", "Sek", "塞克月", False),
    _HaabMonthSpec(6, "xul", "Xul", "苏尔月", False),
    _HaabMonthSpec(7, "yaxkin", "Yaxk'in", "亚什金月", False),
    _HaabMonthSpec(8, "mol", "Mol", "莫尔月", False),
    _HaabMonthSpec(9, "chen", "Ch'en", "钦月", False),
    _HaabMonthSpec(10, "yax", "Yax", "亚什月", False),
    _HaabMonthSpec(11, "sak", "Sak'", "萨克月", False),
    _HaabMonthSpec(12, "keh", "Keh", "凯月", False),
    _HaabMonthSpec(13, "mak", "Mak", "马克月", False),
    _HaabMonthSpec(14, "kankin", "K'ank'in", "坎金月", False),
    _HaabMonthSpec(15, "muwan", "Muwan'", "穆万月", False),
    _HaabMonthSpec(16, "pax", "Pax", "帕什月", False),
    _HaabMonthSpec(17, "kayab", "K'ayab", "卡亚布月", False),
    _HaabMonthSpec(18, "kumku", "Kumk'u", "库姆库月", False),
    _HaabMonthSpec(19, "wayeb", "Wayeb'", "瓦耶布月", True),
)

_GAP_LEFT_COORDS: tuple[tuple[int, int], ...] = (
    (0, 0),
    (0, 19),
    (1, 1),
    (1, 18),
    (2, 2),
    (2, 9),
    (2, 10),
    (2, 17),
    (3, 3),
    (3, 8),
    (3, 11),
    (3, 16),
    (4, 4),
    (4, 7),
    (4, 12),
    (4, 15),
    *((5, row) for row in range(5, 15)),
)
_GAP_LEFT_KINS: tuple[int, ...] = tuple(
    20 * col + row + 1 for col, row in _GAP_LEFT_COORDS
)
GAP_KINS: frozenset[int] = frozenset(_GAP_LEFT_KINS) | frozenset(
    261 - k for k in _GAP_LEFT_KINS
)


_DAYS_IN_MONTH: tuple[int, ...] = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _validate_civil_date(year: int, month: int, day: int) -> None:
    if (
        isinstance(year, bool)
        or isinstance(month, bool)
        or isinstance(day, bool)
        or not isinstance(year, int)
        or not isinstance(month, int)
        or not isinstance(day, int)
    ):
        raise ValueError("Gregorian year, month, and day must be integers")
    if not 1 <= month <= 12:
        raise ValueError(f"month must be in 1..12, got {month}")
    max_day = 29 if (month == 2 and _is_leap_year(year)) else _DAYS_IN_MONTH[month - 1]
    if not 1 <= day <= max_day:
        raise ValueError(f"day is out of range for {year}-{month:02d}: {day}")


def _format_gregorian_date(year: int, month: int, day: int) -> str:
    year_text = f"-{-year:04d}" if year < 0 else f"{year:04d}"
    return f"{year_text}-{month:02d}-{day:02d}"


def _doy_365(month: int, day: int) -> int:
    """0-indexed day in a 365-day year (Feb 29 excluded)."""
    return _NO_LEAP_MONTH_CUM[month - 1] + (day - 1)


def _abs_365(year: int, month: int, day: int) -> int:
    return year * 365 + _doy_365(month, day)


def _kin_from_tone_and_seal(tone: int, seal: int) -> int:
    """Invert (tone 1..13, seal 1..20) -> Kin 1..260 via Chinese Remainder Theorem."""
    return ((40 * (tone - 1) + 221 * (seal - 1)) % 260) + 1


def _tone_dict(tone: _ToneSpec) -> dict[str, JsonValue]:
    return {
        "number": tone.number,
        "code": tone.code,
        "name_en": tone.name_en,
        "name_zh": tone.name_zh,
        "dimensional_pulsar": _DIMENSIONAL_PULSARS[(tone.number - 1) % 4],
        "overtone_pulsar": _OVERTONE_PULSARS[(tone.number - 1) % 5],
    }


def _seal_dict(seal: _SealSpec) -> dict[str, JsonValue]:
    return {
        "number": seal.number,
        "code": seal.code,
        "name_en": seal.name_en,
        "name_zh": seal.name_zh,
        "maya_name": seal.maya_name,
        "clan": seal.clan,
        "clan_name_en": seal.clan_name_en,
        "clan_name_zh": seal.clan_name_zh,
    }


def _oracle_member(kin: int) -> dict[str, JsonValue]:
    tone = _TONES[(kin - 1) % 13]
    seal = _SEALS[(kin - 1) % 20]
    return {
        "kin": kin,
        "tone_number": tone.number,
        "tone_code": tone.code,
        "seal_number": seal.number,
        "seal_code": seal.code,
        "seal_name_en": seal.name_en,
        "seal_name_zh": seal.name_zh,
        "color": seal.color,
    }


def _oracle_kins(kin: int) -> dict[OracleRoleType, int]:
    tone_num = ((kin - 1) % 13) + 1
    seal_num = ((kin - 1) % 20) + 1
    guide_shift = (12 * ((tone_num - 1) % 5)) % 20
    guide_seal = ((seal_num - 1 + guide_shift) % 20) + 1
    analog_seal = ((19 - seal_num - 1) % 20) + 1
    antipode_kin = ((kin - 1 + 130) % 260) + 1
    occult_kin = 261 - kin
    return {
        "destiny": kin,
        "guide": _kin_from_tone_and_seal(tone_num, guide_seal),
        "analog": _kin_from_tone_and_seal(tone_num, analog_seal),
        "antipode": antipode_kin,
        "occult": occult_kin,
    }


_MONTH_DAYS_COMMON = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def _validate_proleptic_gregorian_ymd(year: int, month: int, day: int) -> None:
    if not (1 <= month <= 12):
        raise ValueError("month must be in 1..12")
    max_day = (
        29 if month == 2 and _is_leap_year(year) else _MONTH_DAYS_COMMON[month - 1]
    )
    if not (1 <= day <= max_day):
        raise ValueError("day is out of range for month")


def _dreamspell_kin_proleptic(year: int, month: int, day: int) -> int | None:
    _validate_proleptic_gregorian_ymd(year, month, day)
    if month == 2 and day == 29:
        return None
    delta = _abs_365(year, month, day) - _ANCHOR_ABS_365
    return ((DREAMSPELL_ANCHOR_KIN - 1 + delta) % 260) + 1


def dreamspell_kin_for_date(year: int, month: int, day: int) -> int | None:
    """Return Dreamspell Kin 1..260, or None on Feb 29 (Hunab Ku 0.0)."""
    _validate_civil_date(year, month, day)
    return _dreamspell_kin_proleptic(year, month, day)


def dreamspell_signature_from_kin(kin: int) -> dict[str, JsonValue]:
    """Build complete Dreamspell galactic signature fields from a Kin 1..260."""
    if not (1 <= kin <= 260):
        raise ValueError(f"Kin must be in 1..260, got {kin}")
    tone = _TONES[(kin - 1) % 13]
    seal = _SEALS[(kin - 1) % 20]
    oracle_map = _oracle_kins(kin)

    wavespell_num = ((kin - 1) // 13) + 1
    wavespell_start = (wavespell_num - 1) * 13 + 1
    wavespell_seal = _SEALS[(wavespell_start - 1) % 20]

    castle_num = ((kin - 1) // 52) + 1
    castle = _CASTLES[castle_num - 1]

    harmonic_num = ((kin - 1) // 4) + 1
    harmonic_start = (harmonic_num - 1) * 4 + 1
    time_cell, time_cell_en, time_cell_zh = _TIME_CELLS[(harmonic_num - 1) % 5]

    chromatic_offset = (kin - 5) % 260
    chromatic_num = (chromatic_offset // 5) + 1
    chromatic_start = ((4 + (chromatic_num - 1) * 5) % 260) + 1
    chromatic_end = ((chromatic_start - 1 + 4) % 260) + 1
    chromatic_color = _COLORS[(chromatic_num - 1) % 4]
    clan_code, clan_en, clan_zh = _CLAN_BY_COLOR[chromatic_color]

    return {
        "kin": kin,
        "tone": _tone_dict(tone),
        "seal": _seal_dict(seal),
        "color": seal.color,
        "direction": seal.direction,
        "earth_family": seal.earth_family,
        "oracle": {
            role: _oracle_member(target_kin) for role, target_kin in oracle_map.items()
        },
        "wavespell": {
            "number": wavespell_num,
            "position": ((kin - 1) % 13) + 1,
            "start_kin": wavespell_start,
            "end_kin": wavespell_start + 12,
            "seal_number": wavespell_seal.number,
            "seal_code": wavespell_seal.code,
            "seal_name_en": wavespell_seal.name_en,
            "seal_name_zh": wavespell_seal.name_zh,
            "color": wavespell_seal.color,
        },
        "castle": {
            "number": castle.number,
            "position": ((kin - 1) % 52) + 1,
            "wavespell_in_castle": ((wavespell_num - 1) % 4) + 1,
            "code": castle.code,
            "name_en": castle.name_en,
            "name_zh": castle.name_zh,
            "color": castle.color,
        },
        "harmonic": {
            "number": harmonic_num,
            "position": ((kin - 1) % 4) + 1,
            "start_kin": harmonic_start,
            "end_kin": harmonic_start + 3,
            "time_cell": time_cell,
            "time_cell_name_en": time_cell_en,
            "time_cell_name_zh": time_cell_zh,
        },
        "chromatic": {
            "number": chromatic_num,
            "position": (chromatic_offset % 5) + 1,
            "color": chromatic_color,
            "clan": clan_code,
            "clan_name_en": clan_en,
            "clan_name_zh": clan_zh,
            "start_kin": chromatic_start,
            "end_kin": chromatic_end,
        },
        "is_gap_portal": kin in GAP_KINS,
        "is_mystic_column": 121 <= kin <= 140,
    }


def _year_bearer_for_date(year: int, month: int, day: int) -> dict[str, JsonValue]:
    bearer_year = year if (month, day) >= (7, 26) else year - 1
    bearer_kin = _dreamspell_kin_proleptic(bearer_year, 7, 26)
    assert bearer_kin is not None
    tone = _TONES[(bearer_kin - 1) % 13]
    seal = _SEALS[(bearer_kin - 1) % 20]
    return {
        "kin": bearer_kin,
        "tone_number": tone.number,
        "tone_code": tone.code,
        "seal_number": seal.number,
        "seal_code": seal.code,
        "seal_name_en": seal.name_en,
        "seal_name_zh": seal.name_zh,
        "color": seal.color,
        "year_start_date": _format_gregorian_date(bearer_year, 7, 26),
        "year_end_date": _format_gregorian_date(bearer_year + 1, 7, 25),
    }


def _thirteen_moon_date(year: int, month: int, day: int) -> dict[str, JsonValue]:
    year_bearer = _year_bearer_for_date(year, month, day)
    if month == 2 and day == 29:
        return {
            "moon_number": None,
            "moon_tone_code": None,
            "moon_name_en": None,
            "moon_name_zh": None,
            "day_of_moon": None,
            "week_number": None,
            "week_color": None,
            "is_day_out_of_time": False,
            "is_hunab_ku": True,
            "plasma": None,
            "plasma_code": None,
            "plasma_name_en": None,
            "plasma_name_zh": None,
            "year_bearer": year_bearer,
        }
    if month == 7 and day == 25:
        return {
            "moon_number": None,
            "moon_tone_code": None,
            "moon_name_en": None,
            "moon_name_zh": None,
            "day_of_moon": None,
            "week_number": None,
            "week_color": None,
            "is_day_out_of_time": True,
            "is_hunab_ku": False,
            "plasma": None,
            "plasma_code": None,
            "plasma_name_en": None,
            "plasma_name_zh": None,
            "year_bearer": year_bearer,
        }
    doy_from_jul26 = (_doy_365(month, day) - _JUL26_DOY_365) % 365
    moon_num = (doy_from_jul26 // 28) + 1
    day_of_moon = (doy_from_jul26 % 28) + 1
    week_num = ((day_of_moon - 1) // 7) + 1
    plasma_num = ((day_of_moon - 1) % 7) + 1
    moon_tone = _TONES[moon_num - 1]
    plasma = _PLASMAS[plasma_num - 1]
    return {
        "moon_number": moon_num,
        "moon_tone_code": moon_tone.code,
        "moon_name_en": f"{moon_tone.name_en} Moon",
        "moon_name_zh": f"{moon_tone.name_zh}之月",
        "day_of_moon": day_of_moon,
        "week_number": week_num,
        "week_color": _COLORS[week_num - 1],
        "is_day_out_of_time": False,
        "is_hunab_ku": False,
        "plasma": plasma.number,
        "plasma_code": plasma.code,
        "plasma_name_en": plasma.name_en,
        "plasma_name_zh": plasma.name_zh,
        "year_bearer": year_bearer,
    }


def dreamspell_for_date(year: int, month: int, day: int) -> dict[str, JsonValue]:
    """Compute complete Dreamspell / 13-Moon profile for a proleptic Gregorian date."""
    _validate_civil_date(year, month, day)
    thirteen_moon = _thirteen_moon_date(year, month, day)
    if month == 2 and day == 29:
        before_kin = dreamspell_kin_for_date(year, 2, 28)
        after_kin = dreamspell_kin_for_date(year, 3, 1)
        return {
            "is_hunab_ku_leap_day": True,
            "leap_day_policy": LEAP_DAY_POLICY,
            "adjacent_before_kin": before_kin,
            "adjacent_after_kin": after_kin,
            "kin": None,
            "tone": None,
            "seal": None,
            "color": None,
            "direction": None,
            "earth_family": None,
            "oracle": None,
            "wavespell": None,
            "castle": None,
            "harmonic": None,
            "chromatic": None,
            "is_gap_portal": None,
            "is_mystic_column": None,
            "thirteen_moon_date": thirteen_moon,
        }
    kin = dreamspell_kin_for_date(year, month, day)
    assert kin is not None
    sig = dreamspell_signature_from_kin(kin)
    return {
        "is_hunab_ku_leap_day": False,
        "leap_day_policy": LEAP_DAY_POLICY,
        "adjacent_before_kin": None,
        "adjacent_after_kin": None,
        **sig,
        "thirteen_moon_date": thirteen_moon,
    }


def gregorian_to_jdn(year: int, month: int, day: int) -> int:
    """Convert a proleptic Gregorian date to Julian Day Number using pure integer math."""
    _validate_civil_date(year, month, day)
    a = (14 - month) // 12
    y = year + 4800 - a
    m = month + 12 * a - 3
    return day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045


def classic_maya_for_date(year: int, month: int, day: int) -> dict[str, JsonValue]:
    """Compute Classic Maya Long Count, Tzolk'in, Haab', Lord of the Night, and Calendar Round (GMT 584283)."""
    jdn = gregorian_to_jdn(year, month, day)
    total_days = jdn - CLASSIC_EPOCH_JDN

    baktun, rem = divmod(total_days, 144000)
    katun, rem = divmod(rem, 7200)
    tun, rem = divmod(rem, 360)
    uinal, kin_unit = divmod(rem, 20)

    tzolkin_kin = ((_CLASSIC_EPOCH_TZOLKIN_KIN - 1 + total_days) % 260) + 1
    tzolkin_number = ((tzolkin_kin - 1) % 13) + 1
    day_sign_number = ((tzolkin_kin - 1) % 20) + 1
    day_sign = _CLASSIC_DAY_SIGNS[day_sign_number - 1]

    haab_doy = (_CLASSIC_EPOCH_HAAB_DOY + total_days) % 365
    haab_month_idx0 = haab_doy // 20
    haab_day = haab_doy % 20
    haab_month = _HAAB_MONTHS[haab_month_idx0]

    night_idx = ((_CLASSIC_EPOCH_NIGHT_LORD - 1 + total_days) % 9) + 1
    lord_of_night: LordOfNightType = f"G{night_idx}"  # type: ignore[assignment]
    calendar_round_day = (total_days % 18980) + 1

    yb_total_days = total_days - haab_doy
    yb_kin = ((_CLASSIC_EPOCH_TZOLKIN_KIN - 1 + yb_total_days) % 260) + 1
    yb_num = ((yb_kin - 1) % 13) + 1
    yb_sign_num = ((yb_kin - 1) % 20) + 1
    yb_sign = _CLASSIC_DAY_SIGNS[yb_sign_num - 1]

    return {
        "correlation_constant": GMT_CORRELATION_CONSTANT,
        "long_count": {
            "baktun": baktun,
            "katun": katun,
            "tun": tun,
            "uinal": uinal,
            "kin": kin_unit,
            "formatted": f"{baktun}.{katun}.{tun}.{uinal}.{kin_unit}",
            "total_days_from_epoch": total_days,
            "julian_day_number": jdn,
        },
        "tzolkin": {
            "kin_number": tzolkin_kin,
            "number": tzolkin_number,
            "day_sign_number": day_sign.number,
            "maya_name": day_sign.maya_name,
            "code": day_sign.code,
            "name_zh": day_sign.name_zh,
            "formatted": f"{tzolkin_number} {day_sign.maya_name}",
        },
        "haab": {
            "day": haab_day,
            "month_index": haab_month.index,
            "month_code": haab_month.code,
            "month_maya": haab_month.maya_name,
            "month_zh": haab_month.name_zh,
            "is_wayeb": haab_month.is_wayeb,
            "formatted": f"{haab_day} {haab_month.maya_name}",
        },
        "year_bearer": {
            "kin_number": yb_kin,
            "number": yb_num,
            "day_sign_number": yb_sign.number,
            "maya_name": yb_sign.maya_name,
            "code": yb_sign.code,
            "name_zh": yb_sign.name_zh,
            "formatted": f"{yb_num} {yb_sign.maya_name}",
        },
        "lord_of_the_night": lord_of_night,
        "calendar_round_day": calendar_round_day,
    }


def _date_snapshot(year: int, month: int, day: int) -> dict[str, JsonValue]:
    _validate_civil_date(year, month, day)
    return {
        "gregorian_date": _format_gregorian_date(year, month, day),
        "dreamspell": dreamspell_for_date(year, month, day),
        "classic_maya": classic_maya_for_date(year, month, day),
    }


def _matching_oracle_roles(anchor_kin: int, other_kin: int) -> list[OracleRoleType]:
    oracle_map = _oracle_kins(anchor_kin)
    roles: list[OracleRoleType] = []
    for role in ("destiny", "guide", "analog", "antipode", "occult"):
        role_typed: OracleRoleType = role
        if oracle_map[role_typed] == other_kin:
            roles.append(role_typed)
    return roles


def _kin_relation(natal_kin: int, other_kin: int) -> dict[str, JsonValue]:
    natal_tone = ((natal_kin - 1) % 13) + 1
    natal_seal = _SEALS[(natal_kin - 1) % 20]
    other_tone = ((other_kin - 1) % 13) + 1
    other_seal = _SEALS[(other_kin - 1) % 20]
    natal_wavespell = ((natal_kin - 1) // 13) + 1
    other_wavespell = ((other_kin - 1) // 13) + 1
    natal_castle = ((natal_kin - 1) // 52) + 1
    other_castle = ((other_kin - 1) // 52) + 1
    roles = _matching_oracle_roles(natal_kin, other_kin)
    roles_json: list[JsonValue] = list(roles)
    delta_forward = (other_kin - natal_kin) % 260
    delta_backward = (natal_kin - other_kin) % 260
    return {
        "oracle_role": roles[0] if roles else None,
        "oracle_roles": roles_json,
        "kin_distance": min(delta_forward, delta_backward),
        "kin_delta_forward": delta_forward,
        "tone_delta": other_tone - natal_tone,
        "same_wavespell": natal_wavespell == other_wavespell,
        "same_castle": natal_castle == other_castle,
        "same_tone": natal_tone == other_tone,
        "same_seal": natal_seal.number == other_seal.number,
        "same_color": natal_seal.color == other_seal.color,
        "same_earth_family": natal_seal.earth_family == other_seal.earth_family,
    }


def _build_solar_return(
    birth_year: int,
    birth_month: int,
    birth_day: int,
    natal_kin: int | None,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
) -> dict[str, JsonValue]:
    if (analysis_year, analysis_month, analysis_day) < (
        birth_year,
        birth_month,
        birth_day,
    ):
        return {
            "status": "pre_birth",
            "birthday_year": None,
            "is_leap_birthday_year": None,
            "solar_return_date": None,
            "age_years": None,
            "destiny_cycle_year": None,
            "destiny_castle_quarter": None,
            "destiny_castle_quarter_color": None,
            "destiny_castle_quarter_position": None,
            "is_hunab_ku_leap_day": None,
            "adjacent_before_kin": None,
            "adjacent_after_kin": None,
            "kin": None,
            "tone": None,
            "seal": None,
            "color": None,
            "direction": None,
            "earth_family": None,
            "wavespell": None,
            "castle": None,
            "relation_to_natal_kin": None,
        }
    is_feb29_birth = birth_month == 2 and birth_day == 29
    birthday_year = (
        analysis_year
        if (analysis_month, analysis_day) >= (birth_month, birth_day)
        else analysis_year - 1
    )
    age_years = birthday_year - birth_year
    cycle_year = age_years % 52
    quarter = (cycle_year // 13) + 1
    quarter_pos = (cycle_year % 13) + 1
    is_leap_birthday = _is_leap_year(birthday_year)

    if is_feb29_birth:
        if is_leap_birthday:
            sr_date_str: str | None = _format_gregorian_date(birthday_year, 2, 29)
            sr_dreamspell = dreamspell_for_date(birthday_year, 2, 29)
            is_hunab_ku = True
            before_kin = sr_dreamspell["adjacent_before_kin"]
            after_kin = sr_dreamspell["adjacent_after_kin"]
        else:
            sr_date_str = None
            is_hunab_ku = False
            before_kin = dreamspell_kin_for_date(birthday_year, 2, 28)
            after_kin = dreamspell_kin_for_date(birthday_year, 3, 1)
        return {
            "birthday_year": birthday_year,
            "is_leap_birthday_year": is_leap_birthday,
            "solar_return_date": sr_date_str,
            "age_years": age_years,
            "destiny_cycle_year": cycle_year,
            "destiny_castle_quarter": quarter,
            "destiny_castle_quarter_color": _COLORS[quarter - 1],
            "destiny_castle_quarter_position": quarter_pos,
            "is_hunab_ku_leap_day": is_hunab_ku,
            "adjacent_before_kin": before_kin,
            "adjacent_after_kin": after_kin,
            "kin": None,
            "tone": None,
            "seal": None,
            "color": None,
            "direction": None,
            "earth_family": None,
            "wavespell": None,
            "castle": None,
            "relation_to_natal_kin": None,
        }

    sr_date_str = _format_gregorian_date(birthday_year, birth_month, birth_day)
    sr_dreamspell = dreamspell_for_date(birthday_year, birth_month, birth_day)
    sr_kin_val = sr_dreamspell["kin"]
    sr_kin = sr_kin_val if isinstance(sr_kin_val, int) else None
    relation = (
        _kin_relation(natal_kin, sr_kin)
        if natal_kin is not None and sr_kin is not None
        else None
    )

    return {
        "birthday_year": birthday_year,
        "is_leap_birthday_year": is_leap_birthday,
        "solar_return_date": sr_date_str,
        "age_years": age_years,
        "destiny_cycle_year": cycle_year,
        "destiny_castle_quarter": quarter,
        "destiny_castle_quarter_color": _COLORS[quarter - 1],
        "destiny_castle_quarter_position": quarter_pos,
        "is_hunab_ku_leap_day": sr_dreamspell["is_hunab_ku_leap_day"],
        "adjacent_before_kin": sr_dreamspell["adjacent_before_kin"],
        "adjacent_after_kin": sr_dreamspell["adjacent_after_kin"],
        "kin": sr_kin,
        "tone": sr_dreamspell["tone"],
        "seal": sr_dreamspell["seal"],
        "color": sr_dreamspell["color"],
        "direction": sr_dreamspell["direction"],
        "earth_family": sr_dreamspell["earth_family"],
        "wavespell": sr_dreamspell["wavespell"],
        "castle": sr_dreamspell["castle"],
        "relation_to_natal_kin": relation,
    }


def _build_destiny_cycle_52_years(
    birth_year: int,
    birth_month: int,
    birth_day: int,
    natal_kin: int | None,
) -> list[dict[str, JsonValue]]:
    entries: list[dict[str, JsonValue]] = []
    is_feb29_birth = birth_month == 2 and birth_day == 29
    for cycle_year in range(52):
        greg_year = birth_year + cycle_year
        if greg_year > 9999:
            break
        quarter = (cycle_year // 13) + 1
        quarter_pos = (cycle_year % 13) + 1
        if is_feb29_birth:
            is_leap = _is_leap_year(greg_year)
            before_kin = _dreamspell_kin_proleptic(greg_year, 2, 28)
            after_kin = _dreamspell_kin_proleptic(greg_year, 3, 1)
            entries.append(
                {
                    "cycle_year": cycle_year,
                    "gregorian_year": greg_year,
                    "solar_return_date": (
                        _format_gregorian_date(greg_year, 2, 29) if is_leap else None
                    ),
                    "destiny_castle_quarter": quarter,
                    "destiny_castle_quarter_color": _COLORS[quarter - 1],
                    "destiny_castle_quarter_position": quarter_pos,
                    "is_hunab_ku_leap_day": is_leap,
                    "adjacent_before_kin": before_kin,
                    "adjacent_after_kin": after_kin,
                    "kin": None,
                    "tone_number": None,
                    "tone_code": None,
                    "seal_number": None,
                    "seal_code": None,
                    "color": None,
                    "wavespell_number": None,
                    "castle_number": None,
                    "is_gap_portal": None,
                    "oracle_role_to_natal": None,
                }
            )
            continue

        kin = _dreamspell_kin_proleptic(greg_year, birth_month, birth_day)
        assert kin is not None
        tone = _TONES[(kin - 1) % 13]
        seal = _SEALS[(kin - 1) % 20]
        wavespell_num = ((kin - 1) // 13) + 1
        castle_num = ((kin - 1) // 52) + 1
        roles = _matching_oracle_roles(natal_kin, kin) if natal_kin is not None else []
        entries.append(
            {
                "cycle_year": cycle_year,
                "gregorian_year": greg_year,
                "solar_return_date": (
                    _format_gregorian_date(greg_year, birth_month, birth_day)
                ),
                "destiny_castle_quarter": quarter,
                "destiny_castle_quarter_color": _COLORS[quarter - 1],
                "destiny_castle_quarter_position": quarter_pos,
                "is_hunab_ku_leap_day": False,
                "adjacent_before_kin": None,
                "adjacent_after_kin": None,
                "kin": kin,
                "tone_number": tone.number,
                "tone_code": tone.code,
                "seal_number": seal.number,
                "seal_code": seal.code,
                "color": seal.color,
                "wavespell_number": wavespell_num,
                "castle_number": castle_num,
                "is_gap_portal": kin in GAP_KINS,
                "oracle_role_to_natal": roles[0] if roles else None,
            }
        )
    return entries


def _build_compatibility(
    natal_snapshot: dict[str, JsonValue],
    p2_year: int,
    p2_month: int,
    p2_day: int,
) -> dict[str, JsonValue]:
    p2_snapshot = _date_snapshot(p2_year, p2_month, p2_day)
    p1_dream = natal_snapshot["dreamspell"]
    p2_dream = p2_snapshot["dreamspell"]
    assert isinstance(p1_dream, dict) and isinstance(p2_dream, dict)
    k1_raw = p1_dream["kin"]
    k2_raw = p2_dream["kin"]
    k1 = k1_raw if isinstance(k1_raw, int) else None
    k2 = k2_raw if isinstance(k2_raw, int) else None

    p1_classic = natal_snapshot["classic_maya"]
    p2_classic = p2_snapshot["classic_maya"]
    assert isinstance(p1_classic, dict) and isinstance(p2_classic, dict)
    p1_tz = p1_classic["tzolkin"]
    p2_tz = p2_classic["tzolkin"]
    p1_haab = p1_classic["haab"]
    p2_haab = p2_classic["haab"]
    assert isinstance(p1_tz, dict) and isinstance(p2_tz, dict)
    assert isinstance(p1_haab, dict) and isinstance(p2_haab, dict)
    tk1 = p1_tz["kin_number"]
    tk2 = p2_tz["kin_number"]
    assert isinstance(tk1, int) and isinstance(tk2, int)
    tz_forward = (tk2 - tk1) % 260
    tz_backward = (tk1 - tk2) % 260
    classic_cmp: dict[str, JsonValue] = {
        "tzolkin_distance": min(tz_forward, tz_backward),
        "tzolkin_delta_forward": tz_forward,
        "same_day_sign": p1_tz["day_sign_number"] == p2_tz["day_sign_number"],
        "same_tzolkin_number": p1_tz["number"] == p2_tz["number"],
        "same_haab_month": p1_haab["month_index"] == p2_haab["month_index"],
        "same_lord_of_the_night": (
            p1_classic["lord_of_the_night"] == p2_classic["lord_of_the_night"]
        ),
    }

    if k1 is None or k2 is None:
        return {
            "person2": p2_snapshot,
            "combined_kin": None,
            "oracle_roles": None,
            "same_wavespell": None,
            "same_castle": None,
            "same_tone": None,
            "same_seal": None,
            "same_color": None,
            "same_earth_family": None,
            "kin_distance": None,
            "kin_delta_forward": None,
            "classic_maya_comparison": classic_cmp,
        }

    combined_kin_num = ((k1 + k2 - 1) % 260) + 1
    combined_kin = dreamspell_signature_from_kin(combined_kin_num)
    p2_in_p1 = _matching_oracle_roles(k1, k2)
    p1_in_p2 = _matching_oracle_roles(k2, k1)
    oracle_roles: dict[str, JsonValue] = {
        "person2_in_person1_oracle": list(p2_in_p1),
        "person1_in_person2_oracle": list(p1_in_p2),
        "person2_primary_role_in_person1": p2_in_p1[0] if p2_in_p1 else None,
        "person1_primary_role_in_person2": p1_in_p2[0] if p1_in_p2 else None,
        "is_destiny_twin": k1 == k2,
        "is_analog_pair": "analog" in p2_in_p1,
        "is_antipode_pair": "antipode" in p2_in_p1,
        "is_occult_pair": "occult" in p2_in_p1,
        "person2_guides_person1": "guide" in p2_in_p1,
        "person1_guides_person2": "guide" in p1_in_p2,
    }
    rel = _kin_relation(k1, k2)
    return {
        "person2": p2_snapshot,
        "combined_kin": combined_kin,
        "oracle_roles": oracle_roles,
        "same_wavespell": rel["same_wavespell"],
        "same_castle": rel["same_castle"],
        "same_tone": rel["same_tone"],
        "same_seal": rel["same_seal"],
        "same_color": rel["same_color"],
        "same_earth_family": rel["same_earth_family"],
        "kin_distance": rel["kin_distance"],
        "kin_delta_forward": rel["kin_delta_forward"],
        "classic_maya_comparison": classic_cmp,
    }


def _build_provenance() -> dict[str, JsonValue]:
    return {
        "method_id": METHOD_ID,
        "dreamspell_system": "arguelles_13_moon_dreamspell_260",
        "dreamspell_anchor_date": DREAMSPELL_ANCHOR_DATE,
        "dreamspell_anchor_kin": DREAMSPELL_ANCHOR_KIN,
        "leap_day_policy": LEAP_DAY_POLICY,
        "classic_correlation": "gmt_584283",
        "gmt_correlation_constant": GMT_CORRELATION_CONSTANT,
        "classic_epoch_jdn": CLASSIC_EPOCH_JDN,
        "classic_epoch_long_count": "0.0.0.0.0",
        "classic_epoch_tzolkin": "4 Ahaw",
        "classic_epoch_haab": "8 Kumk'u",
        "classic_epoch_lord_of_the_night": "G9",
        "calendar_round_epoch_anchor": "4_ahaw_8_kumku",
        "calendar_basis": "proleptic_gregorian",
        "gap_portal_count": len(GAP_KINS),
        "gap_symmetry_rule": "k in gap_kins <=> (261 - k) in gap_kins",
    }


def build_mayan_calendar_result(
    *,
    birth_year: int,
    birth_month: int,
    birth_day: int,
    analysis_year: int | None = None,
    analysis_month: int | None = None,
    analysis_day: int | None = None,
    person2_birth_year: int | None = None,
    person2_birth_month: int | None = None,
    person2_birth_day: int | None = None,
) -> dict[str, JsonValue]:
    """Build complete Mayan Calendar (Dreamspell + Classic Maya GMT 584283) calculation result."""
    natal_snapshot = _date_snapshot(birth_year, birth_month, birth_day)
    natal_dream = natal_snapshot["dreamspell"]
    assert isinstance(natal_dream, dict)
    natal_kin_raw = natal_dream["kin"]
    natal_kin = natal_kin_raw if isinstance(natal_kin_raw, int) else None

    if (
        analysis_year is not None
        and analysis_month is not None
        and analysis_day is not None
    ):
        _validate_civil_date(analysis_year, analysis_month, analysis_day)
        _validate_civil_date(birth_year, birth_month, birth_day)
        if (analysis_year, analysis_month, analysis_day) < (
            birth_year,
            birth_month,
            birth_day,
        ):
            raise ParameterError(
                "analysis_date 不能早于 birth_date",
                [{"path": "analysis_year", "code": "chronology_error"}],
            )

    destiny_cycle: list[JsonValue] = list(
        _build_destiny_cycle_52_years(birth_year, birth_month, birth_day, natal_kin)
    )
    result: dict[str, JsonValue] = {
        "natal": natal_snapshot,
        "destiny_cycle_52_years": destiny_cycle,
        "provenance": _build_provenance(),
    }
    if len(destiny_cycle) < 52:
        result["destiny_cycle_52_years_total_count"] = 52
        result["destiny_cycle_52_years_truncated"] = True

    if (
        analysis_year is not None
        and analysis_month is not None
        and analysis_day is not None
    ):
        transit_snapshot = _date_snapshot(analysis_year, analysis_month, analysis_day)
        transit_dream = transit_snapshot["dreamspell"]
        assert isinstance(transit_dream, dict)
        transit_kin_raw = transit_dream["kin"]
        transit_kin = transit_kin_raw if isinstance(transit_kin_raw, int) else None
        transit_rel = (
            _kin_relation(natal_kin, transit_kin)
            if natal_kin is not None and transit_kin is not None
            else None
        )
        result["timing"] = {
            "analysis_date": f"{analysis_year:04d}-{analysis_month:02d}-{analysis_day:02d}",
            "transit_date": transit_snapshot,
            "solar_return": _build_solar_return(
                birth_year,
                birth_month,
                birth_day,
                natal_kin,
                analysis_year,
                analysis_month,
                analysis_day,
            ),
            "transit_relation_to_natal": transit_rel,
        }

    if (
        person2_birth_year is not None
        and person2_birth_month is not None
        and person2_birth_day is not None
    ):
        result["compatibility"] = _build_compatibility(
            natal_snapshot,
            person2_birth_year,
            person2_birth_month,
            person2_birth_day,
        )

    return result
