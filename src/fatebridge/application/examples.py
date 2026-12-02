"""Read fictional starter inputs and evidence views for public discovery."""

import json
from collections.abc import Sequence
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import cast

from pydantic import JsonValue
from typing_extensions import TypedDict

from fatebridge.application.tool_spec import EvidenceViews, ToolSpec
from fatebridge.core.public_output import AUDIT_VIEW_NAME, AUDIT_VIEW_PURPOSE


class AgentExamples(TypedDict):
    note: str
    subjects: dict[str, dict[str, JsonValue]]
    tools: dict[str, str | dict[str, JsonValue]]


@lru_cache(maxsize=1)
def _examples() -> AgentExamples:
    path = Path(__file__).resolve().parents[1] / "data/agent_examples.json"
    return cast(AgentExamples, json.loads(path.read_bytes()))


def example_input(spec: ToolSpec) -> dict[str, JsonValue] | None:
    bundle = _examples()
    source = bundle["tools"].get(spec.name)
    if source is None:
        return None
    elif isinstance(source, str):
        source = bundle["subjects"][source]
    inputs = {
        field: deepcopy(value)
        for field, value in source.items()
        if field in spec.request_model.model_fields
    }
    spec.request_model.model_validate(inputs)
    return inputs


def evidence_views(spec: ToolSpec) -> EvidenceViews:
    """Derive published include views from ToolSpec.omit_views plus the universal audit view."""
    views: EvidenceViews = {
        name: {
            "purpose": view.purpose,
            "fields": list(view.paths),
        }
        for name, view in spec.omit_views.items()
    }
    if AUDIT_VIEW_NAME not in views:
        views[AUDIT_VIEW_NAME] = {
            "purpose": AUDIT_VIEW_PURPOSE,
            "fields": [],
        }
    return views


def batch_example_input(
    available_specs: Sequence[ToolSpec] | None = None,
) -> dict[str, JsonValue]:
    """Build a valid BatchRequest example dynamically from packaged agent examples."""
    if available_specs is not None:
        available_names = {spec.name for spec in available_specs}
        canonical_tools = {
            "bazi_overview",
            "bazi_compatibility",
            "qimen",
            "fengshui_minggua",
        }
        if not canonical_tools <= available_names:
            trimmed_calls: list[JsonValue] = []
            for spec in available_specs:
                ex = example_input(spec)
                if ex is None:
                    continue
                trimmed_calls.append(
                    {
                        "id": spec.name,
                        "tool": spec.name,
                        "arguments": cast(JsonValue, ex),
                    }
                )
                if len(trimmed_calls) >= 3:
                    break
            if trimmed_calls:
                return {"calls": trimmed_calls}

    bundle = _examples()
    subjects = bundle["subjects"]
    tools = bundle["tools"]

    raw_p1 = subjects.get("demo") or next(iter(subjects.values()))
    p1_profile: dict[str, JsonValue] = {
        key: deepcopy(value) for key, value in raw_p1.items()
    }
    p2_profile: dict[str, JsonValue] = {}
    compat_source = tools.get("bazi_compatibility")
    if isinstance(compat_source, dict):
        for key, value in compat_source.items():
            if key.startswith("person2_"):
                p2_profile[key.removeprefix("person2_")] = deepcopy(value)
        if (
            isinstance(raw_p1.get("birth_latitude"), (int, float))
            and "birth_latitude" not in p2_profile
        ):
            p2_profile["birth_latitude"] = raw_p1["birth_latitude"]
    if not p2_profile:
        p2_profile = {
            "name": "演示乙",
            "gender": "female",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 30,
            "birth_timezone": "Asia/Shanghai",
            "birth_place": "北京",
            "birth_longitude": 116.4074,
            "birth_latitude": 39.9042,
        }

    calls: list[JsonValue] = [
        {
            "id": "bazi",
            "tool": "bazi_overview",
            "subject": "p1",
            "fields": ["four_pillars", "day_master"],
        },
        {
            "id": "compat",
            "tool": "bazi_compatibility",
            "subjects": ["p1", "p2"],
            "arguments": {"relationship_type": "marriage"},
            "fields": ["natal_contexts", "cross_chart_relations"],
        },
        {
            "id": "qimen",
            "tool": "qimen",
            "include": ["hidden_stems"],
        },
        {
            "id": "minggua",
            "tool": "fengshui_minggua",
            "subject": "p1",
        },
    ]

    analysis_source = next(
        (
            source
            for source in [*subjects.values(), *tools.values()]
            if isinstance(source, dict) and isinstance(source.get("analysis_year"), int)
        ),
        None,
    )
    analysis_year = (
        analysis_source["analysis_year"]
        if analysis_source and isinstance(analysis_source.get("analysis_year"), int)
        else 2026
    )
    analysis_month = (
        analysis_source["analysis_month"]
        if analysis_source and isinstance(analysis_source.get("analysis_month"), int)
        else 4
    )
    analysis_day = (
        analysis_source["analysis_day"]
        if analysis_source and isinstance(analysis_source.get("analysis_day"), int)
        else 6
    )
    analysis_hour = (
        analysis_source["analysis_hour"]
        if analysis_source and isinstance(analysis_source.get("analysis_hour"), int)
        else 9
    )
    analysis_minute = (
        analysis_source["analysis_minute"]
        if analysis_source and isinstance(analysis_source.get("analysis_minute"), int)
        else 30
    )
    analysis_datetime = (
        f"{analysis_year:04d}-{analysis_month:02d}-{analysis_day:02d}"
        f"T{analysis_hour:02d}:{analysis_minute:02d}:00+08:00"
    )
    context_payload: dict[str, JsonValue] = {"analysis_datetime": analysis_datetime}
    if isinstance(raw_p1.get("birth_place"), str):
        context_payload["analysis_place"] = raw_p1["birth_place"]

    return {
        "subjects": {"p1": p1_profile, "p2": p2_profile},
        "context": context_payload,
        "defaults": {"use_true_solar_time": True},
        "calls": calls,
        "as_of": analysis_datetime,
    }
