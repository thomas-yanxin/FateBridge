"""Six complete source parents, bounded edges and actual transport delivery."""

import pytest

from fatebridge.core.heluo.texts import yao_text
from tests.support.transports import rest as shared_rest

rest = shared_rest


@pytest.fixture(autouse=True)
def actual_calendar(monkeypatch):
    monkeypatch.setenv("FATEBRIDGE_SOLAR_TERM_MODEL", "auto")
    monkeypatch.delenv("FATEBRIDGE_JPL_FILE", raising=False)


def test_annual_dayu_reference_keeps_whole_parent_and_does_not_invent_a_line() -> None:
    t = yao_text("山火賁", 2)
    r = t["commentary_cross_references"][0]
    assert r["target_hexagram"] == "山天大畜" and r["target_line"] is None
    assert r["target_line_source_status"] == "not_printed"
    assert (
        r["source_section_id"] == "annual" and r["source_condition_label"] == "歲運逢之"
    )
    assert r["source_context_text"] == t["commentary_sections"][-1]["text"]
    assert (
        r["applicability"] is None
        and r["automatic_application"] is r["replaces_chart"] is False
    )
    assert r["target_lines"] == [1, 1, 1, 0, 0, 1]
