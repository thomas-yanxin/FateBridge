"""REST, native MCP, and CLI parity + compact view checks."""

import asyncio
import json
import re

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import fatebridge
import fatebridge.api as api
from fatebridge.application.examples import (
    evidence_views,
    example_input,
)
from fatebridge.cli import run
from fatebridge.core.ziwei.tables import FLOWING_STAR_ZH_TO_EN
from fatebridge.mcp_server import create_mcp_app
from fatebridge.services.tool_catalog import all_catalog, get_spec
from tests.support.transports import call_calculation

BIRTH = dict(
    birth_year=1992,
    birth_month=8,
    birth_day=15,
    birth_hour=14,
    birth_minute=30,
    gender="male",
    birth_timezone="Asia/Shanghai",
    use_true_solar_time=False,
)
TARGET = dict(
    analysis_year=2027,
    analysis_month=6,
    analysis_day=15,
    analysis_hour=12,
    analysis_minute=37,
    analysis_timezone="UTC",
)


@pytest.mark.parametrize("profile", ["iztro_2_5_8", "quanshu_v2_excerpt"])
@pytest.mark.parametrize(
    "tool_name,payload_key,inputs,fields",
    [
        (
            "ziwei_birth_chart",
            "ziwei_birth",
            BIRTH,
            [
                "analysis_context",
                "year_stem",
                "laiyin_gong",
                "zidou_branch",
                "flying_sihua",
                "chart_masters",
                "calendar_cycles",
                "palaces",
            ],
        ),
        (
            "ziwei_timing",
            "ziwei_horoscope",
            {**BIRTH, **TARGET},
            [
                "analysis_context",
                "birth_context",
                "ruleset",
                "doujun_branch",
                "scopes",
            ],
        ),
        (
            "ziwei_rules",
            "focused_rules",
            {"year_stem": "壬"},
            ["rule_catalogue", "focused_rules"],
        ),
    ],
)
def test_profiles_and_evidence_match_all_public_surfaces(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    profile: str,
    tool_name: str,
    payload_key: str,
    inputs,
    fields,
) -> None:
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    spec = next(entry for entry in all_catalog() if entry.name == tool_name)
    inputs = {**inputs, "rule_profile": profile}
    options = dict(
        as_of="2026-10-22T12:00:00+08:00",
        fields=fields,
    )
    rest = TestClient(api.app).post(
        spec.rest_path,
        json=inputs,
        params=[
            ("as_of", options["as_of"]),
            *[("fields", f) for f in fields],
        ],
    )

    async def call():
        async with Client(create_mcp_app(families="metaphysics")) as client:
            return await call_calculation(
                client, spec.name, {**inputs, **options}, raise_on_error=False
            )

    native = asyncio.run(call())
    args = [spec.name]
    for name, value in inputs.items():
        args.extend(["--" + name.replace("_", "-"), str(value)])
    args.extend(
        [
            "--as-of",
            options["as_of"],
            "--fields",
            *fields,
        ]
    )
    capsys.readouterr()
    code = run(args)
    cli = json.loads(capsys.readouterr().out)
    assert rest.status_code == 200, rest.text
    assert not native.is_error, native.content
    assert code == 0, cli
    bodies = [
        {k: v for k, v in payload.items() if k != "run_metadata"}
        for payload in (rest.json(), native.structured_content, cli)
    ]
    assert bodies[0] == bodies[1] == bodies[2]
    result = bodies[0]
    if payload_key == "ziwei_horoscope":
        assert result["analysis_context"]["timezone"] == "UTC"
        assert result["analysis_context"]["analysis_datetime"] == "2027-06-15 12:37:00"
        horoscope = result
        assert horoscope["ruleset"]["id"] == profile
        assert horoscope["doujun_branch"]
        annual = horoscope["scopes"]["yearly"]
        assert len(annual["palace_map"]) == 12
        expected_zh = {
            "禄存",
            "擎羊",
            "陀罗",
            "天魁",
            "天钺",
            "文昌",
            "文曲",
            "天马",
            "红鸾",
            "天喜",
            "年解",
        }
        if profile == "quanshu_v2_excerpt":
            expected_zh |= {"天德", "月德", "丧门", "吊客", "白虎", "官府"}
        expected = {FLOWING_STAR_ZH_TO_EN[s] for s in expected_zh}
        assert set(annual["flowing_stars"].keys()) == expected
        link = next(x for x in annual["mutagen_natal_links"] if x["star"] == "天机")
        assert link["natal_palace_name"] == "官禄宫"
        assert link["scope_palace_name"] == "夫妻宫"
    elif payload_key == "ziwei_birth":
        birth = result
        assert birth["laiyin_gong"]["ganzhi"][0] == birth["year_stem"]
        assert birth["zidou_branch"]
        assert len(birth["flying_sihua"]["matrix"]) == 12
        assert birth["chart_masters"]["life"]["selection_basis"] == "ming_palace_branch"
        assert birth["calendar_cycles"]["status"] == "computed"
        assert all(p["changsheng12"] and p["boshi12"] for p in birth["palaces"])
    else:
        assert result["focused_rules"]["sihua"]["ke"] == (
            "左辅" if profile == "iztro_2_5_8" else "天府"
        )


def _assert_subset(subset: object, superset: object) -> None:
    if isinstance(subset, dict):
        assert isinstance(superset, dict)
        for key, value in subset.items():
            assert key in superset
            _assert_subset(value, superset[key])
    elif isinstance(subset, list):
        assert isinstance(superset, list)
        assert len(subset) == len(superset)
        for sub_item, super_item in zip(subset, superset, strict=True):
            _assert_subset(sub_item, super_item)
    else:
        assert subset == superset


def test_default_horoscope_and_birth_include_essential_fields_within_budget(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    api._reset_runtime_state_for_tests()
    monkeypatch.setattr(
        api,
        "API_KEY_AUTHENTICATOR",
        api.ApiKeyAuthenticator(header_name="X-API-Key", api_keys={}),
    )
    client = TestClient(api.app)
    by_name = {entry.name: entry for entry in all_catalog()}

    birth_resp = client.post("/api/ziwei/birth-chart", json=BIRTH)
    assert birth_resp.status_code == 200
    assert len(birth_resp.content) <= 10240
    birth_json = birth_resp.json()
    assert list(birth_json["run_metadata"]["omitted_views"]) == [
        *by_name["ziwei_birth_chart"].omit_views.keys(),
        "audit",
    ]
    assert "omitted_fields" not in birth_json["run_metadata"]
    birth_body = birth_json
    assert len(birth_body["reading_view"]["palaces"]) == 12
    assert birth_body["sihua"]

    birth_full = client.post(
        "/api/ziwei/birth-chart", json=BIRTH, params=[("include", "*")]
    )
    assert birth_full.status_code == 200
    assert "omitted_views" not in birth_full.json()["run_metadata"]
    assert "omitted_fields" not in birth_full.json()["run_metadata"]
    _assert_subset(
        {k: v for k, v in birth_json.items() if k != "run_metadata"},
        {k: v for k, v in birth_full.json().items() if k != "run_metadata"},
    )

    timing_resp = client.post("/api/ziwei/timing", json={**BIRTH, **TARGET})
    assert timing_resp.status_code == 200
    assert len(timing_resp.content) <= 10240
    timing_json = timing_resp.json()
    assert "birth_context" not in timing_json
    omitted_views = timing_json["run_metadata"]["omitted_views"]
    assert "palace_map" in omitted_views
    assert "flowing_stars" in omitted_views
    assert "mutagen_links" in omitted_views
    timing_body = timing_json
    assert "ruleset" not in timing_body
    for scope in timing_body["scopes"].values():
        if scope.get("status") not in {"not_started", "unavailable"}:
            assert scope["natal_palace_name"]
            assert scope["palace_ganzhi"]
            assert "palace_map" not in scope

    timing_pmap = client.post(
        "/api/ziwei/timing",
        json={**BIRTH, **TARGET},
        params=[("include", "palace_map")],
    )
    assert timing_pmap.status_code == 200
    pmap_json = timing_pmap.json()
    assert "scopes.*.palace_map" not in pmap_json["run_metadata"]["omitted_fields"]
    for scope in pmap_json["scopes"].values():
        if scope.get("status") not in {"not_started", "unavailable"}:
            assert len(scope["palace_map"]) == 12
    timing_views = evidence_views(by_name["ziwei_timing"])
    assert timing_views is not None and "palace_map" in timing_views
    assert timing_views["palace_map"]["fields"] == [
        "scopes.*.palace_map",
        "childhood_limit.palace_map",
    ]

    timing_full = client.post(
        "/api/ziwei/timing", json={**BIRTH, **TARGET}, params=[("include", "*")]
    )
    assert timing_full.status_code == 200
    assert "omitted_fields" not in timing_full.json()["run_metadata"]
    _assert_subset(
        {k: v for k, v in timing_json.items() if k != "run_metadata"},
        {k: v for k, v in timing_full.json().items() if k != "run_metadata"},
    )

    timing_stars = client.post(
        "/api/ziwei/timing",
        json={**BIRTH, **TARGET},
        params=[("include", "scopes.*.flowing_stars")],
    )
    assert timing_stars.status_code == 200
    assert len(timing_stars.content) <= 10240
    stars_json = timing_stars.json()
    assert "scopes.*.flowing_stars" not in stars_json["run_metadata"]["omitted_fields"]
    for scope in stars_json["scopes"].values():
        if scope.get("status") not in {"not_started", "unavailable"}:
            if scope["scope"] != "minor_limit":
                assert scope["flowing_stars"]

    get_spec("ziwei_birth_chart").output_model.model_validate(birth_json)
    get_spec("ziwei_birth_chart").output_model.model_validate(birth_full.json())
    get_spec("ziwei_timing").output_model.model_validate(timing_json)
    get_spec("ziwei_timing").output_model.model_validate(timing_full.json())

    rules_resp = client.post("/api/ziwei/rules", json={"year_stem": "壬"})
    assert rules_resp.status_code == 200
    assert len(rules_resp.content) <= 10240
    rules_json = rules_resp.json()
    assert list(rules_json["run_metadata"]["omitted_views"]) == [
        "named_patterns",
        "audit",
    ]
    assert "omitted_fields" not in rules_json["run_metadata"]
    rules_full = client.post(
        "/api/ziwei/rules", json={"year_stem": "壬"}, params=[("include", "*")]
    )
    assert rules_full.status_code == 200
    assert "omitted_fields" not in rules_full.json()["run_metadata"]
    _assert_subset(
        {k: v for k, v in rules_json.items() if k != "run_metadata"},
        {k: v for k, v in rules_full.json().items() if k != "run_metadata"},
    )
    get_spec("ziwei_rules").output_model.model_validate(rules_json)
    get_spec("ziwei_rules").output_model.model_validate(rules_full.json())


@pytest.mark.parametrize(
    "payload,error_fragment",
    [
        (
            {
                **BIRTH,
                **TARGET,
                "analysis_year": 1992,
                "analysis_month": 8,
                "analysis_day": 15,
                "analysis_hour": 1,
            },
            "早于出生",
        ),
        (
            {
                **BIRTH,
                **TARGET,
                "analysis_year": 2026,
                "analysis_month": 3,
                "analysis_day": 8,
                "analysis_hour": 2,
                "analysis_timezone": "America/New_York",
            },
            "nonexistent local time",
        ),
    ],
)
def test_input_rejections_remain_native_mcp_errors(
    payload: dict[str, str | int], error_fragment: str
) -> None:
    async def call():
        async with Client(create_mcp_app(families="metaphysics")) as client:
            return await call_calculation(
                client, "ziwei_timing", payload, raise_on_error=False
            )

    result = asyncio.run(call())
    assert result.is_error
    assert result.structured_content is not None
    assert result.structured_content["error_code"] == "validation_error"
    assert error_fragment in result.structured_content["error"]


def test_unknown_gender_only_withholds_direction_dependent_mcp_scopes() -> None:
    async def check_scopes() -> None:
        async with Client(create_mcp_app(families="metaphysics")) as client:
            result = await call_calculation(
                client,
                "ziwei_timing",
                {
                    **BIRTH,
                    **TARGET,
                    "gender": "unknown",
                    "fields": ["scopes"],
                },
            )
            assert not result.is_error
            scopes = result.structured_content["scopes"]
            for scope_name in ("decadal", "minor_limit"):
                assert scopes[scope_name]["status"] == "unavailable"
                assert scopes[scope_name]["unavailable_reason"] == (
                    "gender_required_for_direction"
                )
                assert scopes[scope_name]["palace_map"] == {}
                assert scopes[scope_name]["mutagen"] == {}
            for scope_name in ("yearly", "monthly", "daily", "hourly"):
                assert len(scopes[scope_name]["palace_map"]) == 12
                assert len(scopes[scope_name]["mutagen_natal_links"]) == 4

    asyncio.run(check_scopes())


@pytest.mark.parametrize("profile", ["iztro_2_5_8", "quanshu_v2_excerpt"])
def test_published_natal_reading_fits_default_mcp_budget_without_losing_stars(
    profile: str,
) -> None:
    spec = next(s for s in all_catalog() if s.name == "ziwei_birth_chart")

    async def call():
        async with Client(create_mcp_app(families="metaphysics")) as client:
            result = await call_calculation(
                client,
                "ziwei_birth_chart",
                {
                    **example_input(spec),
                    "rule_profile": profile,
                    "as_of": "2026-10-15T12:00:00+08:00",
                    "fields": ["reading_view", "ming_gong", "shen_gong", "sihua"],
                },
            )
            assert not result.is_error
            payload = result.structured_content
            assert payload is not None and "result_delivery" not in payload
            reading = payload["reading_view"]
            assert len(reading["palaces"]) == 12
            assert all("stars" not in p for p in reading["palaces"])
            assert sum(len(p["stars_detail"]) for p in reading["palaces"]) == (
                67 if profile == "quanshu_v2_excerpt" else 66
            )
            assert all(
                isinstance(s["name"], str)
                for p in reading["palaces"]
                for s in p["stars_detail"]
            )
            assert reading["distinct_star_count"] == 66
            assert (
                sum(
                    "mutagen" in star
                    for p in reading["palaces"]
                    for star in p["stars_detail"]
                )
                == 4
            )
            assert reading["null_star_fields_omitted"] == ["brightness", "mutagen"]
            assert all(
                len(p["sanfang_sizheng_branches"]) == 4 for p in reading["palaces"]
            )

    asyncio.run(call())


def test_ziwei_overhaul_contracts_windows_scopes_and_budgets() -> None:
    chinese_re = re.compile(r"[\u4e00-\u9fff]")
    camel_re = re.compile(r"[a-z][A-Z]")

    def bad_keys(node: object, path: str = "") -> list[str]:
        found: list[str] = []
        if isinstance(node, dict):
            for k, v in node.items():
                p = f"{path}.{k}" if path else str(k)
                if chinese_re.search(str(k)) or camel_re.search(str(k)):
                    found.append(p)
                found.extend(bad_keys(v, p))
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                found.extend(bad_keys(item, f"{path}[{idx}]"))
        return found

    # 1. Scope filter + TimeWindowMixin filtering + byte budget
    win = fatebridge.run(
        "ziwei_timing",
        **BIRTH,
        **TARGET,
        scopes=["decadal", "yearly"],
        include=["decadal_list"],
        window_start="2027-01-01",
        window_end="2027-06-30",
    )
    assert (
        len(json.dumps(win, separators=(",", ":"), ensure_ascii=False).encode())
        <= 10240
    )
    zh = win
    assert list(zh["scopes"].keys()) == ["decadal", "yearly"]
    assert [(row["lunar_year"], row["nominal_age"]) for row in zh["yearly_list"]] == [
        (2026, 35),
        (2026, 36),
        (2027, 36),
    ]
    assert [(row["lunar_year"], row["lunar_month"]) for row in zh["monthly_list"]] == [
        (2026, 11),
        (2026, 12),
        (2027, 1),
        (2027, 2),
        (2027, 3),
        (2027, 4),
        (2027, 5),
    ]
    assert len(zh["decadal_list"]) == 1
    assert zh["childhood_limit"] == {
        "status": "not_active",
        "nominal_age": zh["nominal_age"],
        "first_daxian_age": 3,
    }
    for row in [*zh["decadal_list"], *zh["yearly_list"], *zh["monthly_list"]]:
        assert {"palace_name", "palace_branch", "palace_ganzhi"}.issubset(row.keys())

    # 2. Infant pre-decade palace_map omitted by default, {} when included, and unwindowed infant <= 10240 B
    infant = fatebridge.run(
        "ziwei_timing",
        **{**BIRTH, "gender": "unknown"},
        analysis_year=1992,
        analysis_month=10,
        analysis_day=1,
        analysis_hour=12,
        include=["yearly_list"],
    )
    inf_h = infant
    assert "palace_map" not in inf_h["scopes"]["decadal"]
    assert inf_h["scopes"]["decadal"]["mutagen"] == {}
    assert all("xiaoxian_branch" not in row for row in inf_h["yearly_list"])
    infant_pmap = fatebridge.run(
        "ziwei_timing",
        **{**BIRTH, "gender": "unknown"},
        analysis_year=1992,
        analysis_month=10,
        analysis_day=1,
        analysis_hour=12,
        include=["palace_map"],
    )
    assert infant_pmap["scopes"]["decadal"]["palace_map"] == {}

    infant_2024 = fatebridge.run(
        "ziwei_timing",
        birth_year=2024,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        gender="male",
        birth_timezone="Asia/Shanghai",
        analysis_year=2026,
        include=["yearly_list", "monthly_list"],
    )
    assert (
        len(json.dumps(infant_2024, separators=(",", ":"), ensure_ascii=False).encode())
        <= 10240
    )
    assert "palace_map" in infant_2024["run_metadata"]["omitted_views"]

    # 3. Zero Chinese / camelCase keys across include=['*'] on all 3 ZiWei tools + brightness sources
    for tool_name, kwargs in [
        (
            "ziwei_birth_chart",
            {**BIRTH, "brightness_source": "ziwei_doushu_qs", "include": ["*"]},
        ),
        ("ziwei_birth_chart", {**BIRTH, "gender": "unknown", "include": ["*"]}),
        (
            "ziwei_timing",
            {**BIRTH, **TARGET, "rule_profile": "quanshu_v2_excerpt", "include": ["*"]},
        ),
        ("ziwei_rules", {"year_stem": "geng", "include": ["*"]}),
        ("ziwei_rules", {"include": ["*"]}),
    ]:
        full = fatebridge.run(tool_name, **kwargs)
        assert bad_keys(full) == []
    assert fatebridge.run("ziwei_rules")["focused_rules"] == {}
    assert (
        fatebridge.run("ziwei_rules", year_stem="geng")["focused_rules"]["year_stem"]
        == "庚"
    )
    birth_full = fatebridge.run("ziwei_birth_chart", **BIRTH, include=["*"])
    assert "palace_sihua_relations" not in birth_full
    assert "unmatched_ids" not in birth_full["named_patterns"]
    ev0 = birth_full["palaces"][0]["structural_evidence"]
    assert len(ev0["adjacent_branches"]) == 2
    assert ev0["anhe_branch"] in set("子丑寅卯辰巳午未申酉戌亥")

    # 4. Chinese scope enum rejected with 422
    bad_scope = fatebridge.run("ziwei_timing", **BIRTH, **TARGET, scopes=["大限"])
    assert bad_scope.get("error_code") == "validation_error"


def test_ziwei_timing_lunar_window_cases_a_and_b() -> None:
    adult_base = dict(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=14,
        birth_minute=30,
        gender="female",
        birth_timezone="Asia/Shanghai",
    )

    # Case A: analysis_year=2026 without month/day + May 2026 window resolves lunar year 2026 months 3 & 4
    case_a = fatebridge.run(
        "ziwei_timing",
        **adult_base,
        analysis_year=2026,
        window_start="2026-05-01",
        window_end="2026-05-31",
    )
    assert [
        (row["lunar_year"], row["lunar_month"]) for row in case_a["monthly_list"]
    ] == [(2026, 3), (2026, 4)]

    # Case B: explicit 2026-05-15 with pre-CNY 2026-01-01..2026-02-15 window (lunar year 2025)
    case_b = fatebridge.run(
        "ziwei_timing",
        **adult_base,
        analysis_year=2026,
        analysis_month=5,
        analysis_day=15,
        window_start="2026-01-01",
        window_end="2026-02-15",
    )
    assert [
        (row["lunar_year"], row["nominal_age"]) for row in case_b["yearly_list"]
    ] == [(2025, 36)]
    assert [
        (row["lunar_year"], row["lunar_month"]) for row in case_b["monthly_list"]
    ] == [(2025, 11), (2025, 12)]

    # Pre-CNY target date 2026-01-15 (lunar 2025) with 2026-01-01..2026-03-01 window returns 2025 months 11 & 12 plus 2026 month 1
    pre_cny = fatebridge.run(
        "ziwei_timing",
        **adult_base,
        analysis_year=2026,
        analysis_month=1,
        analysis_day=15,
        window_start="2026-01-01",
        window_end="2026-03-01",
    )
    assert [
        (row["lunar_year"], row["lunar_month"]) for row in pre_cny["monthly_list"]
    ] == [(2025, 11), (2025, 12), (2026, 1)]

    # Decadal window strictly before 2025 CNY (2025-01-29) matches 2015..2024, not 2025..2034
    decadal = fatebridge.run(
        "ziwei_timing",
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=10,
        gender="male",
        birth_timezone="Asia/Shanghai",
        analysis_year=2026,
        analysis_month=5,
        analysis_day=15,
        include=["decadal_list"],
        window_start="2025-01-01",
        window_end="2025-01-28",
    )
    assert [
        (row["start_year"], row["end_year"]) for row in decadal["decadal_list"]
    ] == [(2015, 2024)]


def test_ziwei_timing_horizon_lists_controlled_by_omit_views_and_window_span() -> None:
    # 1. Non-windowed default omits all three list views; include/fields restore them losslessly
    default_out = fatebridge.run("ziwei_timing", **BIRTH, **TARGET)
    omitted_views = default_out["run_metadata"]["omitted_views"]
    for view in ("yearly_list", "monthly_list", "decadal_list"):
        assert view not in default_out
        assert view in omitted_views

    projected = fatebridge.run(
        "ziwei_timing",
        **BIRTH,
        **TARGET,
        fields=["decadal_list", "yearly_list", "monthly_list"],
    )
    assert len(projected["decadal_list"]) == 12
    assert len(projected["yearly_list"]) == 10
    assert len(projected["monthly_list"]) == 12

    # 2. Short window (<= 60 months) auto-unomits yearly_list & monthly_list, omits decadal_list
    short_win = fatebridge.run(
        "ziwei_timing",
        **BIRTH,
        **TARGET,
        window_start="2027-01-01",
        window_end="2027-06-30",
    )
    assert "yearly_list" in short_win and "monthly_list" in short_win
    assert "decadal_list" not in short_win
    assert "decadal_list" in short_win["run_metadata"]["omitted_views"]

    # 3. Long window (> 60 months) auto-unomits decadal_list & yearly_list, omits monthly_list
    long_win = fatebridge.run(
        "ziwei_timing",
        **BIRTH,
        **TARGET,
        window_start="2020-01-01",
        window_end="2027-06-30",
    )
    assert (
        len(json.dumps(long_win, separators=(",", ":"), ensure_ascii=False).encode())
        <= 10240
    )
    assert "decadal_list" in long_win and "yearly_list" in long_win
    assert "monthly_list" not in long_win
    assert "monthly_list" in long_win["run_metadata"]["omitted_views"]

    long_with_months = fatebridge.run(
        "ziwei_timing",
        **BIRTH,
        **TARGET,
        window_start="2020-01-01",
        window_end="2027-06-30",
        include=["monthly_list"],
    )
    assert len(long_with_months["monthly_list"]) > 60


@pytest.mark.parametrize("year_boundary_policy", ["lunar_new_year", "lichun"])
def test_ziwei_timing_exact_divide_consistency_and_budgets(
    year_boundary_policy: str,
) -> None:
    chinese_re = re.compile(r"[\u4e00-\u9fff]")
    camel_re = re.compile(r"[a-z][A-Z]")

    def bad_keys(node: object, path: str = "") -> list[str]:
        found: list[str] = []
        if isinstance(node, dict):
            for k, v in node.items():
                p = f"{path}.{k}" if path else str(k)
                if chinese_re.search(str(k)) or camel_re.search(str(k)):
                    found.append(p)
                found.extend(bad_keys(v, p))
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                found.extend(bad_keys(item, f"{path}[{idx}]"))
        return found

    base = dict(
        birth_year=1990,
        birth_month=5,
        birth_day=15,
        birth_hour=12,
        birth_minute=0,
        gender="male",
        birth_timezone="Asia/Shanghai",
        use_true_solar_time=False,
        year_boundary_policy=year_boundary_policy,
        horoscope_divide="exact",
    )

    # 1. 2023-04-05 (leap lunar 2, post-Qingming): default, monthly_list, and flowing_stars budgets + flowing_star_basis
    qm_default = fatebridge.run(
        "ziwei_timing",
        **base,
        analysis_year=2023,
        analysis_month=4,
        analysis_day=5,
        analysis_hour=12,
    )
    qm_months = fatebridge.run(
        "ziwei_timing",
        **base,
        analysis_year=2023,
        analysis_month=4,
        analysis_day=5,
        analysis_hour=12,
        include=["monthly_list"],
    )
    qm_stars = fatebridge.run(
        "ziwei_timing",
        **base,
        analysis_year=2023,
        analysis_month=4,
        analysis_day=5,
        analysis_hour=12,
        include=["flowing_stars"],
    )
    for payload in (qm_default, qm_months, qm_stars):
        assert (
            len(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode())
            <= 10240
        )
        assert bad_keys(payload) == []
        get_spec("ziwei_timing").output_model.model_validate(payload)
    assert qm_stars["scopes"]["monthly"]["flowing_star_basis"]["solar_year"] == 2023
    assert (
        qm_stars["scopes"]["monthly"]["flowing_star_basis"]["solar_month_ordinal"] == 3
    )
    assert qm_stars["scopes"]["monthly"]["flowing_star_basis"]["start_term"] == "清明"
    assert qm_stars["scopes"]["monthly"]["flowing_star_basis"]["end_term"] == "立夏"
    assert len(qm_months["monthly_list"]) == 12
    assert (
        qm_months["monthly_list"][2]["palace_branch"]
        == qm_months["scopes"]["monthly"]["branch"]
    )
    assert (
        qm_months["monthly_list"][2]["mutagen"]
        == qm_months["scopes"]["monthly"]["mutagen"]
    )

    # 2. 2024-02-05 (post-Lichun, pre-CNY) vs 2024-02-15 (post-CNY) + windowed 2024-02-05..2024-02-08
    pre_cny = fatebridge.run(
        "ziwei_timing",
        **base,
        analysis_year=2024,
        analysis_month=2,
        analysis_day=5,
        analysis_hour=12,
        window_start="2024-02-05",
        window_end="2024-02-08",
    )
    post_cny = fatebridge.run(
        "ziwei_timing",
        **base,
        analysis_year=2024,
        analysis_month=2,
        analysis_day=15,
        analysis_hour=12,
        window_start="2024-02-05",
        window_end="2024-02-15",
    )
    assert (
        len(json.dumps(pre_cny, separators=(",", ":"), ensure_ascii=False).encode())
        <= 10240
    )
    assert bad_keys(pre_cny) == []
    assert bad_keys(post_cny) == []
    get_spec("ziwei_timing").output_model.model_validate(pre_cny)
    get_spec("ziwei_timing").output_model.model_validate(post_cny)
    assert pre_cny["monthly_list"] == post_cny["monthly_list"]
    assert len(pre_cny["monthly_list"]) == 1
    assert pre_cny["monthly_list"][0]["month_ganzhi"] == "丙寅"
    assert (
        pre_cny["monthly_list"][0]["palace_branch"]
        == pre_cny["scopes"]["monthly"]["branch"]
        == post_cny["scopes"]["monthly"]["branch"]
    )
    expected_yr = 2024 if year_boundary_policy == "lichun" else 2023
    assert [row["lunar_year"] for row in pre_cny["yearly_list"]] == [expected_yr]

    full = fatebridge.run(
        "ziwei_timing",
        **base,
        analysis_year=2024,
        analysis_month=2,
        analysis_day=5,
        analysis_hour=12,
        window_start="2024-02-05",
        window_end="2024-02-08",
        include=["*"],
    )
    assert bad_keys(full) == []
    get_spec("ziwei_timing").output_model.model_validate(full)
