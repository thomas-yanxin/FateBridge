"""Classical Parashari Ashtakoota (8-Koota) Vedic lunar compatibility engine."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypedDict

from pydantic import JsonValue

from fatebridge.core.astro.astrology_tables import SIGNS
from fatebridge.core.jyotish.dasha import nakshatra
from fatebridge.core.jyotish.vargas import RASI_LORDS, longitude_ratio
from fatebridge.utils.birth_input import Gender

VarnaName = Literal["shudra", "vaishya", "kshatriya", "brahmin"]
VashyaName = Literal["chatushpada", "manav", "jalachara", "vanachara", "keeta"]
GanaName = Literal["deva", "manushya", "rakshasa"]
NadiName = Literal["adi", "madhya", "antya"]

MANGLIK_HOUSES: frozenset[int] = frozenset({1, 2, 4, 7, 8, 12})

# Varna rank by Rashi index (0=Aries .. 11=Pisces)
_VARNA_BY_RASHI: tuple[tuple[VarnaName, int], ...] = (
    ("kshatriya", 3),  # 0 Aries
    ("vaishya", 2),  # 1 Taurus
    ("shudra", 1),  # 2 Gemini
    ("brahmin", 4),  # 3 Cancer
    ("kshatriya", 3),  # 4 Leo
    ("vaishya", 2),  # 5 Virgo
    ("shudra", 1),  # 6 Libra
    ("brahmin", 4),  # 7 Scorpio
    ("kshatriya", 3),  # 8 Sagittarius
    ("vaishya", 2),  # 9 Capricorn
    ("shudra", 1),  # 10 Aquarius
    ("brahmin", 4),  # 11 Pisces
)

# Standard Muhurta Chintamani symmetric Vashya compatibility table (max 2.0)
_VASHYA_MATRIX: dict[tuple[VashyaName, VashyaName], float] = {
    ("chatushpada", "chatushpada"): 2.0,
    ("chatushpada", "manav"): 1.0,
    ("chatushpada", "jalachara"): 1.0,
    ("chatushpada", "vanachara"): 0.0,
    ("chatushpada", "keeta"): 1.0,
    ("manav", "chatushpada"): 1.0,
    ("manav", "manav"): 2.0,
    ("manav", "jalachara"): 0.5,
    ("manav", "vanachara"): 0.0,
    ("manav", "keeta"): 1.0,
    ("jalachara", "chatushpada"): 1.0,
    ("jalachara", "manav"): 0.5,
    ("jalachara", "jalachara"): 2.0,
    ("jalachara", "vanachara"): 1.0,
    ("jalachara", "keeta"): 1.0,
    ("vanachara", "chatushpada"): 0.0,
    ("vanachara", "manav"): 0.0,
    ("vanachara", "jalachara"): 1.0,
    ("vanachara", "vanachara"): 2.0,
    ("vanachara", "keeta"): 0.0,
    ("keeta", "chatushpada"): 1.0,
    ("keeta", "manav"): 1.0,
    ("keeta", "jalachara"): 1.0,
    ("keeta", "vanachara"): 0.0,
    ("keeta", "keeta"): 2.0,
}

_TARA_NAMES: dict[int, str] = {
    1: "janma",
    2: "sampat",
    3: "vipat",
    4: "kshema",
    5: "pratyak",
    6: "sadhana",
    7: "naidhana",
    8: "mitra",
    9: "parama_mitra",
}
_INAUSPICIOUS_TARAS: frozenset[int] = frozenset({3, 5, 7})

# 27 Nakshatras -> 14 Yoni animals (1-based index -> animal)
_YONI_BY_NAKSHATRA: tuple[str, ...] = (
    "horse",  # 1 Ashwini
    "elephant",  # 2 Bharani
    "sheep",  # 3 Krittika
    "serpent",  # 4 Rohini
    "serpent",  # 5 Mrigashira
    "dog",  # 6 Ardra
    "cat",  # 7 Punarvasu
    "sheep",  # 8 Pushya
    "cat",  # 9 Ashlesha
    "rat",  # 10 Magha
    "rat",  # 11 Purva Phalguni
    "cow",  # 12 Uttara Phalguni
    "buffalo",  # 13 Hasta
    "tiger",  # 14 Chitra
    "buffalo",  # 15 Swati
    "tiger",  # 16 Vishakha
    "deer",  # 17 Anuradha
    "deer",  # 18 Jyeshtha
    "dog",  # 19 Mula
    "monkey",  # 20 Purva Ashadha
    "mongoose",  # 21 Uttara Ashadha
    "monkey",  # 22 Shravana
    "lion",  # 23 Dhanishta
    "horse",  # 24 Shatabhisha
    "lion",  # 25 Purva Bhadrapada
    "cow",  # 26 Uttara Bhadrapada
    "elephant",  # 27 Revati
)

_YONI_ANIMALS: tuple[str, ...] = (
    "horse",
    "elephant",
    "sheep",
    "serpent",
    "dog",
    "cat",
    "rat",
    "cow",
    "buffalo",
    "tiger",
    "deer",
    "monkey",
    "mongoose",
    "lion",
)

# Classical 14x14 Yoni matrix rows ordered by _YONI_ANIMALS (Muhurta Chintamani)
_YONI_MATRIX_ROWS: tuple[tuple[int, ...], ...] = (
    # ho el sh se do ca ra co bu ti de mo mg li
    (4, 2, 2, 3, 2, 2, 2, 1, 0, 1, 3, 3, 2, 1),  # horse
    (2, 4, 3, 3, 2, 2, 2, 2, 3, 1, 2, 3, 2, 0),  # elephant
    (2, 3, 4, 2, 1, 2, 1, 3, 3, 1, 2, 0, 3, 1),  # sheep
    (3, 3, 2, 4, 2, 1, 1, 1, 1, 2, 2, 2, 0, 2),  # serpent
    (2, 2, 1, 2, 4, 2, 1, 2, 2, 1, 0, 2, 2, 1),  # dog
    (2, 2, 2, 1, 2, 4, 0, 2, 2, 1, 3, 3, 2, 1),  # cat
    (2, 2, 1, 1, 1, 0, 4, 2, 2, 2, 2, 2, 1, 2),  # rat
    (1, 2, 3, 1, 2, 2, 2, 4, 3, 0, 3, 2, 2, 1),  # cow
    (0, 3, 3, 1, 2, 2, 2, 3, 4, 1, 2, 2, 2, 1),  # buffalo
    (1, 1, 1, 2, 1, 1, 2, 0, 1, 4, 1, 1, 2, 1),  # tiger
    (3, 2, 2, 2, 0, 3, 2, 3, 2, 1, 4, 2, 2, 1),  # deer
    (3, 3, 0, 2, 2, 3, 2, 2, 2, 1, 2, 4, 3, 2),  # monkey
    (2, 2, 3, 0, 2, 2, 1, 2, 2, 2, 2, 3, 4, 2),  # mongoose
    (1, 0, 1, 2, 1, 1, 2, 1, 1, 1, 1, 2, 2, 4),  # lion
)
_YONI_INDEX: dict[str, int] = {animal: idx for idx, animal in enumerate(_YONI_ANIMALS)}

# Classical Parashari permanent Graha friendships (Sun..Saturn)
_GRAHA_RELATIONS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "sun": (frozenset({"moon", "mars", "jupiter"}), frozenset({"venus", "saturn"})),
    "moon": (frozenset({"sun", "mercury"}), frozenset()),
    "mars": (frozenset({"sun", "moon", "jupiter"}), frozenset({"mercury"})),
    "mercury": (frozenset({"sun", "venus"}), frozenset({"moon"})),
    "jupiter": (frozenset({"sun", "moon", "mars"}), frozenset({"mercury", "venus"})),
    "venus": (frozenset({"mercury", "saturn"}), frozenset({"sun", "moon"})),
    "saturn": (frozenset({"mercury", "venus"}), frozenset({"sun", "moon", "mars"})),
}

_GANA_BY_NAKSHATRA: dict[int, GanaName] = {
    **{n: "deva" for n in (1, 5, 7, 8, 13, 15, 17, 22, 27)},
    **{n: "manushya" for n in (2, 4, 6, 11, 12, 20, 21, 25, 26)},
    **{n: "rakshasa" for n in (3, 9, 10, 14, 16, 18, 19, 23, 24)},
}

_NADI_BY_NAKSHATRA: dict[int, NadiName] = {
    **{n: "adi" for n in (1, 6, 7, 12, 13, 18, 19, 24, 25)},
    **{n: "madhya" for n in (2, 5, 8, 11, 14, 17, 20, 23, 26)},
    **{n: "antya" for n in (3, 4, 9, 10, 15, 16, 21, 22, 27)},
}


class MoonSignature(TypedDict):
    rashi_index: int
    rashi: str
    rashi_lord: str
    nakshatra_index: int
    nakshatra: str
    pada: int
    vashya: VashyaName


@dataclass(frozen=True)
class LunarState:
    rashi_index: int
    rashi: str
    rashi_lord: str
    nakshatra_index: int
    nakshatra: str
    pada: int
    vashya: VashyaName

    def signature(self) -> MoonSignature:
        return {
            "rashi_index": self.rashi_index,
            "rashi": self.rashi,
            "rashi_lord": self.rashi_lord,
            "nakshatra_index": self.nakshatra_index,
            "nakshatra": self.nakshatra,
            "pada": self.pada,
            "vashya": self.vashya,
        }


def _vashya_for_rashi_degree(rashi_index: int, degree_in_rashi: float) -> VashyaName:
    if rashi_index in (0, 1):
        return "chatushpada"
    if rashi_index in (2, 5, 6, 10):
        return "manav"
    if rashi_index in (3, 11):
        return "jalachara"
    if rashi_index == 4:
        return "vanachara"
    if rashi_index == 7:
        return "keeta"
    if rashi_index == 8:
        return "manav" if degree_in_rashi < 15.0 else "chatushpada"
    return "chatushpada" if degree_in_rashi < 15.0 else "jalachara"


def moon_lunar_state(moon_longitude: float) -> LunarState:
    """Derive exact Rashi, Nakshatra, Pada, Rashi lord, and Vashya from sidereal Moon longitude."""
    numerator, denominator = longitude_ratio(moon_longitude)
    rashi_index = (numerator // (denominator * 30)) % 12
    degree_in_rashi = float((numerator % (denominator * 30)) / denominator)
    nk = nakshatra(moon_longitude)
    return LunarState(
        rashi_index=rashi_index,
        rashi=SIGNS[rashi_index],
        rashi_lord=RASI_LORDS[rashi_index],
        nakshatra_index=nk["index"],
        nakshatra=nk["name"],
        pada=nk["pada"],
        vashya=_vashya_for_rashi_degree(rashi_index, degree_in_rashi),
    )


def _graha_relation(lord_a: str, lord_b: str) -> Literal["friend", "neutral", "enemy"]:
    friends, enemies = _GRAHA_RELATIONS[lord_a]
    if lord_b in friends:
        return "friend"
    if lord_b in enemies:
        return "enemy"
    return "neutral"


def _graha_maitri_points(lord1: str, lord2: str) -> tuple[float, str, str]:
    if lord1 == lord2:
        return 5.0, "same_lord", "same_lord"
    r12 = _graha_relation(lord1, lord2)
    r21 = _graha_relation(lord2, lord1)
    pair = {r12, r21}
    if pair == {"friend"}:
        return 5.0, r12, r21
    if pair == {"friend", "neutral"}:
        return 4.0, r12, r21
    if pair == {"neutral"}:
        return 3.0, r12, r21
    if pair == {"friend", "enemy"}:
        return 1.0, r12, r21
    if pair == {"neutral", "enemy"}:
        return 0.5, r12, r21
    return 0.0, r12, r21


def _directional_pair(
    person1_gender: Gender,
    person2_gender: Gender,
) -> tuple[Literal["person1", "person2"], Literal["person1", "person2"], str]:
    if person1_gender == "male" and person2_gender == "female":
        return "person1", "person2", "gender_var_male_vadhu_female"
    if person1_gender == "female" and person2_gender == "male":
        return "person2", "person1", "gender_var_male_vadhu_female"
    return "person1", "person2", "positional_person1_first_person2_second"


def _bhakoot_pair_type(r1: int, r2: int) -> str:
    diff = (r2 - r1) % 12
    mapping = {
        0: "1/1",
        1: "2/12",
        2: "3/11",
        3: "4/10",
        4: "5/9",
        5: "6/8",
        6: "1/7",
        7: "6/8",
        8: "5/9",
        9: "4/10",
        10: "3/11",
        11: "2/12",
    }
    return mapping[diff]


def evaluate_manglik_from_houses(
    person1_mars_house: int,
    person2_mars_house: int,
) -> dict[str, JsonValue]:
    """Compute classical Lagna Manglik status (Mars in houses 1, 2, 4, 7, 8, 12)."""
    p1_manglik = person1_mars_house in MANGLIK_HOUSES
    p2_manglik = person2_mars_house in MANGLIK_HOUSES
    mutual_cancellation = p1_manglik and p2_manglik
    if not p1_manglik and not p2_manglik:
        status = "absent"
    elif mutual_cancellation:
        status = "present_both_cancelled"
    else:
        status = "present_one_sided"
    return {
        "status": status,
        "person1_manglik": p1_manglik,
        "person2_manglik": p2_manglik,
        "person1_mars_house": person1_mars_house,
        "person2_mars_house": person2_mars_house,
        "mutual_cancellation": mutual_cancellation,
        "checked_houses": list(sorted(MANGLIK_HOUSES)),
        "reference_lagna": "d1_whole_sign_ascendant",
    }


def compute_ashtakoota(
    person1: LunarState,
    person2: LunarState,
    *,
    person1_gender: Gender = "unknown",
    person2_gender: Gender = "unknown",
    manglik_dosha: (
        dict[str, JsonValue]
        | Literal[
            "unavailable_unknown_birth_time",
            "unavailable_birth_time_window",
            "unavailable_missing_coordinates",
            "unavailable_unresolved_ascendant",
        ]
    ),
) -> dict[str, JsonValue]:
    """Compute full 8-Koota points, classical doshas, and parihara cancellations."""
    first_role, second_role, role_basis = _directional_pair(
        person1_gender, person2_gender
    )

    # 1. Varna (max 1.0)
    varna1, rank1 = _VARNA_BY_RASHI[person1.rashi_index]
    varna2, rank2 = _VARNA_BY_RASHI[person2.rashi_index]
    var_rank = rank1 if first_role == "person1" else rank2
    vadhu_rank = rank2 if second_role == "person2" else rank1
    varna_pts = 1.0 if var_rank >= vadhu_rank else 0.0

    # 2. Vashya (max 2.0)
    vashya_pts = _VASHYA_MATRIX[(person1.vashya, person2.vashya)]

    # 3. Tara (max 3.0)
    n1 = person1.nakshatra_index
    n2 = person2.nakshatra_index
    tara_12 = ((n2 - n1) % 27) % 9 + 1
    tara_21 = ((n1 - n2) % 27) % 9 + 1
    t12_good = tara_12 not in _INAUSPICIOUS_TARAS
    t21_good = tara_21 not in _INAUSPICIOUS_TARAS
    if t12_good and t21_good:
        tara_pts = 3.0
    elif t12_good or t21_good:
        tara_pts = 1.5
    else:
        tara_pts = 0.0

    # 4. Yoni (max 4.0)
    yoni1 = _YONI_BY_NAKSHATRA[n1 - 1]
    yoni2 = _YONI_BY_NAKSHATRA[n2 - 1]
    yoni_pts = float(_YONI_MATRIX_ROWS[_YONI_INDEX[yoni1]][_YONI_INDEX[yoni2]])

    # 5. Graha Maitri (max 5.0)
    maitri_pts, rel12, rel21 = _graha_maitri_points(
        person1.rashi_lord, person2.rashi_lord
    )

    # 6. Gana (max 6.0)
    gana1 = _GANA_BY_NAKSHATRA[n1]
    gana2 = _GANA_BY_NAKSHATRA[n2]
    var_gana = gana1 if first_role == "person1" else gana2
    vadhu_gana = gana2 if second_role == "person2" else gana1
    if var_gana == vadhu_gana:
        gana_pts = 6.0
    elif (var_gana, vadhu_gana) == ("deva", "manushya"):
        gana_pts = 6.0
    elif (var_gana, vadhu_gana) == ("manushya", "deva"):
        gana_pts = 5.0
    elif (var_gana, vadhu_gana) == ("rakshasa", "deva"):
        gana_pts = 1.0
    else:
        gana_pts = 0.0

    # 7. Bhakoot (max 7.0)
    pair_type = _bhakoot_pair_type(person1.rashi_index, person2.rashi_index)
    bhakoot_dosha_present = pair_type in {"2/12", "5/9", "6/8"}
    bhakoot_pts = 0.0 if bhakoot_dosha_present else 7.0

    # 8. Nadi (max 8.0)
    nadi1 = _NADI_BY_NAKSHATRA[n1]
    nadi2 = _NADI_BY_NAKSHATRA[n2]
    nadi_dosha_present = nadi1 == nadi2
    nadi_pts = 0.0 if nadi_dosha_present else 8.0

    total = round(
        varna_pts
        + vashya_pts
        + tara_pts
        + yoni_pts
        + maitri_pts
        + gana_pts
        + bhakoot_pts
        + nadi_pts,
        2,
    )

    parihara: list[JsonValue] = []
    if nadi_dosha_present:
        if person1.rashi_index == person2.rashi_index and n1 != n2:
            parihara.append("nadi_dosha_cancelled_same_rashi_different_nakshatra")
        if n1 == n2 and person1.rashi_index != person2.rashi_index:
            parihara.append("nadi_dosha_cancelled_same_nakshatra_different_rashi")
        if n1 == n2 and person1.pada != person2.pada:
            parihara.append("nadi_dosha_cancelled_same_nakshatra_different_pada")
    if bhakoot_dosha_present:
        if person1.rashi_lord == person2.rashi_lord:
            parihara.append("bhakoot_dosha_cancelled_same_rashi_lord")
        elif maitri_pts == 5.0:
            parihara.append("bhakoot_dosha_cancelled_graha_maitri_mutual_friends")
    if isinstance(manglik_dosha, dict) and manglik_dosha.get("mutual_cancellation"):
        parihara.append("manglik_dosha_cancelled_mutual_mars_placement")

    kootas: dict[str, JsonValue] = {
        "varna": {
            "points": varna_pts,
            "max_points": 1.0,
            "person1_varna": varna1,
            "person2_varna": varna2,
            "directional_basis": role_basis,
        },
        "vashya": {
            "points": vashya_pts,
            "max_points": 2.0,
            "person1_vashya": person1.vashya,
            "person2_vashya": person2.vashya,
        },
        "tara": {
            "points": tara_pts,
            "max_points": 3.0,
            "person1_to_person2_tara": _TARA_NAMES[tara_12],
            "person2_to_person1_tara": _TARA_NAMES[tara_21],
        },
        "yoni": {
            "points": yoni_pts,
            "max_points": 4.0,
            "person1_yoni": yoni1,
            "person2_yoni": yoni2,
        },
        "graha_maitri": {
            "points": maitri_pts,
            "max_points": 5.0,
            "person1_rashi_lord": person1.rashi_lord,
            "person2_rashi_lord": person2.rashi_lord,
            "person1_to_person2_relation": rel12,
            "person2_to_person1_relation": rel21,
        },
        "gana": {
            "points": gana_pts,
            "max_points": 6.0,
            "person1_gana": gana1,
            "person2_gana": gana2,
            "directional_basis": role_basis,
        },
        "bhakoot": {
            "points": bhakoot_pts,
            "max_points": 7.0,
            "rashi_pair": pair_type,
        },
        "nadi": {
            "points": nadi_pts,
            "max_points": 8.0,
            "person1_nadi": nadi1,
            "person2_nadi": nadi2,
        },
    }

    doshas: dict[str, JsonValue] = {
        "nadi_dosha": nadi_dosha_present,
        "bhakoot_dosha": bhakoot_dosha_present,
        "manglik_dosha": manglik_dosha,
    }

    return {
        "kootas": kootas,
        "koota_points_total": total,
        "max_points": 36.0,
        "doshas": doshas,
        "parihara_cancellations": parihara,
    }
