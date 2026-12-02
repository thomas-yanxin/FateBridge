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


_SUBJECT_PROFILE_FIELDS = frozenset(
    {
        "name",
        "gender",
        "birth_year",
        "birth_month",
        "birth_day",
        "birth_hour",
        "birth_minute",
        "birth_second",
        "birth_date",
        "birth_time",
        "birth_place",
        "birth_longitude",
        "birth_latitude",
        "birth_utc_offset",
        "birth_timezone",
        "birth_time_unknown",
        "use_true_solar_time",
    }
)


def batch_example_input(
    specs: Sequence[ToolSpec] | None = None,
) -> dict[str, JsonValue]:
    """Build a valid BatchRequest example dynamically from packaged agent examples and active specs."""
    bundle = _examples()
    subjects = bundle["subjects"]
    tools = bundle["tools"]

    canonical_tools = {
        "bazi_overview",
        "bazi_compatibility",
        "qimen",
        "fengshui_minggua",
    }
    if specs is not None:
        exposed_names = {spec.name for spec in specs}
        if not canonical_tools <= exposed_names:
            scoped_calls: list[JsonValue] = []
            for idx, spec in enumerate(specs[:4], start=1):
                ex = example_input(spec)
                call_obj: dict[str, JsonValue] = {
                    "id": f"call_{idx}",
                    "tool": spec.name,
                }
                if ex is not None:
                    call_obj["arguments"] = ex
                scoped_calls.append(call_obj)
            if scoped_calls:
                return {"calls": scoped_calls}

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

    showcase_tools = (
        "bazi_overview",
        "bazi_compatibility",
        "qimen",
        "fengshui_minggua",
    )
    spec_names = {s.name for s in specs} if specs else None
    use_showcase = spec_names is None or all(
        name in spec_names for name in showcase_tools
    )

    calls: list[JsonValue]
    chosen_specs: list[ToolSpec]
    batch_subjects: dict[str, JsonValue]
    defaults: dict[str, JsonValue] | None

    if use_showcase:
        chosen_specs = [s for s in (specs or ()) if s.name in showcase_tools]
        calls = [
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
        batch_subjects = {"p1": p1_profile, "p2": p2_profile}
        defaults = {"use_true_solar_time": True}
    else:
        assert specs is not None
        candidates = [s for s in specs if example_input(s) is not None]
        chosen_specs = []
        seen_modes: set[str] = set()
        for spec in candidates:
            if spec.batch_policy.subject_mode not in seen_modes:
                chosen_specs.append(spec)
                seen_modes.add(spec.batch_policy.subject_mode)
                if len(chosen_specs) >= 3:
                    break
        if len(chosen_specs) < 3:
            for spec in candidates:
                if spec not in chosen_specs:
                    chosen_specs.append(spec)
                    if len(chosen_specs) >= 3:
                        break
        calls = []
        batch_subjects = {}
        for idx, spec in enumerate(chosen_specs):
            ex = example_input(spec) or {}
            policy = spec.batch_policy
            call_obj: dict[str, JsonValue] = {
                "id": f"call_{idx + 1}",
                "tool": spec.name,
            }
            if policy.subject_mode == "pair" and len(policy.pair_prefixes) == 2:
                p_a, p_b = policy.pair_prefixes
                prof_a: dict[str, JsonValue] = {}
                prof_b: dict[str, JsonValue] = {}
                extra_args: dict[str, JsonValue] = {}
                for k, v in ex.items():
                    if (
                        k.startswith(p_a)
                        and k.removeprefix(p_a) in _SUBJECT_PROFILE_FIELDS
                    ):
                        prof_a[k.removeprefix(p_a)] = v
                    elif (
                        k.startswith(p_b)
                        and k.removeprefix(p_b) in _SUBJECT_PROFILE_FIELDS
                    ):
                        prof_b[k.removeprefix(p_b)] = v
                    else:
                        extra_args[k] = v
                if "p1" not in batch_subjects:
                    batch_subjects["p1"] = prof_a or p1_profile
                if "p2" not in batch_subjects:
                    batch_subjects["p2"] = prof_b or p2_profile
                call_obj["subjects"] = ["p1", "p2"]
                if extra_args:
                    call_obj["arguments"] = extra_args
            elif policy.subject_mode in {"birth_fields", "minggua"} and any(
                k in ex for k in ("birth_year", "birth_date", "birth_at")
            ):
                if "p1" not in batch_subjects:
                    subj_vals = {
                        k: v for k, v in ex.items() if k in _SUBJECT_PROFILE_FIELDS
                    }
                    batch_subjects["p1"] = subj_vals or p1_profile
                call_obj["subject"] = "p1"
                extra_args = {
                    k: v
                    for k, v in ex.items()
                    if batch_subjects["p1"].get(k) != v  # type: ignore[union-attr]
                }
                if extra_args:
                    call_obj["arguments"] = extra_args
            else:
                if ex:
                    call_obj["arguments"] = ex
            calls.append(call_obj)
        defaults = (
            {"use_true_solar_time": True}
            if any(
                "use_true_solar_time" in s.request_model.model_fields
                for s in chosen_specs
            )
            else None
        )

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

    payload: dict[str, JsonValue] = {
        **({"subjects": batch_subjects} if batch_subjects else {}),
        "context": context_payload,
        **({"defaults": defaults} if defaults is not None else {}),
        "calls": calls,
        "as_of": analysis_datetime,
    }
    return payload
