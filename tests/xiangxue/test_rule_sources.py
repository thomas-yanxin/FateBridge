"""Offline checks against identified editions and the published rule tables."""

from __future__ import annotations

from fatebridge.core.xiangxue.data import load_face_rules, load_palm_rules


def test_face_quotations_follow_yishu_dian_631_revision_1942594() -> None:
    rules = load_face_rules()
    source = "s1_shenxiang_quanbian"
    assert rules["sources"][source]["url"].endswith("/第631卷")
    assert "1942594" in rules["sources"][source]["edition_or_collection"]
    for section in ("annual_age_sites", "thirteen_axis_sites"):
        assert all(row["source_ids"] == [source] for row in rules[section])

    # 十三部位总歌, entries 5, 8 and 13. Preserve 壍 as printed in the transcription.
    quotes = {
        row["name_zh"]: row["verse_quote"] for row in rules["thirteen_axis_sites"]
    }
    assert quotes["印堂"] == "第五印堂交锁里，左目蚕室林中起"
    assert quotes["寿上"] == "第八寿上甲匮依，归来堂上正面时"
    assert quotes["地阁"] == "十三地阁下舍随，奴仆碓磨坑壍危"

    shapes = rules["five_element_face_shapes"]
    assert "金形带木，斲削方成" in shapes["metal"]["caution_pair_zh"]
    assert "木形多金，一生剥落" in shapes["wood"]["caution_pair_zh"]
    assert "火局遇木，鸢肩腾上" in shapes["fire"]["favorable_pair_zh"]


def test_palace_numbering_and_seasonal_sources_are_distinct() -> None:
    rules = load_face_rules()
    variants = rules["twelfth_palace_variants"]
    assert "十二相貌" in variants["appearance_palace"]["school_note_zh"]
    parent = variants["parent_palace"]
    assert "父母宫论" in parent["school_note_zh"]
    assert parent["evidence_type"] == "project_convention"
    assert parent["source_ids"] == ["s1_shenxiang_quanbian"]
    assert {"s5_sanming_tonghui", "s6_xieji_bianfang"}.issubset(
        rules["complexion_rules"]["source_ids"]
    )
    color = rules["rule_provenance"]["complexion_rules"]
    assert color["quotation_source_ids"] == ["s1_shenxiang_quanbian"]
    for group in ("five_officials", "five_mountains", "four_rivers"):
        for row in rules[group].values():
            assert row["source_ids"] == ["s7_shenxiang_quanbian_two"]


def test_palm_timing_sources_distinguish_legacy_ids_and_editions() -> None:
    rules = load_palm_rules()
    cheiro = rules["sources"]["p4_cheiro_1897"]
    benham = rules["sources"]["p5_benham_1900"]
    assert "1898" in cheiro["edition_or_collection"]
    assert "第九版" in cheiro["edition_or_collection"]
    assert "图21" in benham["scope"]
    assert "Age-As-Indicated-On-The-Lines-Continued" in benham["url"]
    for source in (cheiro, benham):
        assert "历史标识" in source["edition_or_collection"]

    tables = rules["line_timing_anchors"]
    crossings = tables["benham_saturn_crossings"]
    assert crossings["evidence_type"] == "paraphrase"
    assert crossings["source_ids"] == ["p5_benham_1900"]
    assert crossings["ages"] == [0, 30, 45, 70]
    assert crossings["age_band_plus_minus"] is None
    for key, radius in (
        ("cheiro_benham_anchors", 3),
        ("traditional_chinese_sancai", 4),
    ):
        row = tables[key]
        assert row["evidence_type"] == "project_convention"
        assert row["age_band_plus_minus"] == radius
        assert "项目" in row["disclaimer_zh"]
        assert f"±{radius}" in row["disclaimer_zh"]
    assert "Benham" in tables["cheiro_benham_anchors"]["disclaimer_zh"]


def test_palm_regions_distinguish_the_text_from_western_equivalents() -> None:
    rules = load_palm_rules()
    regions = rules["palm_trigrams_and_mounts"]
    # 根基所属 in vol. 640 gives 子丑 for 坎 and assigns 子息 to 兑.
    assert regions["kan"]["earthly_branches_zh"] == "子丑"
    assert "子息" in regions["dui"]["domain_zh"]
    assert "父母" in regions["kun"]["domain_zh"]
    assert "子女" not in regions["kun"]["domain_zh"]
    assert regions["qian"]["western_mount_id"] == "luna"
    alt = rules["trigram_layout_variants"]["kan_wrist_qian_radial"]["overrides"]
    assert alt["qian"]["western_mount_id"] == "neptune"
    assert (
        alt["qian"]["western_mount_zh"]
        == regions["kan"]["western_mount_zh"]
        == "海王星丘"
    )
    assert (
        alt["gen"]["western_mount_zh"] == regions["gen"]["western_mount_zh"] == "金星丘"
    )


def test_palm_patterns_do_not_cite_unverified_books() -> None:
    rules = load_palm_rules()
    for section in (
        "compound_patterns",
        "fingerprint_whorl_table",
        "western_four_element_hands",
        "chinese_five_element_hands",
    ):
        for row in rules[section].values():
            assert row["source_ids"] == []
            assert row["evidence_type"] == "project_convention"
    assert "弓纹" not in rules["fingerprint_whorl_table"]["0"]["structural_summary_zh"]
    assert (
        rules["sources"]["p6_gettings_1965"]["license_or_status"]
        == "bibliographic_reference_only"
    )
    for section in (
        "palm_trigrams_and_mounts",
        "western_four_element_thresholds",
        "chinese_five_element_hands",
    ):
        assert (
            rules["rule_provenance"][section]["evidence_type"] == "project_convention"
        )


def test_all_rule_groups_have_locators_and_resolvable_sources() -> None:
    for rules in (load_face_rules(), load_palm_rules()):
        groups = set(rules) - {
            "bundle_version",
            "ruleset_id",
            "sources",
            "rule_provenance",
        }
        provenance = rules["rule_provenance"]
        assert groups <= provenance.keys()
        for record in provenance.values():
            assert record["evidence_type"] in {
                "quotation",
                "paraphrase",
                "project_convention",
            }
            assert record["locator_zh"] and record["note_zh"]
            assert set(record["source_ids"]) <= rules["sources"].keys()
            if record["evidence_type"] != "project_convention":
                assert record["source_ids"]
