"""出生地解析精度回归：省级中心点回退时须显式提示，市县级/显式经度不提示。

「江苏省南通市海安市」这类县级地名不在离线地名表中，会回退匹配到省份「江苏」，
用省级中心点经度（119.42°，与海安实际 ~120.47° 相差约 1°≈4 分钟）做真太阳时
校正。此前这一省级近似被当成精确结果静默使用；现要求在 time_adjustment 中给出
resolution_advisory，提示调用方改传 birth_longitude。

均为纯字符串/历法判断，跨平台确定，无需 golden 字节锁。
"""

from fatebridge.core.solar_time import normalize_birth_time
from fatebridge.utils.birth_input import PersonInfo
from fatebridge.utils.places import resolve_birth_place_context


def _person(**overrides) -> PersonInfo:
    base = dict(
        birth_year=2000,
        birth_month=12,
        birth_day=10,
        birth_hour=9,
        birth_minute=55,
        gender="male",
        use_true_solar_time=True,
    )
    base.update(overrides)
    return PersonInfo(**base)


def test_province_fallback_emits_resolution_advisory() -> None:
    nb = normalize_birth_time(_person(birth_place="江苏省未收录地点"))
    summary = nb.as_dict()
    assert nb.applied is True
    assert summary["resolved_place"] == "江苏"
    assert summary["resolution_level"] == "province"
    advisory = summary.get("resolution_advisory")
    assert advisory is not None
    assert "未收录地点" in advisory
    assert "省级" in advisory
    assert "birth_longitude" in advisory


def test_explicit_longitude_has_no_advisory() -> None:
    nb = normalize_birth_time(
        _person(birth_place="江苏省南通市海安市", birth_longitude=120.47)
    )
    summary = nb.as_dict()
    assert nb.applied is True
    assert summary["longitude_source"] == "birth_longitude"
    assert "resolution_advisory" not in summary


def test_city_level_place_has_no_advisory() -> None:
    nb = normalize_birth_time(_person(birth_place="杭州"))
    summary = nb.as_dict()
    assert summary["resolved_place"] == "杭州"
    assert summary["resolution_level"] == "city"
    assert "resolution_advisory" not in summary


def test_no_true_solar_no_advisory_even_for_uncatalogued_tail() -> None:
    nb = normalize_birth_time(
        _person(birth_place="江苏省南通市海安市", use_true_solar_time=False)
    )
    summary = nb.as_dict()
    assert nb.applied is False
    assert "resolution_advisory" not in summary


def test_haian_resolves_to_county_not_parent_prefecture() -> None:
    for place in ("海安", "海安市", "南通海安", "江苏南通海安", "中国江苏南通海安市"):
        r = resolve_birth_place_context(place)
        assert r.canonical_name == "海安", place
        assert r.level == "county", place
        assert abs(r.longitude - 120.47) < 0.1, place
        assert abs(r.latitude - 32.54) < 0.1, place


def test_nantong_prefecture_alone_still_resolves_to_itself() -> None:
    r = resolve_birth_place_context("南通")
    assert r.canonical_name == "南通"
    assert r.level == "city"


def test_nantong_county_siblings_each_resolve_distinctly() -> None:
    for name in ("如皋", "启东", "海门", "如东"):
        r = resolve_birth_place_context(f"南通{name}")
        assert r.canonical_name == name, name
        assert r.level == "county", name


def test_kaizhou_resolves_to_county_not_chongqing_centroid() -> None:
    for place in (
        "开州区",
        "开州",
        "开县",
        "重庆开州",
        "重庆市开州区",
        "中国重庆市开州区",
    ):
        r = resolve_birth_place_context(place)
        assert r.canonical_name == "开州区", place
        assert r.level == "county", place
        assert abs(r.longitude - 108.393) < 0.1, place
        assert abs(r.latitude - 31.178) < 0.1, place


def test_chongqing_and_its_district_resolve_at_the_requested_level() -> None:
    for place in ("重庆", "重庆市"):
        r = resolve_birth_place_context(place)
        assert r.canonical_name == "重庆", place
        assert r.level == "municipality", place
    assert resolve_birth_place_context("重庆市渝中区").canonical_name == "渝中区"


def test_beijing_tongzhou_not_misresolved_to_jiangsu() -> None:
    r = resolve_birth_place_context("北京通州区")
    assert r.canonical_name == "通州区"
    assert abs(r.longitude - 116.72) < 0.1
    nantong = resolve_birth_place_context("南通通州区")
    assert abs(nantong.longitude - 121.07) < 0.1


def test_haian_no_longer_emits_province_advisory() -> None:
    nb = normalize_birth_time(_person(birth_place="江苏省南通市海安市"))
    summary = nb.as_dict()
    assert summary["resolved_place"] == "海安"
    assert summary["resolution_level"] == "county"
    assert "resolution_advisory" not in summary


def test_resolve_birth_place_context_records_match_source() -> None:
    exact = resolve_birth_place_context("北京")
    assert exact.canonical_name == "北京"
    assert exact.match_source == "exact_alias"

    preferred = resolve_birth_place_context("London")
    assert preferred.canonical_name == "伦敦"
    assert preferred.timezone == "Europe/London"
    assert preferred.match_source == "preferred_alias"

    qualified = resolve_birth_place_context("北京朝阳")
    assert qualified.canonical_name == "朝阳区"
    assert qualified.match_source == "qualified_match"

    province = resolve_birth_place_context("江苏省未收录地点")
    assert province.canonical_name == "江苏"
    assert province.level == "province"
    assert province.match_source == "province_fallback"
