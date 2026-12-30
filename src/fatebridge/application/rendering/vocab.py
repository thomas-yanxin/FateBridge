"""Single-language domain vocabulary mappings for Markdown rendering."""

from __future__ import annotations

from typing import cast

from fatebridge.utils.data import load_package_json

_V = cast(
    dict[str, object],
    load_package_json("reference", "rendering_vocab.json"),
)


def _d(key: str) -> dict[str, str]:
    return cast(dict[str, str], _V[key])


ELEM_ZH = _d("ELEM_ZH")
POLARITY_ZH = _d("POLARITY_ZH")
MONTH_PHASE_ZH = _d("MONTH_PHASE_ZH")
PILLAR_ZH = _d("PILLAR_ZH")
DIRECTION_ZH = _d("DIRECTION_ZH")
GENDER_ZH = _d("GENDER_ZH")
BODY_ZH = _d("BODY_ZH")
SIGN_ZH = _d("SIGN_ZH")
ASPECT_ZH = _d("ASPECT_ZH")
DIGNITY_ZH = _d("DIGNITY_ZH")
MODALITY_ZH = _d("MODALITY_ZH")
STATUS_ZH = _d("STATUS_ZH")
REL_TYPE_ZH = _d("REL_TYPE_ZH")
MUTAGEN_ZH = _d("MUTAGEN_ZH")
DOOR_REL_ZH = _d("DOOR_REL_ZH")
HD_TYPE_ZH = _d("HD_TYPE_ZH")
HD_AUTHORITY_ZH = _d("HD_AUTHORITY_ZH")
WEEKDAY_ZH = _d("WEEKDAY_ZH")
ZI_HOUR_POLICY_ZH = _d("ZI_HOUR_POLICY_ZH")
ZIWEI_SCOPE_ZH = _d("ZIWEI_SCOPE_ZH")
TIME_ALGO_ZH = _d("TIME_ALGO_ZH")
TOOL_TITLES_ZH = _d("TOOL_TITLES_ZH")
BILINGUAL_BASE_FOR_ZH = _d("BILINGUAL_BASE_FOR_ZH")
BAZI_RELATION_KIND_ZH = _d("BAZI_RELATION_KIND_ZH")
BAZI_LEVEL_ZH = _d("BAZI_LEVEL_ZH")
NOISE_FALSE_KEYS: frozenset[str] = frozenset(cast(list[str], _V["NOISE_FALSE_KEYS"]))


def tr_body(body_id: object) -> str:
    key = str(body_id)
    return BODY_ZH.get(key, key)


def tr_sign(sign: object) -> str:
    key = str(sign)
    return SIGN_ZH.get(key.lower(), key)


def tr_aspect(aspect: object) -> str:
    key = str(aspect)
    return ASPECT_ZH.get(key.lower(), key)


def tr_elem(elem: object) -> str:
    key = str(elem)
    return ELEM_ZH.get(key.lower(), key)


def tr_status(status: object) -> str:
    key = str(status)
    return STATUS_ZH.get(key, key)


def tr_tool(tool_name: str) -> str:
    return TOOL_TITLES_ZH.get(tool_name, tool_name)
