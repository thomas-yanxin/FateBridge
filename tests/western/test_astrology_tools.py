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
from fatebridge.core.astro.julian_day import _civil_utc_julian_day
from fatebridge.core.ephemeris_runtime import swe
from fatebridge.core.requests.astrology import AstroChartRequest
from fatebridge.services.astrology import (
    calculate_core_chart_analysis,
    calculate_germany_chart_analysis,
    calculate_relative_chart_analysis,
)
from fatebridge.services.guolao import calculate_guolao_chart
from fatebridge.services.jyotish import calculate_vedic_chart
from fatebridge.utils.place_catalog import get_place_index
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
    assert "summary" not in chart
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
    beijing = get_place_index().get_place("CN:110000")
    assert beijing is not None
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
            _civil_utc_julian_day(birth_info.utc_datetime),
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


def test_core_chart_accepts_canonical_gender_and_rejects_unknown_extra() -> None:
    import fatebridge

    payload = dict(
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
    with_gender = fatebridge.run("astrology_chart", {**payload, "gender": "male"})
    assert "error_code" not in with_gender
    assert "planets" in with_gender

    bad = fatebridge.run("astrology_chart", {**payload, "unexpected_flag": True})
    assert bad["error_code"] == "validation_error"
    assert bad["status_code"] == 422
    assert bad["issues"][0]["path"] == "unexpected_flag"
    assert bad["issues"][0]["code"] == "extra_forbidden"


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
    assert equal_mc_sidereal_chart["chart_profile"]["ayanamsa_degrees"] > 0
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
        OtherBuRequest(planet="sun", sign="aries", house=1).house_system == "equal_mc"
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
    assert "chart" not in compare_result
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
    assert "chart" not in influence_result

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
        "alcabitius",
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


def test_relative_unsupported_hsys_raises_invalid_house_code() -> None:
    from fatebridge.utils.house_systems import InvalidHouseCodeError

    with pytest.raises(
        InvalidHouseCodeError,
        match="house_system must be a supported canonical offline snake_case house system name",
    ):
        calculate_relative_chart_analysis(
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
    assert sidereal_result["inner_chart"]["chart_profile"]["ayanamsa_degrees"] > 0
    assert sidereal_result["chart"]["chart_profile"]["ayanamsa_degrees"] > 0
    assert (
        tropical_result["inner_chart"]["angles"]["ascendant"]["longitude"]
        != sidereal_result["inner_chart"]["angles"]["ascendant"]["longitude"]
    )
    assert (
        tropical_result["chart"]["planets"][0]["longitude"]
        != sidereal_result["chart"]["planets"][0]["longitude"]
    )


def test_relative_unsupported_zodiacal_raises_value_error() -> None:
    with pytest.raises(
        ValueError, match="zodiac_type must be 'tropical' or 'sidereal'"
    ):
        calculate_relative_chart_analysis(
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


def test_relative_invalid_mode_raises_validation_error() -> None:
    with pytest.raises(ValueError, match="relative_mode"):
        calculate_relative_chart_analysis(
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
        jd = _civil_utc_julian_day(
            datetime(year, month, day, hour, tzinfo=timezone.utc)
        )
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
    jd_modern = _civil_utc_julian_day(datetime(1990, 6, 15, 12, tzinfo=timezone.utc))
    assert jd_modern == pytest.approx(swe.julday(1990, 6, 15, 12.0, swe.GREG_CAL))
    # ISO/Python datetime is Gregorian even before 1582. Julian civil input
    # needs explicit conversion, never an implicit calendar switch.
    jd_old = _civil_utc_julian_day(datetime(1500, 1, 1, 12, tzinfo=timezone.utc))
    assert jd_old == pytest.approx(swe.julday(1500, 1, 1, 12.0, swe.GREG_CAL))


def test_astro_chart_request_accepts_use_true_solar_time_by_python_name() -> None:
    """Canonical snake_case flag controls the clock; retired spelling is rejected."""
    assert (
        AstroChartRequest(
            birth_year=1988,
            birth_month=8,
            birth_day=8,
            birth_hour=8,
            birth_longitude=116.4,
            birth_latitude=39.9,
        ).use_true_solar_time
        is False
    )
    by_name = AstroChartRequest(
        birth_year=1988,
        birth_month=8,
        birth_day=8,
        birth_hour=8,
        birth_longitude=116.4,
        birth_latitude=39.9,
        use_true_solar_time=True,
    )
    assert by_name.use_true_solar_time is True
    with pytest.raises(ValidationError) as caught:
        AstroChartRequest(
            birth_year=1988,
            birth_month=8,
            birth_day=8,
            birth_hour=8,
            birth_longitude=116.4,
            birth_latitude=39.9,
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
        assert "chart" not in result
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

    # 1. Post-pruning structural layers & canonical aspect/dignity on natal charts
    for tool_name, extra, omitted_keys, present_keys in (
        ("astrology_chart", {}, ("houses",), ("planets", "aspects")),
        (
            "western_specialized_chart",
            {"chart_kind": "thirteen_sector"},
            ("houses", "aspects"),
            ("planets", "thirteen_sectors"),
        ),
        (
            "western_specialized_chart",
            {"chart_kind": "hellenistic"},
            (),
            ("planets", "houses", "aspects"),
        ),
    ):
        spec = specs[tool_name]
        req = spec.request_model.model_validate(
            {**(example_input(spec) or {}), **extra}
        )
        raw = execute_with_receipt(spec, req)
        delivered = deliver_response(deepcopy(raw), spec=spec, request=req)
        assert "summary" not in delivered
        for key in omitted_keys:
            assert key not in delivered, (tool_name, key)
        for key in present_keys:
            assert key in delivered, (tool_name, key)

    # 2. Relationship chart canonical aspect/midpoint/antiscia schemas
    rel_spec = specs["relationship_chart"]
    rel_ex = example_input(rel_spec)
    rel_req = rel_spec.request_model.model_validate(rel_ex)
    rel_raw = execute_with_receipt(rel_spec, rel_req)
    rel_default = deliver_response(deepcopy(rel_raw), spec=rel_spec)
    assert "summary" not in rel_default
    assert all(
        set(item)
        == {"source", "source_chart", "target", "target_chart", "aspect", "orb"}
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
    with pytest.raises(ValidationError):
        AstroRelativeFlatRequest.model_validate(
            {**rel_ex, "relationship_focus": "marriage"}
        )


def test_hellenistic_and_core_chart_layers_reflect_retained_structure() -> None:
    from copy import deepcopy

    from fatebridge.application.examples import example_input
    from fatebridge.application.execution import execute_with_receipt
    from fatebridge.application.response_delivery import deliver_response
    from fatebridge.services.tool_catalog import all_catalog

    specs = {s.name: s for s in all_catalog()}

    for tool_name, extra, expected_type in (
        ("astrology_chart", {}, "chart"),
        ("western_specialized_chart", {"chart_kind": "thirteen_sector"}, "chart13"),
        ("western_specialized_chart", {"chart_kind": "hellenistic"}, "hellen_chart"),
    ):
        spec = specs[tool_name]
        req = spec.request_model.model_validate(
            {**(example_input(spec) or {}), **extra}
        )
        raw = execute_with_receipt(spec, req)
        projected = deliver_response(
            deepcopy(raw), spec=spec, fields=["chart_profile.chart_type"]
        )
        assert projected["chart_profile"]["chart_type"] == expected_type

    hellen_spec = specs["western_specialized_chart"]
    hellen_req = hellen_spec.request_model.model_validate(
        {**(example_input(hellen_spec) or {}), "chart_kind": "hellenistic"}
    )
    hellen_raw = execute_with_receipt(hellen_spec, hellen_req)
    hellen_default = deliver_response(deepcopy(hellen_raw), spec=hellen_spec)
    assert "planets" not in hellen_default["classical"]
    assert "hellenistic" in hellen_default

    hellen_detail = deliver_response(
        deepcopy(hellen_raw), spec=hellen_spec, include=["classical_details"]
    )
    assert "planets" in hellen_detail["classical"]


def test_relationship_chart_nested_layers_omit_and_restore_cleanly() -> None:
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
        assert "summary" not in default_res
        if mode == "marks":
            assert "chart" not in default_res
            for role_chart in default_res["marks_charts"].values():
                assert "aspects" not in role_chart
                assert "houses" not in role_chart
                assert "summary" not in role_chart
        else:
            assert "marks_charts" not in default_res
            assert "aspects" not in default_res["chart"]
            assert "houses" not in default_res["chart"]
            assert "summary" not in default_res["chart"]

        full_res = deliver_response(deepcopy(raw), spec=rel_spec, include=["*"])
        if mode == "marks":
            assert "chart" not in full_res
            assert full_res["marks_charts"]["inner"]["aspects"]
            assert full_res["marks_charts"]["outer"]["aspects"]
        else:
            assert "marks_charts" not in full_res
            assert full_res["chart"]["aspects"]

    inf_req = rel_spec.request_model.model_validate(
        {**rel_ex, "relative_mode": "influence"}
    )
    inf_raw = execute_with_receipt(rel_spec, inf_req)
    inf_full = deliver_response(deepcopy(inf_raw), spec=rel_spec, include=["*"])
    for side in ("inner", "outer"):
        assert "summary" not in inf_full[side]
        assert "summary" not in inf_full[side]["chart"]

    inf_inner_only = deliver_response(
        deepcopy(inf_raw), spec=rel_spec, fields=["inner"]
    )
    assert "inner" in inf_inner_only and "outer" not in inf_inner_only


def test_build_temperament_preserves_ties_without_bias_and_handles_missing_components() -> (
    None
):
    from fatebridge.core.classical_western import build_temperament
    from fatebridge.core.contracts.astro import Temperament

    # Clear winner: Aries Asc (hot/dry), Mars (hot/dry), Leo Sun (hot/dry) + Sun (hot/dry), Sag Moon (hot/dry) + Moon (cold/moist)
    # Tally: hot=5, cold=1, dry=5, moist=1 -> choleric
    clear = build_temperament("aries", "mars", "leo", "sagittarius")
    assert clear["status"] == "determined"
    assert clear["thermal"] == "hot"
    assert clear["hygral"] == "dry"
    assert clear["thermal_tie"] is False
    assert clear["hygral_tie"] is False
    assert clear["humor"] == "choleric"
    assert clear["cn"] == "胆汁质（火）"
    assert clear["candidate_humors"] == [{"humor": "choleric", "cn": "胆汁质（火）"}]
    assert "tie_break_policy" not in clear
    Temperament.model_validate(clear)

    # Single-axis thermal tie:
    # Libra Asc (hot/moist), Venus (cold/moist), Taurus Sun (cold/dry) + Sun (hot/dry), Cancer Moon (cold/moist) + Moon (cold/moist)
    # Wait: let's construct exact tally:
    # Libra Asc (hot=1, moist=1), Venus (cold=1, moist=1), Leo Sun (hot=1, dry=1) + Sun (hot=1, dry=1), Cancer Moon (cold=1, moist=1) + Moon (cold=1, moist=1)
    # -> hot=3, cold=3 (tie!), moist=4, dry=2 (moist wins!)
    thermal_tied = build_temperament("libra", "venus", "leo", "cancer")
    assert thermal_tied["tally"] == {"hot": 3, "cold": 3, "dry": 2, "moist": 4}
    assert thermal_tied["status"] == "tied"
    assert thermal_tied["thermal_tie"] is True
    assert thermal_tied["hygral_tie"] is False
    assert thermal_tied["thermal"] is None
    assert thermal_tied["hygral"] == "moist"
    assert thermal_tied["humor"] is None
    assert thermal_tied["cn"] is None
    assert [h["humor"] for h in thermal_tied["candidate_humors"]] == [
        "sanguine",
        "phlegmatic",
    ]
    Temperament.model_validate(thermal_tied)

    # Single-axis hygral tie:
    # Aries Asc (hot=1, dry=1), Mars (hot=1, dry=1), Cancer Sun (cold=1, moist=1) + Sun (hot=1, dry=1), Pisces Moon (cold=1, moist=1) + Moon (cold=1, moist=1)
    # -> hot=3, cold=3 (both tie!), let's make hot win & dry/moist tie:
    # Leo Asc (hot=1, dry=1), Sun ruler (hot=1, dry=1), Gemini Sun (hot=1, moist=1) + Sun (hot=1, dry=1), Cancer Moon (cold=1, moist=1) + Moon (cold=1, moist=1)
    # -> hot=4, cold=2 (hot wins!), dry=3, moist=3 (hygral tie!)
    hygral_tied = build_temperament("leo", "sun", "gemini", "cancer")
    assert hygral_tied["tally"] == {"hot": 4, "cold": 2, "dry": 3, "moist": 3}
    assert hygral_tied["status"] == "tied"
    assert hygral_tied["thermal_tie"] is False
    assert hygral_tied["hygral_tie"] is True
    assert hygral_tied["thermal"] == "hot"
    assert hygral_tied["hygral"] is None
    assert hygral_tied["humor"] is None
    assert hygral_tied["cn"] is None
    assert [h["humor"] for h in hygral_tied["candidate_humors"]] == [
        "sanguine",
        "choleric",
    ]
    Temperament.model_validate(hygral_tied)

    # Dual-axis tie:
    # Aries Asc (hot=1, dry=1), Mars (hot=1, dry=1), Cancer Sun (cold=1, moist=1) + Sun (hot=1, dry=1), Pisces Moon (cold=1, moist=1) + Moon (cold=1, moist=1)
    # -> hot=3, cold=3 (tie!), dry=3, moist=3 (tie!)
    dual_tied = build_temperament("aries", "mars", "cancer", "pisces")
    assert dual_tied["tally"] == {"hot": 3, "cold": 3, "dry": 3, "moist": 3}
    assert dual_tied["status"] == "tied"
    assert dual_tied["thermal_tie"] is True
    assert dual_tied["hygral_tie"] is True
    assert dual_tied["thermal"] is None
    assert dual_tied["hygral"] is None
    assert dual_tied["humor"] is None
    assert dual_tied["cn"] is None
    assert [h["humor"] for h in dual_tied["candidate_humors"]] == [
        "sanguine",
        "choleric",
        "phlegmatic",
        "melancholic",
    ]
    Temperament.model_validate(dual_tied)

    # Missing sun_sign or moon_sign marks status="partial" with unknown_components.
    partial_sun = build_temperament("aries", "mars", None, "pisces")
    assert partial_sun["status"] == "partial"
    assert partial_sun["unknown_components"] == ["sun_sign"]
    assert partial_sun["tally"] is None
    assert partial_sun["humor"] is None
    Temperament.model_validate(partial_sun)

    partial_moon = build_temperament("aries", "mars", "leo", None)
    assert partial_moon["status"] == "partial"
    assert partial_moon["unknown_components"] == ["moon_sign"]
    Temperament.model_validate(partial_moon)


def test_core_chart_place_provenance_and_batch_preservation() -> None:
    import fatebridge

    city_chart = fatebridge.run(
        "astrology_chart",
        {
            "birth_year": 1993,
            "birth_month": 12,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "北京",
        },
    )
    city_person = city_chart["person_info"]
    assert city_person["coordinate_source"] == "birth_place"
    assert city_person["timezone_source"] == "birth_place"
    assert city_person["place_resolution"] == {
        "resolved_name": "北京",
        "precision": "municipality",
        "match_source": "exact_alias",
    }

    prov_chart = fatebridge.run(
        "astrology_chart",
        {
            "birth_year": 1993,
            "birth_month": 12,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "江苏省未收录地点",
        },
    )
    prov_person = prov_chart["person_info"]
    assert prov_person["coordinate_source"] == "birth_place"
    assert prov_person["place_resolution"]["resolved_name"] == "江苏"
    assert prov_person["place_resolution"]["precision"] == "province"
    assert prov_person["place_resolution"]["match_source"] == "province_fallback"
    assert "advisory" in prov_person["place_resolution"]

    explicit_chart = fatebridge.run(
        "astrology_chart",
        {
            "birth_year": 1993,
            "birth_month": 12,
            "birth_day": 15,
            "birth_hour": 10,
            "birth_minute": 30,
            "birth_place": "河北",
            "birth_longitude": 114.5149,
            "birth_latitude": 38.0428,
            "birth_timezone": "Asia/Shanghai",
        },
    )
    explicit_person = explicit_chart["person_info"]
    assert explicit_person["coordinate_source"] == "explicit"
    assert explicit_person["timezone_source"] == "birth_timezone"
    assert "place_resolution" not in explicit_person

    batch_out = fatebridge.batch(
        [
            {
                "id": "natal",
                "tool": "astrology_chart",
                "subject": "p1",
                "fields": ["person_info"],
            }
        ],
        subjects={
            "p1": {
                "birth_year": 1993,
                "birth_month": 12,
                "birth_day": 15,
                "birth_hour": 10,
                "birth_minute": 30,
                "birth_place": "河北",
            }
        },
    )
    assert batch_out["succeeded"] == 1, batch_out
    batch_person = batch_out["results"][0]["result"]["person_info"]
    assert batch_person["coordinate_source"] == "birth_place"
    assert batch_person["timezone_source"] == "birth_place"
    assert batch_person["place_resolution"]["resolved_name"] == "河北"
    assert batch_person["place_resolution"]["precision"] == "province"
    assert "advisory" in batch_person["place_resolution"]
