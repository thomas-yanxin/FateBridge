"""Verify live documentation examples and schema paths against active tool models."""

import json
import re

import pytest

import fatebridge
from fatebridge.application.tool_catalog import all_catalog
from fatebridge.transports.http_runtime import API_KEY_EXEMPT_PATHS
from fatebridge.utils.runtime import (
    get_api_host,
    get_api_key_header_name,
    get_api_port,
    get_log_level,
)
from scripts import check_docs

EXAMPLE_TOOL_MAP = {
    "docs/examples/demo-subject.json": "astrology_chart",
    "docs/examples/fengshui-home.json": "fengshui_assess",
    "docs/examples/fengshui-xuankong.json": "fengshui_flying_stars",
    "docs/examples/liuyao-conditional-demo.json": "liuyao",
}


def test_example_json_files_validate_against_live_request_models() -> None:
    """Every published JSON example maps to a live tool and validates cleanly."""
    root = check_docs.ROOT
    discovered = {
        path.relative_to(root).as_posix()
        for path in (root / "docs" / "examples").rglob("*.json")
    }
    assert discovered == set(EXAMPLE_TOOL_MAP)
    specs = {spec.name: spec for spec in all_catalog()}
    for rel_path, tool_name in sorted(EXAMPLE_TOOL_MAP.items()):
        payload = json.loads((root / rel_path).read_text(encoding="utf-8"))
        specs[tool_name].request_model.model_validate(payload)


def test_docs_contain_valid_runnable_batch_json_examples() -> None:
    """Published agent/API docs contain copy-pasteable batch JSON examples that execute cleanly."""
    from fatebridge.application.batch import BatchRequest, execute_batch

    root = check_docs.ROOT
    always_required = ["README.md", "README.en.md"]
    doc_paths = [root / rel for rel in always_required]
    json_block_re = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)

    docs_with_batch_examples: dict[str, list[dict[str, object]]] = {}
    for path in doc_paths:
        text = path.read_text(encoding="utf-8")
        batch_blocks: list[dict[str, object]] = []
        for match in json_block_re.finditer(text):
            raw = match.group(1).strip()
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict) and isinstance(parsed.get("calls"), list):
                batch_blocks.append(parsed)
        if batch_blocks:
            docs_with_batch_examples[path.relative_to(root).as_posix()] = batch_blocks

    missing = [doc for doc in always_required if doc not in docs_with_batch_examples]
    assert (
        not missing
    ), f"Missing copy-pasteable ```json batch example block in: {missing}"

    specs = {spec.name: spec for spec in all_catalog()}
    for rel_path, blocks in docs_with_batch_examples.items():
        has_arguments_example = False
        for idx, batch_payload in enumerate(blocks):
            req = BatchRequest.model_validate(batch_payload)
            raw_calls = batch_payload.get("calls")
            if isinstance(raw_calls, list) and any(
                isinstance(call, dict)
                and isinstance(call.get("arguments"), dict)
                and bool(call["arguments"])
                for call in raw_calls
            ):
                has_arguments_example = True
            result = execute_batch(specs, req)
            assert (
                result.get("status") == "ok"
            ), f"{rel_path} batch example #{idx} status != 'ok': {result}"
        assert has_arguments_example, (
            f"{rel_path} canonical batch JSON example must include a non-empty "
            '`"arguments"` dict on at least one call'
        )


def test_documented_env_vars_exist_in_runtime_source() -> None:
    """Every env var name documented in SECURITY.md and .env.example must exist in src/fatebridge/."""
    root = check_docs.ROOT
    env_var_re = re.compile(
        r"\b(?:FATEBRIDGE_[A-Z0-9_]+|API_[A-Z0-9_]+|ALLOWED_ORIGINS)\b"
    )
    src_text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in sorted((root / "src" / "fatebridge").rglob("*.py"))
    )
    unknown: dict[str, list[str]] = {}
    for rel_path in ("SECURITY.md", ".env.example"):
        doc_vars = sorted(
            set(env_var_re.findall((root / rel_path).read_text(encoding="utf-8")))
        )
        missing = [name for name in doc_vars if name not in src_text]
        if missing:
            unknown[rel_path] = missing
    assert not unknown, f"Documented env vars not found in src/fatebridge/: {unknown}"


def test_documented_versions_match_package_version() -> None:
    """Published version markers in READMEs, SECURITY.md, and CHANGELOG.md match __version__."""
    root = check_docs.ROOT
    ver = fatebridge.__version__
    for rel_path in ("README.md", "README.en.md"):
        text = (root / rel_path).read_text(encoding="utf-8")
        assert (
            f"FateBridge **{ver}**" in text
        ), f"{rel_path}: missing FateBridge **{ver}**"
        assert (
            text.count(f"fatebridge=={ver}") >= 2
        ), f"{rel_path}: expected at least two fatebridge=={ver} install pins"
    sec_text = (root / "SECURITY.md").read_text(encoding="utf-8")
    assert f"(`{ver}`)" in sec_text, f"SECURITY.md: missing latest release (`{ver}`)"
    assert (
        f"| `{ver}` | Yes |" in sec_text
    ), f"SECURITY.md: missing supported version row | `{ver}` | Yes |"
    changelog_text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    headings = re.findall(r"^## \[([^\]]+)\]", changelog_text, flags=re.MULTILINE)
    released = [h for h in headings if h.lower() != "unreleased"]
    assert (
        released and released[0] == ver
    ), f"CHANGELOG.md: first released heading {released[:1]} != {ver}"


def test_readme_live_examples_and_excerpts_match_runtime() -> None:
    """Published README examples and embedded JSON excerpts match live fatebridge.run output."""
    root = check_docs.ROOT
    json_block_re = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)

    zodiac = fatebridge.run(
        "chinese_zodiac",
        {"birth_date": "2024-02-06", "birth_timezone": "Asia/Shanghai"},
        fields=["lichun.zodiac_zh", "lunar_new_year.zodiac_zh", "boundary_conflict"],
        format="json",
    )
    assert zodiac["lichun"]["zodiac_zh"] == "龙"
    assert zodiac["lunar_new_year"]["zodiac_zh"] == "兔"
    assert zodiac["boundary_conflict"] is True

    sky = fatebridge.run(
        "sky_calendar",
        {
            "start_date": "2026-03-02",
            "end_date": "2026-03-04",
            "event_types": ["lunation"],
        },
        fields=["events"],
        format="json",
    )
    assert any(
        ev.get("phase") == "full_moon"
        and str(ev.get("at_utc", "")).startswith("2026-03-03")
        for ev in sky["events"]
    )

    dst_live = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1986,
            "birth_month": 5,
            "birth_day": 4,
            "birth_hour": 23,
            "birth_minute": 30,
            "gender": "male",
            "birth_place": "乌鲁木齐",
            "birth_timezone": "Asia/Shanghai",
        },
        fields=[
            "status",
            "four_pillars",
            "time_algorithm",
            "person_info.time_adjustment",
        ],
        format="json",
    )
    unknown_live = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_time_unknown": True,
            "gender": "male",
            "birth_place": "北京",
            "birth_timezone": "Asia/Shanghai",
        },
        fields=["status", "four_pillars"],
        format="json",
    )
    sdk_live = fatebridge.run(
        "bazi_birth_chart",
        {
            "birth_year": 1990,
            "birth_month": 5,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "gender": "male",
            "birth_place": "北京",
            "birth_timezone": "Asia/Shanghai",
        },
        fields=["day_master.stem", "day_master.element", "day_master.polarity"],
        format="json",
    )
    assert sdk_live["day_master"] == {
        "stem": "庚",
        "element": "metal",
        "polarity": "yang",
    }

    for rel_path in ("README.md", "README.en.md"):
        text = (root / rel_path).read_text(encoding="utf-8")
        blocks = [json.loads(m.group(1)) for m in json_block_re.finditer(text)]
        dst_doc = next(
            (b for b in blocks if isinstance(b, dict) and b.get("time_algorithm")),
            None,
        )
        assert dst_doc is not None, f"{rel_path}: missing DST JSON excerpt"
        assert dst_doc["status"] == dst_live["status"]
        assert dst_doc["time_algorithm"] == dst_live["time_algorithm"]
        assert dst_doc["four_pillars"] == dst_live["four_pillars"]
        live_adj = dst_live["person_info"]["time_adjustment"]
        for key, value in dst_doc["person_info"]["time_adjustment"].items():
            assert live_adj[key] == value, f"{rel_path}: time_adjustment.{key} mismatch"

        unk_doc = next(
            (b for b in blocks if isinstance(b, dict) and b.get("status") == "partial"),
            None,
        )
        assert unk_doc is not None, f"{rel_path}: missing unknown-time JSON excerpt"
        assert unk_doc["status"] == unknown_live["status"]
        assert unk_doc["four_pillars"] == unknown_live["four_pillars"]
        assert (
            unk_doc["run_metadata"]["clock_timezones"]
            == unknown_live["run_metadata"]["clock_timezones"]
        )
        assert set(unk_doc["run_metadata"]["unavailable_fields"]) == set(
            unknown_live["run_metadata"]["unavailable_fields"]
        )
        assert (
            unk_doc["run_metadata"]["next_tools"]
            == unknown_live["run_metadata"]["next_tools"]
        )


def test_security_policy_and_env_defaults_match_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SECURITY.md exempt paths/defaults and .env.example defaults match runtime code."""
    root = check_docs.ROOT
    for env_key in (
        "FATEBRIDGE_API_HOST",
        "FATEBRIDGE_API_PORT",
        "FATEBRIDGE_API_KEY_HEADER_NAME",
        "FATEBRIDGE_LOG_LEVEL",
    ):
        monkeypatch.delenv(env_key, raising=False)

    expected_host = get_api_host()
    expected_port = get_api_port()
    expected_header = get_api_key_header_name()
    expected_log_level = get_log_level()

    sec_text = (root / "SECURITY.md").read_text(encoding="utf-8")
    exempt_match = re.search(
        r"((?:`/[a-z.]+`(?:,\s+and\s+|,\s*|\s+and\s+))+)`OPTIONS` are exempt",
        sec_text,
    )
    assert exempt_match is not None, "SECURITY.md: exempt paths sentence not found"
    doc_exempt = set(re.findall(r"`(/[a-z.]+)`", exempt_match.group(1)))
    assert doc_exempt == set(API_KEY_EXEMPT_PATHS), (
        f"SECURITY.md exempt paths {sorted(doc_exempt)} != "
        f"runtime {sorted(API_KEY_EXEMPT_PATHS)}"
    )
    assert (
        f"`{expected_host}:{expected_port}`" in sec_text
    ), f"SECURITY.md: missing default bind `{expected_host}:{expected_port}`"
    assert (
        f"(default `{expected_header}`)" in sec_text
    ), f"SECURITY.md: missing default header `{expected_header}`"

    env_defaults: dict[str, str] = {}
    for raw in (root / ".env.example").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        env_defaults[key.strip()] = value.strip()
    assert env_defaults["FATEBRIDGE_API_HOST"] == expected_host
    assert env_defaults["FATEBRIDGE_API_PORT"] == str(expected_port)
    assert env_defaults["FATEBRIDGE_LOG_LEVEL"] == expected_log_level
    assert env_defaults["FATEBRIDGE_API_KEY_HEADER_NAME"] == expected_header


def test_no_unproven_root_agent_instruction_files() -> None:
    """Prevent reintroducing root agent prose pruned by blinded ablation."""
    root = check_docs.ROOT
    present = [name for name in ("AGENTS.md", "CLAUDE.md") if (root / name).exists()]
    assert not present, f"Unexpected root agent instruction files: {present}"
