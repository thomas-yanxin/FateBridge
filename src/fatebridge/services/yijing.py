"""Yijing / Hexagram lookup, TongSheFa, and Six-Yao divination services."""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Literal

from fatebridge.core.divination import lookup_gua
from fatebridge.core.liuyao.sixyao import build_sixyao_result
from fatebridge.core.meihua.tongshefa import build_tongshefa_result
from fatebridge.core.requests.base import LIUQIN_TO_ZH, TRIGRAM_TO_ZH
from fatebridge.utils.errors import ParameterError, calculation_guard

_TRIGRAM_ZH_BY_SLUG: dict[str, str] = {str(k): v for k, v in TRIGRAM_TO_ZH.items()}
_LIUQIN_ZH_BY_SLUG: dict[str, str] = {str(k): v for k, v in LIUQIN_TO_ZH.items()}
_ZH_TO_LIUQIN: dict[str, str] = {zh: en for en, zh in LIUQIN_TO_ZH.items()}


@calculation_guard("卦象查询")
def calculate_gua_lookup(
    *,
    queries: list[str],
    lookup_mode: Literal["auto", "hexagram", "trigram"] = "auto",
) -> dict[str, Any]:
    """卦象查询工具 - 支持六十四卦与八卦的批量离线义理查询。"""
    cleaned = [item.strip() for item in (queries or []) if item and item.strip()]
    if not cleaned:
        raise ParameterError(
            "queries 至少需要提供一个非空卦名或卦码。",
            [
                {
                    "path": "queries",
                    "code": "min_length",
                    "constraints": {"min_length": 1},
                }
            ],
        )

    results = [lookup_gua(q, lookup_mode=lookup_mode) for q in cleaned]
    return {
        "analysis_type": "卦象查询",
        "lookup_mode": lookup_mode,
        "queries": cleaned,
        "results": results,
    }


@calculation_guard("统摄法分析")
def calculate_tongshefa_analysis(
    *,
    taiyin: str | None = None,
    taiyang: str | None = None,
    shaoyang: str | None = None,
    shaoyin: str | None = None,
) -> dict[str, Any]:
    """Calculate the four-trigram TongSheFa comparison."""
    zh_trigrams: dict[str, str] = {}
    en_trigrams: dict[str, str] = {}
    for field, val in (
        ("taiyin", taiyin),
        ("taiyang", taiyang),
        ("shaoyang", shaoyang),
        ("shaoyin", shaoyin),
    ):
        if val is None or val not in _TRIGRAM_ZH_BY_SLUG:
            raise ParameterError(
                f"{field}必须为 {', '.join(_TRIGRAM_ZH_BY_SLUG)}",
                [
                    {
                        "path": field,
                        "code": "enum",
                        "constraints": {"allowed": list(_TRIGRAM_ZH_BY_SLUG)},
                    }
                ],
            )
        en_trigrams[field] = val
        zh_trigrams[field] = _TRIGRAM_ZH_BY_SLUG[val]
    result = dict(
        build_tongshefa_result(
            taiyin=zh_trigrams["taiyin"],
            taiyang=zh_trigrams["taiyang"],
            shaoyang=zh_trigrams["shaoyang"],
            shaoyin=zh_trigrams["shaoyin"],
        )
    )
    result["analysis_context"] = en_trigrams
    return result


@calculation_guard("六爻分析")
def calculate_sixyao_analysis(
    *,
    analysis_year: int,
    analysis_month: int,
    analysis_day: int,
    analysis_hour: int,
    analysis_minute: int = 0,
    analysis_second: int = 0,
    analysis_timezone: str | None = None,
    analysis_utc_offset: str | None = None,
    analysis_latitude: float | str | None = None,
    analysis_longitude: float | str | None = None,
    question: str | None = None,
    gua_code: str | None = None,
    changed_code: str | None = None,
    lines: list[dict[str, Any]] | None = None,
    method: Literal["auto", "coin", "time"] = "auto",
    coins: list[int] | None = None,
    seed: int | None = None,
    focus_line: int | None = None,
    focus_kinship: str | None = None,
    focus_kind: str | None = None,
    timing_days: int = 0,
) -> dict[str, Any]:
    """六爻 / 易卦分析工具。"""
    focus_kinship_zh: str | None = None
    if focus_kinship is not None:
        if focus_kinship not in _LIUQIN_ZH_BY_SLUG:
            raise ParameterError(
                "focus_kinship 必须为 parent、sibling、offspring、wealth 或 official_ghost",
                [
                    {
                        "path": "focus_kinship",
                        "code": "invalid_focus_kinship",
                        "constraints": {"allowed": list(_LIUQIN_ZH_BY_SLUG)},
                    }
                ],
            )
        focus_kinship_zh = _LIUQIN_ZH_BY_SLUG[focus_kinship]
    try:
        result = build_sixyao_result(
            analysis_year=analysis_year,
            analysis_month=analysis_month,
            analysis_day=analysis_day,
            analysis_hour=analysis_hour,
            analysis_minute=analysis_minute,
            analysis_second=analysis_second,
            analysis_timezone=analysis_timezone,
            analysis_utc_offset=analysis_utc_offset,
            analysis_latitude=analysis_latitude,
            analysis_longitude=analysis_longitude,
            question=question,
            gua_code=gua_code,
            changed_code=changed_code,
            lines=lines,
            method=method,
            coins=coins,
            seed=seed,
            focus_line=focus_line,
            focus_kinship=focus_kinship_zh,
            focus_kind=focus_kind,
            timing_days=timing_days,
        )
    except ParameterError as exc:
        remapped_issues = []
        for issue in exc.issues:
            copied = deepcopy(issue)
            constraints = copied.get("constraints")
            if (
                copied.get("code") == "focus_kinship_mismatch"
                and isinstance(constraints, dict)
                and isinstance(constraints.get("expected"), str)
            ):
                constraints["expected"] = _ZH_TO_LIUQIN.get(
                    constraints["expected"], constraints["expected"]
                )
            remapped_issues.append(copied)
        raise ParameterError(
            str(exc), remapped_issues, status_code=exc.status_code
        ) from exc
    ctx_kinship = result.get("analysis_context", {}).get("focus_kinship")
    if isinstance(ctx_kinship, str):
        result["analysis_context"]["focus_kinship"] = _ZH_TO_LIUQIN.get(
            ctx_kinship, ctx_kinship
        )
    focus_block = result.get("liuyao_evidence", {}).get("focus")
    if isinstance(focus_block, dict):
        req_kinship = focus_block.get("requested_kinship")
        if isinstance(req_kinship, str):
            focus_block["requested_kinship"] = _ZH_TO_LIUQIN.get(
                req_kinship, req_kinship
            )
    return result
