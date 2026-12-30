"""Consolidated Heluo hexagram tables, text collations, and O(1) line lookups."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from fatebridge.utils.data import EARTHLY_BRANCHES, HEAVENLY_STEMS, load_package_json
from fatebridge.utils.errors import NumerologySourceError

TRIGRAM_BITS: dict[str, list[int]] = {
    "乾": [1, 1, 1],
    "兌": [1, 1, 0],
    "離": [1, 0, 1],
    "震": [1, 0, 0],
    "巽": [0, 1, 1],
    "坎": [0, 1, 0],
    "艮": [0, 0, 1],
    "坤": [0, 0, 0],
}

GAN = HEAVENLY_STEMS
ZHI = EARTHLY_BRANCHES

NATURAL: dict[str, str] = {
    "天": "乾",
    "地": "坤",
    "水": "坎",
    "火": "離",
    "雷": "震",
    "山": "艮",
    "風": "巽",
    "澤": "兌",
}

LINE_POSITION_LABELS = ["初", "二", "三", "四", "五", "上"]

_HELUO_DATA_DIR = Path(__file__).resolve().parents[2] / "data" / "heluo"
DATA_PATH = _HELUO_DATA_DIR / "heluoTiaowen.json"
COLLATION_PATH = _HELUO_DATA_DIR / "yaoci-collation-v1.json"
COMMENTARY_PATH = _HELUO_DATA_DIR / "commentary-collation-v1.json"
POEM_COLLATION_PATH = _HELUO_DATA_DIR / "poem-collation-v1.json"

COMMENTARY_HEXAGRAMS = (
    "乾為天",
    "坤為地",
    "水雷屯",
    "山水蒙",
    "水天需",
    "天水訟",
    "地水師",
    "水地比",
    "風天小畜",
    "天澤履",
    "地天泰",
    "天地否",
    "天火同人",
    "火天大有",
    "地山謙",
    "雷地豫",
    "澤雷隨",
    "山風蠱",
    "地澤臨",
    "風地觀",
    "火雷噬嗑",
    "山火賁",
    "山地剝",
    "地雷復",
    "天雷無妄",
    "山天大畜",
)
HEADER_HEXAGRAMS = COMMENTARY_HEXAGRAMS
SECTION_LAYOUT_EXCEPTIONS = {
    ("風天小畜", 3): ["opening", "xie", "annual"],
}

_HELUO_COMMENTARY_XREF: dict[str, Any] = cast(
    dict[str, Any],
    load_package_json("reference", "heluo_commentary_xref.json"),
)
POEM_LAYOUTS: dict[str, tuple[tuple[int, tuple[int, ...]], ...]] = {
    k: tuple((int(line_no), tuple(int(c) for c in segs)) for line_no, segs in rows)
    for k, rows in _HELUO_COMMENTARY_XREF["poem_layouts"].items()
}

_COMMENTARY_XREF_SOURCES: dict[tuple[str, int], dict[str, Any]] = {
    (str(item["key"][0]), int(item["key"][1])): dict(item["value"])
    for item in _HELUO_COMMENTARY_XREF["commentary_xref_sources"]
}


@lru_cache(maxsize=1)
def _tiaowen() -> dict[str, Any]:
    with DATA_PATH.open(encoding="utf-8") as handle:
        return cast(dict[str, Any], json.load(handle))


@lru_cache(maxsize=1)
def _gua_tables() -> tuple[dict[str, dict[str, str]], dict[str, str], dict[str, int]]:
    """Build bidirectional lookup tables between trigrams, names, and Wang Bi index."""
    name_to_tri: dict[str, dict[str, str]] = {}
    tri_to_name: dict[str, str] = {}
    name_index: dict[str, int] = {}
    for name, payload in _tiaowen().items():
        if name[1] == "為":
            up = low = name[0]
        else:
            up = NATURAL.get(name[0], "")
            low = NATURAL.get(name[1], "")
        if up in TRIGRAM_BITS and low in TRIGRAM_BITS:
            name_to_tri[name] = {"up": up, "low": low}
            tri_to_name[f"{up}|{low}"] = name
            name_index[name] = payload["index"]
    return name_to_tri, tri_to_name, name_index


def _gua_name(up: str, low: str) -> str:
    return _gua_tables()[1].get(f"{up}|{low}", "")


def gua_lines(up: str, low: str) -> list[int]:
    """Six line bits (bottom-to-top 1..6) = lower trigram + upper trigram."""
    return [*TRIGRAM_BITS[low], *TRIGRAM_BITS[up]]


def lines_to_gua(lines: list[int]) -> dict[str, str]:
    low = next(
        (t for t, b in TRIGRAM_BITS.items() if all(b[i] == lines[i] for i in range(3))),
        "",
    )
    up = next(
        (
            t
            for t, b in TRIGRAM_BITS.items()
            if all(b[i] == lines[i + 3] for i in range(3))
        ),
        "",
    )
    return {"up": up, "low": low, "name": _gua_name(up, low)}


def _trigram_of(bits: list[int]) -> str:
    return next(
        (t for t, b in TRIGRAM_BITS.items() if all(b[i] == bits[i] for i in range(3))),
        "",
    )


def _source_identity(
    data: dict[str, Any], corpus: str, version: str, total_key: str
) -> None:
    if (
        not isinstance(data, dict)
        or data["corpus_id"] != corpus
        or data["version"] != version
        or type(data[total_key]) is not int
        or data[total_key] != 384
    ):
        raise ValueError("所选河洛文本来源身份不一致。")
    for key in ("review_status", "scope", "transcription_policy"):
        if not isinstance(data[key], str) or not data[key].strip():
            raise ValueError("河洛文本来源元数据缺失。")


def _entry_keys(data: dict[str, Any], hexagrams: tuple[str, ...]) -> None:
    if not isinstance(data["entries"], list):
        raise ValueError("河洛文本索引必须为条目列表。")
    keys = [(e["hexagram"], e["line"]) for e in data["entries"]]
    expected = {(g, p) for g in hexagrams for p in range(1, 7)}
    if (
        len(keys) != len(expected)
        or set(keys) != expected
        or any(type(p) is not int for _, p in keys)
    ):
        raise ValueError("已核河洛文本索引缺项、重复或爻位无效。")


@lru_cache(maxsize=1)
def _collation() -> tuple[dict[str, Any], dict[tuple[str, int], dict[str, Any]]]:
    try:
        data: dict[str, Any] = json.loads(COLLATION_PATH.read_bytes())
        _source_identity(
            data, "heluo_nlc_yaoci_headers_v16", "16.0.0", "total_line_headers"
        )
        _entry_keys(data, HEADER_HEXAGRAMS)
        index: dict[tuple[str, int], dict[str, Any]] = {}
        for entry in data["entries"]:
            if (
                type(entry["pdf_page"]) is not int
                or entry["pdf_page"] not in range(1, 280)
                or not isinstance(entry["yaoci"], str)
                or not entry["yaoci"].strip()
            ):
                raise ValueError("河洛爻辞缺原页或正文。")
            index[(entry["hexagram"], entry["line"])] = entry
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise NumerologySourceError("invalid_heluo_header_collation") from exc
    return data, index


@lru_cache(maxsize=1)
def _commentary_collation() -> (
    tuple[dict[str, Any], dict[tuple[str, int], dict[str, Any]]]
):
    try:
        data: dict[str, Any] = json.loads(COMMENTARY_PATH.read_bytes())
        _source_identity(
            data, "heluo_nlc_line_commentary_v19", "19.0.0", "total_line_commentaries"
        )
        _entry_keys(data, COMMENTARY_HEXAGRAMS)
        labels = {
            "opening": None,
            "xie": "葉者",
            "buxie": "不葉者",
            "female": "若是女命",
            "annual": "歲運逢之",
        }
        ye_set = {
            "澤雷隨",
            "山風蠱",
            "地澤臨",
            "風地觀",
            "火雷噬嗑",
            "山火賁",
            "山地剝",
            "地雷復",
            "天雷無妄",
            "山天大畜",
        }
        index: dict[tuple[str, int], dict[str, Any]] = {}
        for entry in data["entries"]:
            entry_labels = {
                **labels,
                **(
                    {"xie": "叶者", "buxie": "不叶者"}
                    if entry["hexagram"] in ye_set
                    else {}
                ),
            }
            sections = entry["sections"]
            ids = [s["section_id"] for s in sections]
            pages = entry["pdf_pages"]
            layouts = (
                (SECTION_LAYOUT_EXCEPTIONS[(entry["hexagram"], entry["line"])],)
                if (entry["hexagram"], entry["line"]) in SECTION_LAYOUT_EXCEPTIONS
                else (
                    ["opening", "xie", "buxie", "annual"],
                    ["opening", "xie", "buxie", "female", "annual"],
                )
            )
            if (
                ids not in layouts
                or not isinstance(pages, list)
                or not pages
                or any(type(p) is not int or p not in range(1, 280) for p in pages)
                or pages != sorted(set(pages))
                or any(
                    not isinstance(s["text"], str)
                    or not s["text"].strip()
                    or s["condition_label"] != entry_labels[s["section_id"]]
                    for s in sections
                )
                or not isinstance(entry["reading_notes"], list)
                or any(
                    not isinstance(n, str) or not n.strip()
                    for n in entry["reading_notes"]
                )
            ):
                raise ValueError("河洛注文缺原页、段落或条件标签不一致。")
            index[(entry["hexagram"], entry["line"])] = entry
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise NumerologySourceError("invalid_heluo_commentary_collation") from exc
    return data, index


@lru_cache(maxsize=1)
def _poem_collation() -> tuple[dict[str, Any], dict[tuple[str, int], dict[str, Any]]]:
    try:
        data: dict[str, Any] = json.loads(POEM_COLLATION_PATH.read_bytes())
        if (
            data["corpus_id"] != "heluo_nlc_volume3_line_poems_v2"
            or data["version"] != "2.6.0"
            or type(data["source_pdf_pages"]) is not int
            or data["source_pdf_pages"] != 154
            or type(data["total_line_poem_groups"]) is not int
            or data["total_line_poem_groups"] != 384
            or not isinstance(data["entries"], list)
            or len(data["entries"]) != 6 * len(POEM_LAYOUTS)
        ):
            raise ValueError("河洛卷三诗诀来源或覆盖范围不符。")
        expected = [
            (gua, pos, heading, text_pages)
            for gua, rows in POEM_LAYOUTS.items()
            for pos, (heading, text_pages) in enumerate(rows, 1)
        ]
        index: dict[tuple[str, int], dict[str, Any]] = {}
        for entry, (gua, pos, heading, text_pages) in zip(
            data["entries"], expected, strict=True
        ):
            pages = sorted({heading, *text_pages})
            if (
                entry["hexagram"] != gua
                or type(entry["line"]) is not int
                or entry["line"] != pos
                or type(entry["heading_pdf_page"]) is not int
                or entry["heading_pdf_page"] != heading
                or entry["pdf_pages"] != pages
                or not isinstance(entry["poems"], list)
                or len(entry["poems"]) != len(text_pages)
            ):
                raise ValueError("河洛诗诀分组或页界不符。")
            for idx, poem in enumerate(entry["poems"], 1):
                label = None if idx == 1 else ("其二" if idx == 2 else "其三")
                if (
                    type(poem["index"]) is not int
                    or poem["index"] != idx
                    or poem["printed_label"] != label
                    or poem["pdf_pages"] != [text_pages[idx - 1]]
                    or not isinstance(poem["text"], str)
                    or not poem["text"].strip()
                ):
                    raise ValueError("河洛诗诀字序、首序或原页缺失。")
                if gua != "乾為天" and (
                    not isinstance(poem["printed_clauses"], list)
                    or poem["printed_clauses"]
                    != [s for s in re.split("[，。]", poem["text"]) if s]
                ):
                    raise ValueError("河洛诗诀转录句读与所录原印边界不符。")
            index[(gua, pos)] = entry
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise NumerologySourceError("invalid_heluo_poem_collation") from exc
    return data, index


def poem_collation_summary() -> dict[str, Any]:
    data, _ = _poem_collation()
    count = len(data["entries"])
    return {
        **{
            k: data[k]
            for k in (
                "corpus_id",
                "version",
                "source_title",
                "source_pdf_pages",
                "catalog_publication_date",
                "review_status",
                "scope",
                "transcription_policy",
                "selection_policy",
                "total_line_poem_groups",
            )
        },
        "collated_line_poem_groups": count,
        "covered_hexagrams": list(POEM_LAYOUTS),
        "pending_line_poem_groups": data["total_line_poem_groups"] - count,
        "collated_individual_poems": sum(len(e["poems"]) for e in data["entries"]),
        "total_individual_poems": None,
        "automatic_poem_selection": False,
    }


def poems_for_line(gua: str, pos: int) -> dict[str, Any] | None:
    _, index = _poem_collation()
    entry = index.get((gua, pos))
    return deepcopy(entry) if entry is not None else None


def apply_poems(
    gua: str, pos: int, result: dict[str, Any], provenance: dict[str, Any]
) -> None:
    entry = poems_for_line(gua, pos)
    if entry is None:
        return
    summary = poem_collation_summary()
    inherited = result["shige"]
    first, _, _ = inherited.partition("\n")
    provenance.update(
        poem_status="source_poems_visually_collated",
        poem_corpus_id=summary["corpus_id"],
        poem_review_status=summary["review_status"],
        poem_transcription_policy=summary["transcription_policy"],
        poem_pdf_pages=entry["pdf_pages"],
        poem_heading_pdf_page=entry["heading_pdf_page"],
        inherited_shige=inherited,
    )
    if "heading_text" in entry:
        provenance["poem_heading_text"] = entry["heading_text"]
    result["poem_sections"] = [dict(p, applicability=None) for p in entry["poems"]]
    result["shige"] = "\n".join(p["text"] for p in entry["poems"])
    result["poem_selection"] = {
        "status": "all_printed_poems_retained",
        "selected_poem_indices": [],
        "automatic_selection": False,
        "reason": summary["selection_policy"],
    }
    result["inherited_xiang_reference"] = {
        "text": first if first.startswith("象曰") else None,
        "status": "inherited_reference_specific_source_unverified_by_poem_witness",
    }


def _commentary_cross_references(entry: dict[str, Any]) -> list[dict[str, Any]]:
    source = _COMMENTARY_XREF_SOURCES.get((entry["hexagram"], entry["line"]))
    if source is None:
        return []
    pos = entry["line"]
    before = gua_lines(source["up"], source["low"])
    after = before[:]
    after[pos - 1] = 1 - after[pos - 1]
    target = lines_to_gua(after)["name"]
    section = next(
        (
            s
            for s in entry["sections"]
            if s["section_id"] == source.get("section", "annual")
        ),
        None,
    )
    if (
        section is None
        or source["quote"] not in section["text"]
        or ("context" in source and source["context"] not in section["text"])
        or ("label" in source and section["condition_label"] != source["label"])
        or before != source["before"]
        or after != source["after"]
        or lines_to_gua(before)["name"] != entry["hexagram"]
        or target != source["target"]
    ):
        raise NumerologySourceError("invalid_heluo_commentary_collation")
    return [
        {
            "source_hexagram": entry["hexagram"],
            "source_line": pos,
            "source_lines": before,
            "source_quote": source["quote"],
            **(
                {
                    "source_section_id": source["section"],
                    "source_condition_label": source["label"],
                }
                if "section" in source
                else {}
            ),
            "condition_text": source["condition"],
            "operator": "single_line_flip_without_trigram_swap",
            "target_hexagram": target,
            "target_line": source.get("target_line", pos),
            "target_lines": after,
            "target_quote": source["target_quote"],
            "target_quote_basis": source["basis"],
            **(
                {
                    "source_context_text": source["context"],
                    "target_line_source_status": "not_printed",
                }
                if "context" in source
                else {}
            ),
            **(
                {"target_line_source_status": "printed"}
                if source.get("target_line_printed")
                else {}
            ),
            "pdf_pages": source.get("pages", [source["page"]])[:],
            "applicability": None,
            "automatic_application": False,
            "replaces_chart": False,
        }
    ]


def _apply_commentary(
    gua: str, pos: int, result: dict[str, Any], provenance: dict[str, Any]
) -> None:
    data, index = _commentary_collation()
    entry = index.get((gua, pos))
    if entry is None:
        return
    sections = deepcopy(entry["sections"])
    for section in sections:
        section["applicability"] = None
    provenance.update(
        commentary_status="source_commentary_visually_collated",
        commentary_corpus_id=data["corpus_id"],
        inherited_detail=result["detail"],
        commentary_pdf_pages=entry["pdf_pages"][:],
        commentary_review_status=entry.get("review_status", data["review_status"]),
        commentary_transcription_policy=data["transcription_policy"],
        commentary_reading_notes=entry["reading_notes"][:],
        poem_presence_in_reviewed_sections=False,
    )
    result["detail"] = "".join(s["text"] for s in sections)
    result["commentary_sections"] = sections
    result["commentary_branch_selection"] = {
        "status": "not_evaluated",
        "selected_section_ids": [],
        "reason": "段落边界为编辑标注；葉否、陽月、陰命及嵌套条件未综合裁定，judge.xie不能代选。歲運段不自动作为本命断语。",
    }
    if gua in {
        "澤雷隨",
        "山風蠱",
        "地澤臨",
        "風地觀",
        "火雷噬嗑",
        "山火賁",
        "山地剝",
        "地雷復",
        "天雷無妄",
        "山天大畜",
    }:
        result["commentary_branch_selection"][
            "reason"
        ] += "本卦保留原印叶字，不機械改作葉；字形保存不選定命局叶否。"
    if (gua, pos) in SECTION_LAYOUT_EXCEPTIONS:
        result["commentary_branch_selection"][
            "condition_labels_not_separately_printed"
        ] = ["不葉者"]
        result["commentary_branch_selection"][
            "reason"
        ] += "本爻原段未單列不葉者；未印標籤不表示條件為false，亦不將葉者段全判為吉。"
    references = _commentary_cross_references(entry)
    if references:
        result["commentary_cross_references"] = references


def collated_line(gua: str, pos: int, inherited: dict[str, Any]) -> dict[str, Any]:
    result = deepcopy(inherited)
    data, index = _collation()
    entry = index.get((gua, pos))
    provenance: dict[str, Any] = {
        "yaoci_status": "inherited_transcription_collation_pending",
        "commentary_status": "inherited_transcription_collation_pending",
        "poem_status": "inherited_poem_source_unverified",
        "verdict_status": "inherited_summary_not_source_branch_judgment",
        "automatic_branch_selection": False,
    }
    if entry is not None:
        result["yaoci"] = entry["yaoci"]
        provenance.update(
            yaoci_status="source_header_visually_collated",
            corpus_id=data["corpus_id"],
            inherited_yaoci=inherited["yaoci"],
            pdf_page=entry["pdf_page"],
            review_status=entry.get("review_status", data["review_status"]),
            transcription_policy=data["transcription_policy"],
        )
        if "reading_notes" in entry:
            provenance["header_reading_notes"] = deepcopy(entry["reading_notes"])
    _apply_commentary(gua, pos, result, provenance)
    apply_poems(gua, pos, result, provenance)
    result["text_provenance"] = provenance
    return result


def yao_text(gua_name: str, pos: int) -> dict[str, Any] | None:
    """Return collated line commentary and verse for ``(gua_name, pos)``."""
    g = _tiaowen().get(gua_name)
    if not g or not g.get("yao", {}).get(str(pos)):
        return None
    return collated_line(gua_name, pos, g["yao"][str(pos)])


def yao_name(lines: list[int], pos: int) -> str:
    yang = lines[pos - 1] == 1
    if pos == 1:
        return f"初{'九' if yang else '六'}"
    if pos == 6:
        return f"上{'九' if yang else '六'}"
    return f"{'九' if yang else '六'}{LINE_POSITION_LABELS[pos - 1]}"
