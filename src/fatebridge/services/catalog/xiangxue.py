"""Xiangxue (physiognomy & palmistry) tool declarations."""

from __future__ import annotations

from functools import partial
from importlib import import_module
from typing import TYPE_CHECKING, cast

from fatebridge.application.bindings import bind_request, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    BatchInputPolicy,
    OmitView,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel


def _load_xiangxue_model(attr_name: str) -> type[BaseModel]:
    model = getattr(import_module("fatebridge.core.xiangxue.models"), attr_name)
    return cast("type[BaseModel]", model)


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="face_reading",
        bind=bind_request(
            service_ref("fatebridge.services.xiangxue", "calculate_face_reading")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.xiangxue.models", "FaceReadingRequest"
        ),
        output_model_loader=partial(_load_xiangxue_model, "FaceReadingOutput"),
        summary="面相确定性规则计算：百岁流年部位、三停比例、五形/十字面型、十二宫五岳四渎五官与节气四时气色，输出典籍出处与流派分歧。",
        operation_label_zh="面相规则计算",
        tradition="physiognomy",
        epistemic_class="symbolic_divination",
        intent=("natal", "reference"),
        input_modes=(
            "morphological_observation",
            "birth_date_only",
            "reference_lookup",
        ),
        keywords=(
            "面相",
            "相面",
            "相学",
            "麻衣神相",
            "神相全编",
            "柳庄相法",
            "三停",
            "十二宫",
            "十三部位",
            "流年部位",
            "五岳",
            "四渎",
            "五官",
            "气色",
            "五形格局",
            "physiognomy",
            "face_reading",
            "face reading",
        ),
        rest_path="/api/xiangxue/face-reading",
        omit_views={
            "classical_citations": OmitView(
                paths=("classical_citations",),
                purpose="展开各规则命中的典籍原文歌诀与版本出处。",
            ),
            "reference_tables": OmitView(
                paths=("reference_tables",),
                purpose="展开十三部位、十二宫、五岳四渎五官完整参照表。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
    ToolSpec(
        name="palm_reading",
        bind=bind_request(
            service_ref("fatebridge.services.xiangxue", "calculate_palm_reading")
        ),
        request_model_loader=request_model_ref(
            "fatebridge.core.xiangxue.models", "PalmReadingRequest"
        ),
        output_model_loader=partial(_load_xiangxue_model, "PalmReadingOutput"),
        summary="手相确定性规则计算：中西手型（四元素/五行/七型）、掌中八卦九丘对照、三才纹与复合纹、流年定年锚点及十指斗箕，附来源与流派分歧。",
        operation_label_zh="手相规则计算",
        tradition="palmistry",
        epistemic_class="symbolic_divination",
        intent=("natal", "reference"),
        input_modes=(
            "morphological_observation",
            "birth_date_only",
            "reference_lookup",
        ),
        keywords=(
            "手相",
            "掌纹",
            "看手相",
            "掌中八卦",
            "掌丘",
            "断掌",
            "川字掌",
            "生命线",
            "智慧线",
            "感情线",
            "事业线",
            "斗箕",
            "指纹",
            "palmistry",
            "chiromancy",
            "palm_reading",
            "palm reading",
        ),
        rest_path="/api/xiangxue/palm-reading",
        omit_views={
            "classical_citations": OmitView(
                paths=("classical_citations",),
                purpose="展开中西相掌典籍原文与版本出处。",
            ),
            "reference_tables": OmitView(
                paths=("reference_tables",),
                purpose="展开掌中八卦九宫与西洋九丘完整对照表。",
            ),
        },
        batch_policy=BatchInputPolicy(subject_mode="birth_fields"),
    ),
]
