"""Ziwei timing scopes, active childhood limit, and batch horizons."""

import pytest

from fatebridge.core.ziwei.calendar import (
    build_ziwei_analysis_seed,
    build_ziwei_person_seed,
)
from fatebridge.core.ziwei.chart import build_ziwei_chart
from fatebridge.core.ziwei.horoscope import build_ziwei_horoscope
from fatebridge.core.ziwei.tables import ZIWEI_SIHUA_RULES
from fatebridge.utils.birth_input import create_person_info

SCOPES = ["decadal", "minor_limit", "yearly", "monthly", "daily", "hourly"]
BIRTH = dict(birth_year=1994, birth_month=8, birth_day=23, birth_hour=14, gender="male")
TARGET = dict(year=2026, month=6, day=19, hour=14)


def _horoscope_for(birth, target, *, day_divide="current", **kwargs):
    person = create_person_info(**birth)
    natal_seed = build_ziwei_person_seed(person)
    chart = build_ziwei_chart(
        natal_seed, person.gender or "unknown", day_divide=day_divide
    )
    target_seed = build_ziwei_analysis_seed(
        analysis_year=target["year"],
        analysis_month=target["month"],
        analysis_day=target["day"],
        analysis_hour=target["hour"],
    )
    return build_ziwei_horoscope(
        birth_seed=natal_seed,
        chart=chart,
        gender=person.gender or "unknown",
        target_seed=target_seed,
        **kwargs,
    )


def test_horoscope_has_six_scopes_with_expected_shape() -> None:
    h = _horoscope_for(BIRTH, TARGET)
    assert h["engine"] == "fatebridge-offline"
    assert h["nominal_age"] == 2026 - 1994 + 1
    assert h["doujun_branch"]
    got = h["scopes"]
    assert list(got.keys()) == SCOPES
    for scope_key, s in got.items():
        assert s["scope"] == scope_key
        assert 0 <= s["branch_index"] <= 11
        assert set(s["mutagen"].keys()) == {"lu", "quan", "ke", "ji"}


def test_liunian_branch_matches_year_pillar_and_mutagen_from_year_stem() -> None:
    target_seed = build_ziwei_analysis_seed(
        analysis_year=2026, analysis_month=6, analysis_day=19, analysis_hour=14
    )
    year_stem, year_branch = target_seed.pillars["year"]
    h = _horoscope_for(BIRTH, TARGET)
    liunian = h["scopes"]["yearly"]
    assert liunian["branch"] == year_branch
    assert liunian["stem"] == year_stem
    assert liunian["mutagen"] == dict(ZIWEI_SIHUA_RULES[year_stem])


@pytest.mark.parametrize(
    "day_divide,stem,year_branch,jiangxing_branch",
    [("current", "丙", "午", "午"), ("forward", "丁", "未", "卯")],
)
def test_annual_cycles_follow_the_target_lunar_year_at_late_zi(
    day_divide, stem, year_branch, jiangxing_branch
) -> None:
    target = dict(year=2027, month=2, day=5, hour=23)
    h = _horoscope_for(BIRTH, target, day_divide=day_divide)
    annual = h["scopes"]["yearly"]
    assert (annual["stem"], annual["branch"]) == (stem, year_branch)
    assert h["annual_cycles"]["year_branch"] == year_branch
    assert h["annual_cycles"]["suiqian"]["positions"][0] == {
        "name": "岁建",
        "branch": year_branch,
    }
    assert h["annual_cycles"]["jiangqian"]["positions"][0] == {
        "name": "将星",
        "branch": jiangxing_branch,
    }


def test_daxian_palace_age_range_contains_nominal_age() -> None:
    person = create_person_info(**BIRTH)
    natal_seed = build_ziwei_person_seed(person)
    chart = build_ziwei_chart(natal_seed, "male")
    h = _horoscope_for(BIRTH, TARGET)
    daxian = h["scopes"]["decadal"]
    palace = next(p for p in chart["palaces"] if p["palace_branch"] == daxian["branch"])
    lo, hi = (int(x) for x in palace["daxian"].split("~"))
    assert lo <= h["nominal_age"] <= hi


def test_active_childhood_limit_and_batch_horizons() -> None:
    # Ages 1..6 map to 命/财/疾/夫/福/官
    expected = ("命宫", "财帛宫", "疾厄宫", "夫妻宫", "福德宫", "官禄宫")
    for offset, palace_name in enumerate(expected):
        h = _horoscope_for(BIRTH, dict(year=1994 + offset, month=9, day=1, hour=12))
        cl = h["childhood_limit"]
        assert cl["status"] == "active"
        assert cl["nominal_age"] == offset + 1
        assert cl["natal_palace_name"] == palace_name
        assert set(cl["mutagen"]) == {"lu", "quan", "ke", "ji"}
        assert len(cl["mutagen_natal_links"]) == 4

    h_batch = _horoscope_for(
        BIRTH,
        TARGET,
        include_decadal_list=True,
        include_yearly_list=True,
        include_monthly_list=True,
    )
    assert len(h_batch["decadal_list"]) == 12
    assert len(h_batch["yearly_list"]) == 10
    assert len(h_batch["monthly_list"]) == 12
