import pytest
from pydantic import ValidationError

from fatebridge.core.astro.birth import build_astro_birth_info
from fatebridge.core.astro.ephemeris import (
    _swisseph_angles,
)
from fatebridge.core.astro.geometry import (
    _angles,
    _sign_name,
)
from fatebridge.core.astro.julian_day import _julian_day
from fatebridge.core.ephemeris_runtime import swe
from fatebridge.core.requests.astrology import AstroChartRequest
from fatebridge.services.astrology import (
    calculate_core_chart_analysis,
    calculate_germany_chart_analysis,
    calculate_relative_chart_analysis,
)
from fatebridge.services.guolao import calculate_guolao_chart
from fatebridge.services.jyotish import calculate_vedic_chart
from fatebridge.utils.place_catalog import get_place_catalog
from tests.fixtures.surface_payloads import astro_payload


def test_core_chart_variants_expose_variant_specific_fields() -> None:
    chart = calculate_core_chart_analysis(chart_variant="chart", **astro_payload())
    chart13 = calculate_core_chart_analysis(
        chart_variant="chart13",
        **astro_payload(),
    )
    hellen = calculate_core_chart_analysis(
        chart_variant="hellen_chart",
        **astro_payload(),
    )
    guolao = calculate_guolao_chart(
        use_true_solar_time=False,
        **astro_payload(),
    )
    india = calculate_vedic_chart(
        **astro_payload(),
    )

    assert chart["chart_profile"]["chart_type"] == "chart"
    assert len(chart["houses"]) == 12
    assert len(chart["planets"]) >= 10
    assert any(item["id"] == "sun" for item in chart["planets"])
    assert any(item["id"] == "moon" for item in chart["planets"])
    assert isinstance(chart["angles"]["ascendant"]["longitude"], float)

    assert chart13["chart_profile"]["chart_type"] == "chart13"
    assert len(chart13["thirteen_sectors"]) == 13
    assert "sector13" in next(
        item for item in chart13["planets"] if item["id"] == "sun"
    )

    assert hellen["chart_profile"]["chart_type"] == "hellen_chart"
    assert hellen["chart_profile"]["house_system"] == "whole_sign"
    assert hellen["hellenistic"]["sect"] in {"day", "night"}
    assert "lot_of_fortune" in hellen["hellenistic"]

    assert guolao["chart_profile"]["chart_type"] == "guolao_chart"
    assert guolao["lunar_mansion_system"] == "modern_research_anchors_v1"
    assert len(guolao["planetary_mansions"]) >= 7

    assert india["ayanamsa"] == "lahiri"
    assert india["ayanamsa_degrees"] > 0
    assert india["moon_nakshatra"]

    assert "interpretation" not in chart
    assert isinstance(chart["summary"], str)
    assert "个星体与虚点" in chart["summary"]
    assert all(
        set(item) >= {"source", "target", "aspect", "orb"}
        and "planet_a" not in item
        and "planet_b" not in item
        for item in chart["aspects"]
    )
    by_id = {item["id"]: item for item in chart["planets"]}
    for body_name in ("uranus", "neptune", "pluto", "north_node"):
        assert by_id[body_name]["dignity"] == {}


def test_core_chart_can_infer_coordinates_from_birth_place() -> None:
    # Integration with the published representative point, not an assertion
    # that every birth in Beijing occurred at one surveyed location. AreaCity's
    # GCJ-02 source point must not silently travel to the engine as WGS84.
    beijing = next(r for r in get_place_catalog().entries if r["id"] == "CN:110000")
    assert beijing["source"] == "areacity"
    assert beijing["coordinate_system"] == "WGS84_approx"
    assert beijing["source_coordinates"] == [116.407387, 39.904179]
    assert (beijing["longitude"], beijing["latitude"]) != tuple(
        beijing["source_coordinates"]
    )
    chart = calculate_core_chart_analysis(
        chart_variant="chart",
        name="测试者",
        birth_year=1993,
        birth_month=12,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone=None,
        birth_longitude=None,
        birth_latitude=None,
        birth_place="北京",
    )

    assert chart["person_info"]["birth_place"] == "北京"
    assert chart["person_info"]["birth_timezone"] == "Asia/Shanghai"
    assert chart["person_info"]["birth_longitude"] == beijing["longitude"]
    assert chart["person_info"]["birth_latitude"] == beijing["latitude"]
    if swe is not None:
        birth_info = build_astro_birth_info(
            name="测试者",
            birth_year=1993,
            birth_month=12,
            birth_day=15,
            birth_hour=10,
            birth_minute=30,
            birth_timezone="Asia/Shanghai",
            birth_longitude=beijing["longitude"],
            birth_latitude=beijing["latitude"],
            birth_place="北京",
        )
        angle_state = _swisseph_angles(
            _julian_day(birth_info.utc_datetime),
            birth_info.longitude,
            birth_info.latitude,
        )
        assert angle_state is not None
        expected_asc_sign = _sign_name(angle_state["ascendant"])
    else:
        expected_asc_sign = "Leo"
    assert chart["angles"]["ascendant"]["sign"] == expected_asc_sign


def test_core_chart_infers_coordinates_for_prefecture_city() -> None:
    # "南通" had longitude in the offline catalog but no latitude, so the core
    # chart used to reject a BaZi-resolvable place. Latitude now travels with it.
    chart = calculate_core_chart_analysis(
        chart_variant="chart",
        name="测试者",
        birth_year=1993,
        birth_month=12,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone=None,
        birth_longitude=None,
        birth_latitude=None,
        birth_place="南通",
    )
    assert chart["person_info"]["birth_longitude"] == pytest.approx(120.8943, abs=0.01)
    assert chart["person_info"]["birth_latitude"] is not None


def test_core_chart_accepts_but_ignores_gender() -> None:
    # astro endpoints accept gender for uniform batch calling across tools, but
    # gender never participates in the chart calculation.
    payload = dict(
        chart_variant="chart",
        name="测试者",
        birth_year=1993,
        birth_month=12,
        birth_day=15,
        birth_hour=10,
        birth_minute=30,
        birth_timezone="Asia/Shanghai",
        birth_longitude=116.4074,
        birth_latitude=39.9042,
        birth_place="北京",
    )
    male = calculate_core_chart_analysis(gender="male", **payload)
    female = calculate_core_chart_analysis(gender="female", **payload)
    assert male["angles"] == female["angles"]
    assert male["planets"] == female["planets"]


def test_core_chart_prefers_local_ephemeris_runtime_when_available() -> None:
    swe = pytest.importorskip("swisseph")
    birth_payload = astro_payload()

    chart = calculate_core_chart_analysis(chart_variant="chart", **birth_payload)
    # The core chart defaults to the civil (zone) clock per western convention;
    # build the reference birth info the same way so the expected Swiss-Ephemeris
    # positions line up.
    birth_info = build_astro_birth_info(**birth_payload, use_true_solar_time=False)
    # Public civil clock is UTC; planets require TT, not a UTC JD passed as UT1.
    tt, _ = swe.utc_to_jd(
        birth_info.utc_datetime.year,
        birth_info.utc_datetime.month,
        birth_info.utc_datetime.day,
        birth_info.utc_datetime.hour,
        birth_info.utc_datetime.minute,
        birth_info.utc_datetime.second,
    )
    expected_sun, _ = swe.calc(tt, swe.SUN, swe.FLG_SWIEPH)
    expected_moon, _ = swe.calc(tt, swe.MOON, swe.FLG_SWIEPH)

    sun = next(item for item in chart["planets"] if item["id"] == "sun")
    moon = next(item for item in chart["planets"] if item["id"] == "moon")

    assert chart["chart_profile"]["engine_precision"] == "ephemeris_runtime_model"
    assert chart["chart_profile"]["engine_backend"] == "swisseph_api"
    # The runtime honestly reports which ephemeris model actually served the
    # positions. "swieph"/"jpl" when data files are installed; "moshier" when
    # swisseph silently downgraded to its built-in model because no .se1 files
    # are present; "mixed" when (as with no data files) the analytical lunar node
    # resolves via swieph while the planets fall back to moshier.
    assert chart["chart_profile"]["ephemeris_model"] in {
        "swieph",
        "moshier",
        "jpl",
        "mixed",
    }
    assert sun["longitude"] == pytest.approx(expected_sun[0], abs=0.001)
    assert sun["latitude"] == pytest.approx(expected_sun[1], abs=0.001)
    assert moon["longitude"] == pytest.approx(expected_moon[0], abs=0.001)
    assert moon["latitude"] == pytest.approx(expected_moon[1], abs=0.001)


def test_core_chart_offline_options_preserve_defaults_and_allow_overrides() -> None:
    default_chart = calculate_core_chart_analysis(
        chart_variant="chart",
        **astro_payload(),
    )
    whole_sign_chart = calculate_core_chart_analysis(
        chart_variant="chart",
        house_system="whole_sign",
        **astro_payload(),
    )
    equal_mc_sidereal_chart = calculate_core_chart_analysis(
        chart_variant="chart",
        house_system="equal_mc",
        zodiac_type="sidereal",
        **astro_payload(),
    )

    assert default_chart["chart_profile"]["house_system"] == "placidus"
    assert default_chart["chart_profile"]["house_system_code"] == 3
    assert default_chart["chart_profile"]["house_system_source"] == "variant_default"
    assert default_chart["chart_profile"]["zodiac"] == "tropical"
    assert "zodiacal" not in default_chart["chart_profile"]

    assert whole_sign_chart["chart_profile"]["house_system"] == "whole_sign"
    assert whole_sign_chart["chart_profile"]["house_system_code"] == 0
    assert whole_sign_chart["chart_profile"]["house_system_label_zh"] == "整宫制"
    ascendant = whole_sign_chart["angles"]["ascendant"]["longitude"]
    assert whole_sign_chart["houses"][0]["cusp_longitude"] == float(
        int(ascendant // 30) * 30
    )

    assert equal_mc_sidereal_chart["chart_profile"]["house_system"] == "equal_mc"
    assert equal_mc_sidereal_chart["chart_profile"]["house_system_code"] == 8
    assert equal_mc_sidereal_chart["chart_profile"]["zodiac"] == "sidereal"
    assert (
        equal_mc_sidereal_chart["chart_profile"]["zodiac_label_zh"]
        == "恒星黄道，岁差:Lahiri"
    )
    assert equal_mc_sidereal_chart["chart_profile"]["ayanamsha"] > 0
    default_sun = next(item for item in default_chart["planets"] if item["id"] == "sun")
    sidereal_sun = next(
        item for item in equal_mc_sidereal_chart["planets"] if item["id"] == "sun"
    )
    assert default_sun["longitude"] != sidereal_sun["longitude"]


def test_germany_chart_returns_midpoint_payload() -> None:
    result = calculate_germany_chart_analysis(**astro_payload())

    assert result["chart_profile"]["chart_type"] == "germany"
    assert result["midpoints"]
    assert result["midpoint_aspects"]
    assert result["base_chart"]["planets"]

    expected_precision = (
        "ephemeris_runtime_model" if swe is not None else "approximate_orbital_model"
    )
    expected_backend = (
        "swisseph_api" if swe is not None else "fatebridge_analytic_ephemerides"
    )

    assert result["chart_profile"]["engine_precision"] == expected_precision
    assert result["chart_profile"]["engine_backend"] == expected_backend
    assert (
        result["base_chart"]["chart_profile"]["engine_precision"] == expected_precision
    )
    assert result["base_chart"]["chart_profile"]["engine_backend"] == expected_backend


def test_germany_chart_respects_core_house_and_zodiac_overrides() -> None:
    result = calculate_germany_chart_analysis(
        **astro_payload(),
        house_system="whole_sign",
        zodiac_type="sidereal",
    )

    assert result["chart_profile"]["house_system"] == "whole_sign"
    assert result["chart_profile"]["zodiac"] == "sidereal"
    assert result["base_chart"]["chart_profile"]["house_system"] == "whole_sign"
    assert result["base_chart"]["chart_profile"]["zodiac"] == "sidereal"
    assert result["midpoints"]


def test_house_system_offline_defaults_are_consistent() -> None:
    # The Western tropical-quadrant charts (natal + relative/synastry) share one
    # default house system so a person's natal chart and its synastry chart agree
    # on houses. That default is Placidus (P / 3), the de-facto Western convention.
    # Local suzhan and optional otherbu sky contexts keep equal_mc (D / 8).
    # Dice symbols themselves have no astronomical house-system calculation.
    from fatebridge.core.requests.astrology import AstroRelativeFlatRequest
    from fatebridge.core.requests.divination import OtherBuRequest, SuZhanRequest

    assert (
        SuZhanRequest(
            analysis_year=2000,
            analysis_month=12,
            analysis_day=10,
            analysis_hour=9,
            analysis_minute=55,
        ).house_system
        == "equal_mc"
    )
    assert (
        OtherBuRequest(planet="sun", sign="aries", house=0).house_system == "equal_mc"
    )
    flat = AstroRelativeFlatRequest(
        inner_birth_year=2000,
        inner_birth_month=12,
        inner_birth_day=10,
        inner_birth_hour=9,
        inner_birth_longitude=120.0,
        inner_birth_latitude=30.0,
        outer_birth_year=1992,
        outer_birth_month=3,
        outer_birth_day=2,
        outer_birth_hour=8,
        outer_birth_longitude=120.0,
        outer_birth_latitude=30.0,
    )
    assert flat.house_system == "placidus"


def test_relative_chart_returns_canonical_layers_and_metadata() -> None:
    result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="composite",
        house_system="whole_sign",
        zodiac_type="sidereal",
    )

    assert result["relationship_profile"]["chart_type"] == "relative"
    assert "relative_mode_input" not in result["relationship_profile"]
    assert "relative_mode_resolution" not in result["relationship_profile"]
    assert result["relationship_profile"]["relative_mode_normalized"] == "composite"
    assert result["relationship_profile"]["relative_mode_label_zh"] == "组合盘"
    assert result["relationship_profile"]["primary_layer"] == "composite_chart"
    assert result["relationship_profile"]["mode_status"] == "implemented"
    assert result["relationship_profile"]["house_system"] == "whole_sign"
    assert result["relationship_profile"]["zodiac_mode"] == "sidereal"
    assert "hsys" not in result["relationship_profile"]
    assert "zodiacal" not in result["relationship_profile"]
    assert "marks_charts" not in result
    assert result["synastry_aspects"]
    assert result["in_to_out_aspects"]
    assert result["out_to_in_aspects"]
    assert result["in_to_out_midpoint"]
    assert result["out_to_in_midpoint"]
    assert isinstance(result["in_to_out_antiscia"], list)
    assert isinstance(result["out_to_in_antiscia"], list)
    assert result["in_to_out_contra_antiscia"]
    assert result["out_to_in_contra_antiscia"]
    assert "composite_chart" not in result
    assert result["inner"]["chart"]["planets"]
    assert result["outer"]["chart"]["planets"]
    assert result["inner"]["chart"]["chart_profile"]["house_system"] == "whole_sign"
    assert result["outer"]["chart"]["chart_profile"]["house_system"] == "whole_sign"
    assert result["inner_chart"]["chart_profile"]["house_system"] == "whole_sign"
    assert result["outer_chart"]["chart_profile"]["house_system"] == "whole_sign"
    assert result["chart"]["chart_profile"]["house_system"] == "whole_sign"


def test_relative_derived_layers_inherit_runtime_precision_from_sources() -> None:
    expected_precision = (
        "ephemeris_runtime_model" if swe is not None else "approximate_orbital_model"
    )
    expected_backend = (
        "swisseph_api" if swe is not None else "fatebridge_analytic_ephemerides"
    )
    outer_payload = {
        **astro_payload(),
        "name": "对盘者",
        "birth_year": 1992,
        "birth_month": 3,
        "birth_day": 2,
        "birth_hour": 8,
        "birth_minute": 18,
    }

    composite_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload=outer_payload,
        relative_mode="composite",
        house_system="whole_sign",
    )
    timespace_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload=outer_payload,
        relative_mode="timespace",
        house_system="whole_sign",
    )
    marks_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload=outer_payload,
        relative_mode="marks",
        house_system="whole_sign",
    )

    assert (
        composite_result["relationship_profile"]["engine_precision"]
        == expected_precision
    )
    assert (
        composite_result["relationship_profile"]["engine_backend"] == expected_backend
    )
    assert (
        composite_result["chart"]["chart_profile"]["engine_precision"]
        == expected_precision
    )
    assert (
        composite_result["chart"]["chart_profile"]["engine_backend"] == expected_backend
    )
    assert (
        composite_result["inner"]["chart"]["chart_profile"]["engine_precision"]
        == expected_precision
    )
    assert (
        composite_result["inner"]["chart"]["chart_profile"]["engine_backend"]
        == expected_backend
    )

    assert (
        timespace_result["relationship_profile"]["engine_precision"]
        == expected_precision
    )
    assert (
        timespace_result["relationship_profile"]["engine_backend"] == expected_backend
    )
    assert (
        timespace_result["chart"]["chart_profile"]["engine_precision"]
        == expected_precision
    )
    assert (
        timespace_result["chart"]["chart_profile"]["engine_backend"] == expected_backend
    )

    assert (
        marks_result["relationship_profile"]["engine_precision"] == expected_precision
    )
    assert marks_result["relationship_profile"]["engine_backend"] == expected_backend
    assert "chart" not in marks_result
    for role in ("inner", "outer"):
        assert (
            marks_result["marks_charts"][role]["chart_profile"]["engine_precision"]
            == expected_precision
        )
        assert (
            marks_result["marks_charts"][role]["chart_profile"]["engine_backend"]
            == expected_backend
        )


def test_relative_chart_canonical_influence_mode() -> None:
    result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="influence",
    )

    assert result["relationship_profile"]["relative_mode_normalized"] == "influence"
    assert result["relationship_profile"]["relative_mode_label_zh"] == "影响盘"
    assert result["relationship_profile"]["primary_layer"] == "influence_chart_pair"
    assert result["inner"]["chart"]["chart_profile"]["chart_type"] == "influence_inner"
    assert result["outer"]["chart"]["chart_profile"]["chart_type"] == "influence_outer"


def test_relative_chart_defaults_to_compare_mode_when_mode_omitted() -> None:
    result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
    )

    assert result["relationship_profile"]["relative_mode_normalized"] == "compare"
    assert result["relationship_profile"]["primary_layer"] == "directional_synastry"


def test_relative_compare_and_composite_modes_expose_different_primary_layers() -> None:
    compare_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="compare",
    )
    composite_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="composite",
    )

    assert (
        compare_result["relationship_profile"]["relative_mode_normalized"] == "compare"
    )
    assert (
        composite_result["relationship_profile"]["relative_mode_normalized"]
        == "composite"
    )
    assert (
        compare_result["relationship_profile"]["primary_layer"]
        == "directional_synastry"
    )
    assert (
        composite_result["relationship_profile"]["primary_layer"] == "composite_chart"
    )
    assert compare_result["chart"] == {}
    assert composite_result["chart"]["planets"]
    assert compare_result["inner"]["chart"]["planets"]
    assert composite_result["inner"]["chart"]["planets"]


def test_relative_influence_timespace_and_marks_modes_expose_distinct_primary_layers() -> (
    None
):
    influence_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="influence",
        house_system="whole_sign",
    )
    timespace_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="timespace",
        house_system="whole_sign",
    )
    marks_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="marks",
        house_system="whole_sign",
    )

    assert (
        influence_result["relationship_profile"]["relative_mode_normalized"]
        == "influence"
    )
    assert (
        influence_result["relationship_profile"]["primary_layer"]
        == "influence_chart_pair"
    )
    assert (
        influence_result["inner"]["chart"]["chart_profile"]["chart_type"]
        == "influence_inner"
    )
    assert (
        influence_result["outer"]["chart"]["chart_profile"]["chart_type"]
        == "influence_outer"
    )
    assert influence_result["chart"] == {}

    assert (
        timespace_result["relationship_profile"]["relative_mode_normalized"]
        == "timespace"
    )
    assert (
        timespace_result["relationship_profile"]["primary_layer"] == "timespace_chart"
    )
    assert timespace_result["chart"]["chart_profile"]["chart_type"] == "timespace"
    assert timespace_result["chart"]["chart_profile"]["house_system"] == "whole_sign"

    assert marks_result["relationship_profile"]["relative_mode_normalized"] == "marks"
    assert marks_result["relationship_profile"]["primary_layer"] == "marks_chart_pair"
    assert "chart" not in marks_result
    assert "marks_charts" not in timespace_result
    assert "marks_charts" not in influence_result
    assert set(marks_result["marks_charts"]) == {"inner", "outer"}
    assert (
        marks_result["marks_charts"]["inner"]["chart_profile"]["chart_type"] == "marks"
    )
    assert (
        marks_result["marks_charts"]["inner"]["chart_profile"]["house_system"]
        == "whole_sign"
    )
    assert (
        timespace_result["chart"]["angles"]["ascendant"]["longitude"]
        != marks_result["marks_charts"]["inner"]["angles"]["ascendant"]["longitude"]
    )


def test_relative_hsys_zero_and_eight_drive_supported_offline_house_systems() -> None:
    whole_sign_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="timespace",
        house_system="whole_sign",
    )
    equal_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="timespace",
        house_system="equal_mc",
    )

    assert (
        whole_sign_result["inner_chart"]["chart_profile"]["house_system"]
        == "whole_sign"
    )
    assert whole_sign_result["chart"]["chart_profile"]["house_system"] == "whole_sign"
    assert (
        whole_sign_result["relationship_profile"]["house_system_label_zh"] == "整宫制"
    )
    assert equal_result["inner_chart"]["chart_profile"]["house_system"] == "equal_mc"
    assert equal_result["chart"]["chart_profile"]["house_system"] == "equal_mc"
    assert (
        equal_result["relationship_profile"]["house_system_label_zh"]
        == "天顶为第10宫宫头的等宫制"
    )


def test_relative_hsys_one_to_seven_are_available_offline() -> None:
    expected_house_systems = (
        "alcabitus",
        "regiomontanus",
        "placidus",
        "koch",
        "vehlow_equal",
        "polich_page",
        "sripati",
    )

    for house_system in expected_house_systems:
        result = calculate_relative_chart_analysis(
            inner_payload=astro_payload(),
            outer_payload={
                **astro_payload(),
                "name": "对盘者",
                "birth_year": 1992,
                "birth_month": 3,
                "birth_day": 2,
                "birth_hour": 8,
                "birth_minute": 18,
            },
            relative_mode="timespace",
            house_system=house_system,
        )

        assert result["inner_chart"]["chart_profile"]["house_system"] == house_system
        assert result["chart"]["chart_profile"]["house_system"] == house_system
        assert result["relationship_profile"]["house_system"] == house_system
        assert result["chart"]["houses"]


def test_relative_unsupported_hsys_returns_error_payload() -> None:
    result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="timespace",
        house_system=9,  # type: ignore[arg-type]
    )

    assert result == {
        "error": (
            "house_system must be a supported canonical offline snake_case house system name "
            "('whole_sign', 'alcabitus', 'regiomontanus', 'placidus', 'koch', 'vehlow_equal', "
            "'polich_page', 'sripati', 'equal_mc', 'equal')."
        ),
        "error_code": "validation_error",
        "status_code": 400,
        "retryable": False,
    }


def test_relative_zodiacal_one_switches_relative_layers_to_sidereal() -> None:
    tropical_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="timespace",
        house_system="whole_sign",
        zodiac_type="tropical",
    )
    sidereal_result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="timespace",
        house_system="whole_sign",
        zodiac_type="sidereal",
    )

    assert tropical_result["inner_chart"]["chart_profile"]["zodiac"] == "tropical"
    assert tropical_result["chart"]["chart_profile"]["zodiac"] == "tropical"
    assert tropical_result["relationship_profile"]["zodiac_mode"] == "tropical"
    assert sidereal_result["inner_chart"]["chart_profile"]["zodiac"] == "sidereal"
    assert sidereal_result["chart"]["chart_profile"]["zodiac"] == "sidereal"
    assert sidereal_result["relationship_profile"]["zodiac_mode"] == "sidereal"
    assert (
        sidereal_result["relationship_profile"]["zodiac_label_zh"]
        == "恒星黄道，岁差:Lahiri"
    )
    assert sidereal_result["inner_chart"]["chart_profile"]["ayanamsha"] > 0
    assert sidereal_result["chart"]["chart_profile"]["ayanamsha"] > 0
    assert (
        tropical_result["inner_chart"]["angles"]["ascendant"]["longitude"]
        != sidereal_result["inner_chart"]["angles"]["ascendant"]["longitude"]
    )
    assert (
        tropical_result["chart"]["planets"][0]["longitude"]
        != sidereal_result["chart"]["planets"][0]["longitude"]
    )


def test_relative_unsupported_zodiacal_returns_error_payload() -> None:
    result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="timespace",
        house_system="whole_sign",
        zodiac_type="Invalid",
    )

    assert result == {
        "error": "zodiac_type must be 'tropical' or 'sidereal'",
        "error_code": "validation_error",
        "status_code": 400,
        "retryable": False,
    }


def test_relative_invalid_mode_returns_structured_validation_error() -> None:
    result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={
            **astro_payload(),
            "name": "对盘者",
            "birth_year": 1992,
            "birth_month": 3,
            "birth_day": 2,
            "birth_hour": 8,
            "birth_minute": 18,
        },
        relative_mode="banana",
        house_system="whole_sign",
        zodiac_type="tropical",
    )

    assert result["error_code"] == "validation_error"
    assert result["status_code"] == 400
    assert result["retryable"] is False
    assert "relative_mode" in result["error"]
    assert "compare" in result["error"]


def test_offline_angles_match_swisseph_across_charts() -> None:
    # The offline _angles fallback (used when swisseph is unavailable) must
    # agree with the swisseph-backed angles, not be 180° / several degrees off.
    from datetime import datetime, timezone

    pytest.importorskip("swisseph")
    cases = [
        (1990, 6, 15, 4, 116.4, 39.9),
        (1975, 1, 20, 22, -73.9, 40.7),
        (2003, 9, 1, 6, 151.2, -33.8),
        (1960, 12, 31, 12, 0.0, 51.5),
    ]
    for year, month, day, hour, lon, lat in cases:
        jd = _julian_day(datetime(year, month, day, hour, tzinfo=timezone.utc))
        offline = _angles(jd, lon, lat)
        truth = _swisseph_angles(jd, lon, lat)
        assert truth is not None
        for key in ("ascendant", "midheaven"):
            diff = abs((offline[key] - truth[key] + 180.0) % 360.0 - 180.0)
            assert diff < 0.05, (key, year, offline[key], truth[key], diff)


def test_julian_day_uses_same_proleptic_gregorian_calendar_as_timing() -> None:
    from datetime import datetime, timezone

    swe = pytest.importorskip("swisseph")
    # Modern dates: proleptic Gregorian, unchanged.
    jd_modern = _julian_day(datetime(1990, 6, 15, 12, tzinfo=timezone.utc))
    assert jd_modern == pytest.approx(swe.julday(1990, 6, 15, 12.0, swe.GREG_CAL))
    # ISO/Python datetime is Gregorian even before 1582. Julian civil input
    # needs explicit conversion, never an implicit calendar switch.
    jd_old = _julian_day(datetime(1500, 1, 1, 12, tzinfo=timezone.utc))
    assert jd_old == pytest.approx(swe.julday(1500, 1, 1, 12.0, swe.GREG_CAL))


def test_astro_chart_request_accepts_use_true_solar_time_by_python_name() -> None:
    """Canonical snake_case flag controls the clock; retired spelling is rejected."""
    assert (
        AstroChartRequest(
            birth_year=1988, birth_month=8, birth_day=8, birth_hour=8
        ).use_true_solar_time
        is False
    )
    by_name = AstroChartRequest(
        birth_year=1988,
        birth_month=8,
        birth_day=8,
        birth_hour=8,
        use_true_solar_time=True,
    )
    assert by_name.use_true_solar_time is True
    with pytest.raises(ValidationError) as caught:
        AstroChartRequest(
            birth_year=1988,
            birth_month=8,
            birth_day=8,
            birth_hour=8,
            useTrueSolarTime=True,
        )
    assert caught.value.errors()[0]["type"] == "extra_forbidden"


def test_cli_no_true_solar_time_flag_actually_disables_correction() -> None:
    """End-to-end CLI dispatch: ``--no-use-true-solar-time`` must leave the
    birth clock untouched (no longitude/equation-of-time rebasing)."""
    pytest.importorskip("swisseph")
    from fatebridge.application.execution import invoke_validated_service
    from fatebridge.cli import build_parser

    parser = build_parser()
    base = [
        "astrology_chart",
        "--birth-year",
        "1988",
        "--birth-month",
        "8",
        "--birth-day",
        "8",
        "--birth-hour",
        "8",
        "--birth-minute",
        "8",
        "--birth-timezone",
        "Asia/Shanghai",
        "--birth-longitude",
        "120.0",
        "--birth-latitude",
        "30.0",
    ]

    def _run(extra):
        args = parser.parse_args(base + extra)
        spec = getattr(args, "_spec")
        provided = {
            k: v
            for k, v in vars(args).items()
            if k in set(spec.request_model.model_fields) and v is not None
        }
        return invoke_validated_service(spec, spec.request_model(**provided))

    off = _run(["--no-use-true-solar-time"])
    on = _run(["--use-true-solar-time", "true"])
    default = _run([])
    assert off["person_info"]["true_solar"]["applied"] is False
    assert off["person_info"]["birth_datetime"].startswith("1988-08-08T08:08:00")
    assert on["person_info"]["true_solar"]["applied"] is True
    # Western default is the civil clock: no flag → no correction.
    assert default["person_info"]["true_solar"]["applied"] is False


def test_relative_requests_default_timezone_to_none_not_utc() -> None:
    """关系盘两人的 birth_timezone 缺省时均交由出生地推断。

    回归历史 bug：默认 "UTC" 会把东八区等墙钟时间当成 UTC，整盘旋转。改默认
    为 None 后，引擎走 birth_place 推断时区（与核心 AstroChartRequest 一致）。
    """
    from fatebridge.core.requests.astrology import AstroRelativeFlatRequest

    flat = AstroRelativeFlatRequest(
        inner_birth_year=2000,
        inner_birth_month=12,
        inner_birth_day=10,
        inner_birth_hour=9,
        inner_birth_longitude=120.0,
        inner_birth_latitude=30.0,
        outer_birth_year=1992,
        outer_birth_month=3,
        outer_birth_day=2,
        outer_birth_hour=8,
        outer_birth_longitude=120.0,
        outer_birth_latitude=30.0,
    )
    assert flat.inner_birth_timezone is None
    assert flat.outer_birth_timezone is None


@pytest.mark.parametrize(
    "mode, expected_calls",
    [
        ("compare", (0, 0, 0)),
        ("influence", (0, 0, 0)),
        ("composite", (1, 0, 0)),
        ("timespace", (0, 1, 0)),
        ("marks", (0, 0, 2)),
    ],
)
def test_relative_chart_computes_only_selected_single_chart(
    mode: str, expected_calls, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fatebridge.core.astro import relationship

    calls = [0, 0, 0]
    for index, name in enumerate(
        ("_composite_chart", "_build_timespace_chart", "_build_marks_chart")
    ):
        original = getattr(relationship, name)

        def traced(*args, _original=original, _index=index, **kwargs):
            calls[_index] += 1
            return _original(*args, **kwargs)

        monkeypatch.setattr(relationship, name, traced)
    result = calculate_relative_chart_analysis(
        inner_payload=astro_payload(),
        outer_payload={**astro_payload(), "name": "对盘者", "birth_year": 1992},
        relative_mode=mode,
    )
    assert "error" not in result
    assert tuple(calls) == expected_calls
    assert "composite_chart" not in result
    assert not any(key.startswith(("inToOut", "outToIn")) for key in result)
    assert "relationship_mode" not in result["relationship_profile"]
    if mode in {"compare", "influence"}:
        assert result["chart"] == {}
        assert "marks_charts" not in result
    elif mode == "marks":
        assert "chart" not in result
        assert result["marks_charts"]["inner"]["planets"]
        assert result["marks_charts"]["outer"]["planets"]
    else:
        assert result["chart"]["planets"]
        assert "marks_charts" not in result


def test_balance_excludes_lunar_nodes() -> None:
    from fatebridge.core.astro.parts import _balance

    planets = [
        {"id": "sun", "element": "fire", "modality": "mutable"},
        {"id": "moon", "element": "air", "modality": "mutable"},
        {"id": "north_node", "element": "water", "modality": "cardinal"},
        {"id": "south_node", "element": "earth", "modality": "fixed"},
    ]
    assert _balance(planets, "element") == {"fire": 1, "air": 1}
    assert _balance(planets, "modality") == {"mutable": 2}


@pytest.mark.parametrize(
    "degree, expected",
    [
        (0, ("conjunction", "合相")),
        (60, ("sextile", "六合")),
        (90, ("square", "刑")),
        (120, ("trine", "拱")),
        (180, ("opposition", "冲")),
    ],
)
def test_known_aspect_degrees_map_to_their_meta(degree: int, expected) -> None:
    from fatebridge.core.predictive.primary_directions import (
        primary_direction_aspect_meta,
    )

    assert primary_direction_aspect_meta(degree) == expected


def test_unknown_aspect_degree_falls_back_to_generic_label() -> None:
    from fatebridge.core.predictive.primary_directions import (
        primary_direction_aspect_meta,
    )

    assert primary_direction_aspect_meta(45) == ("45deg", "45°")
    assert primary_direction_aspect_meta(150) == ("150deg", "150°")


def test_astrology_aspects_dignity_post_prune_summary_and_strict_modes() -> None:
    from copy import deepcopy

    from fatebridge.application.examples import example_input
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.core.requests.astrology import AstroRelativeFlatRequest
    from fatebridge.services.tool_catalog import all_catalog

    specs = {s.name: s for s in all_catalog()}

    # 1. Post-pruning summary truthfulness & canonical aspect/dignity on natal charts
    for tool_name, omitted_terms, present_terms in (
        ("astrology_chart", ("宫位",), ("星体与虚点", "相位")),
        ("thirteen_sector_chart", ("宫位", "相位"), ("星体与虚点", "扇区")),
        ("hellenistic_chart", (), ("星体与虚点", "宫位", "相位")),
    ):
        spec = specs[tool_name]
        req = spec.request_model.model_validate(example_input(spec))
        raw = execute_with_receipt(spec, req)
        delivered = deliver_response(deepcopy(raw), spec=spec)
        assert isinstance(delivered["summary"], str)
        for term in omitted_terms:
            assert term not in delivered["summary"], (tool_name, delivered["summary"])
        for term in present_terms:
            assert term in delivered["summary"], (tool_name, delivered["summary"])

    # 2. Relationship chart canonical aspect/midpoint/antiscia schemas & truthful summary
    rel_spec = specs["relationship_chart"]
    rel_ex = example_input(rel_spec)
    rel_req = rel_spec.request_model.model_validate(rel_ex)
    rel_raw = execute_with_receipt(rel_spec, rel_req)
    rel_default = deliver_response(deepcopy(rel_raw), spec=rel_spec)
    assert isinstance(rel_default["summary"], str)
    for omitted_claim in ("中点相位命中", "映点命中", "影响图盘"):
        assert omitted_claim not in rel_default["summary"]
    assert all(
        set(item) == {"source", "target", "aspect", "orb"}
        for item in rel_raw["synastry_aspects"]
    )
    assert all(
        "id" in group
        and all(set(obj) == {"target", "aspect", "orb"} for obj in group["objects"])
        for group in rel_raw["in_to_out_aspects"]
    )
    first_mid = next(iter(rel_raw["in_to_out_midpoint"].values()))[0]
    assert set(first_mid) == {"midpoint", "aspect", "orb"}
    assert "id_a" in first_mid["midpoint"] and "idA" not in first_mid["midpoint"]
    if rel_raw["in_to_out_antiscia"]:
        assert set(rel_raw["in_to_out_antiscia"][0]) == {
            "source",
            "target",
            "aspect",
            "orb",
        }

    # 3. Deleted legacy aliases must be rejected cleanly
    for bad_mode in ("Comp", "Composite", "Synastry", "TimeSpace", "Marks", 0, 1):
        with pytest.raises(ValidationError):
            AstroRelativeFlatRequest.model_validate(
                {**rel_ex, "relative_mode": bad_mode}
            )
    for bad_focus in ("婚姻", "恋爱", "marry", "love", ""):
        with pytest.raises(ValidationError):
            AstroRelativeFlatRequest.model_validate(
                {**rel_ex, "relationship_focus": bad_focus}
            )


def test_hellenistic_and_core_chart_summary_reflects_retained_layers_and_chart_type() -> (
    None
):
    from copy import deepcopy

    from fatebridge.application.examples import example_input
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.services.tool_catalog import all_catalog

    specs = {s.name: s for s in all_catalog()}

    for tool_name, expected_label in (
        ("astrology_chart", "chart。"),
        ("thirteen_sector_chart", "chart13。"),
        ("hellenistic_chart", "hellen_chart。"),
    ):
        spec = specs[tool_name]
        req = spec.request_model.model_validate(example_input(spec))
        raw = execute_with_receipt(spec, req)
        projected = deliver_response(deepcopy(raw), spec=spec, fields=["summary"])
        assert projected["summary"] == expected_label

    hellen_spec = specs["hellenistic_chart"]
    hellen_req = hellen_spec.request_model.model_validate(example_input(hellen_spec))
    hellen_raw = execute_with_receipt(hellen_spec, hellen_req)
    hellen_default = deliver_response(deepcopy(hellen_raw), spec=hellen_spec)
    assert "planets" not in hellen_default["classical"]
    assert "含古典星体层" not in hellen_default["summary"]
    assert "含古典昼夜与希腊签层" in hellen_default["summary"]

    hellen_detail = deliver_response(
        deepcopy(hellen_raw), spec=hellen_spec, include=["classical_detail"]
    )
    assert "planets" in hellen_detail["classical"]
    assert "含古典星体层" in hellen_detail["summary"]


def test_relationship_chart_nested_summaries_do_not_claim_pruned_layers() -> None:
    from copy import deepcopy

    from fatebridge.application.examples import example_input
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.services.tool_catalog import all_catalog

    specs = {s.name: s for s in all_catalog()}
    rel_spec = specs["relationship_chart"]
    rel_ex = example_input(rel_spec)

    for mode in ("composite", "timespace", "marks"):
        req = rel_spec.request_model.model_validate({**rel_ex, "relative_mode": mode})
        raw = execute_with_receipt(rel_spec, req)
        default_res = deliver_response(deepcopy(raw), spec=rel_spec)
        assert "条相位" not in default_res["summary"]
        if mode == "marks":
            assert "chart" not in default_res
            for role_chart in default_res["marks_charts"].values():
                assert "aspects" not in role_chart
                assert "houses" not in role_chart
                assert "相位" not in role_chart["summary"]
        else:
            assert "marks_charts" not in default_res
            assert "aspects" not in default_res["chart"]
            assert "houses" not in default_res["chart"]
            assert "相位" not in default_res["chart"]["summary"]
            assert "宫位" not in default_res["chart"]["summary"]

        full_res = deliver_response(deepcopy(raw), spec=rel_spec, include=["*"])
        if mode == "marks":
            assert "chart" not in full_res
            assert full_res["marks_charts"]["inner"]["aspects"]
            assert full_res["marks_charts"]["outer"]["aspects"]
        else:
            assert "marks_charts" not in full_res
            assert full_res["chart"]["aspects"]
        assert "条相位" in full_res["summary"]

    inf_req = rel_spec.request_model.model_validate(
        {**rel_ex, "relative_mode": "influence"}
    )
    inf_raw = execute_with_receipt(rel_spec, inf_req)
    inf_full = deliver_response(deepcopy(inf_raw), spec=rel_spec, include=["*"])
    for side in ("inner", "outer"):
        assert "相位" not in inf_full[side]["summary"]
        assert "星体数量" not in inf_full[side]["summary"]
        assert "相位" not in inf_full[side]["chart"]["summary"]
        assert "行星数量" not in inf_full[side]["chart"]["summary"]

    inf_inner_only = deliver_response(
        deepcopy(inf_raw), spec=rel_spec, fields=["summary", "inner"]
    )
    assert "双方影响图盘" not in inf_inner_only["summary"]
    assert "内方影响图盘" in inf_inner_only["summary"]
