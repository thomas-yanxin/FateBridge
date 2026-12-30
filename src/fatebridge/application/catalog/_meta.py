"""Load static catalog text and OmitView definitions from packaged JSON."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, cast

from fatebridge.application.tool_spec import OmitView
from fatebridge.utils.data import load_package_json

if TYPE_CHECKING:
    from pydantic import BaseModel

_OmitPred = Callable[["BaseModel"], bool]
_PayloadPred = Callable[[Mapping[str, object]], bool]


def _raw_meta() -> dict[str, dict[str, object]]:
    return cast(
        dict[str, dict[str, object]],
        load_package_json("reference", "tool_catalog_meta.json"),
    )


def catalog_meta_fields(name: str) -> tuple[str, str, tuple[str, ...]]:
    """Return `(summary, operation_label_zh, keywords)` for one catalog tool."""
    entry = _raw_meta()[name]
    return (
        cast(str, entry["summary"]),
        cast(str, entry["operation_label_zh"]),
        tuple(cast(list[str], entry["keywords"])),
    )


def catalog_omit_views(
    name: str,
    *,
    unomit_when: Mapping[str, _OmitPred] | None = None,
    omit_when: Mapping[str, _OmitPred] | None = None,
    unomit_when_payload: Mapping[str, _PayloadPred] | None = None,
) -> dict[str, OmitView]:
    """Build `OmitView` mapping from packaged JSON plus optional dynamic predicates."""
    raw_views = cast(dict[str, dict[str, object]], _raw_meta()[name]["omit_views"])
    u_map = unomit_when or {}
    o_map = omit_when or {}
    p_map = unomit_when_payload or {}
    return {
        view_name: OmitView(
            paths=tuple(cast(list[str], view_data["paths"])),
            purpose=cast(str, view_data["purpose"]),
            unomit_when=u_map.get(view_name),
            omit_when=o_map.get(view_name),
            unomit_when_payload=p_map.get(view_name),
        )
        for view_name, view_data in raw_views.items()
    }
