"""Psychometrics tool declarations and domain binding helpers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from fatebridge.application.bindings import bind_kwargs, request_model_ref, service_ref
from fatebridge.application.tool_spec import (
    OmitView,
    OutputContractError,
    ServiceResult,
    ToolSpec,
)

if TYPE_CHECKING:
    from pydantic import BaseModel

calculate_ipip_big_five = service_ref(
    "fatebridge.services.psychometrics", "calculate_ipip_big_five"
)


def _validate_ipip_output(
    _spec: ToolSpec,
    result: ServiceResult,
    _request: BaseModel | None,
) -> None:
    mode = result.get("mode")
    if mode == "list_items":
        items = result.get("items")
        if not isinstance(items, list) or not items:
            raise OutputContractError("IPIP-50 list_items 输出缺少题项列表")
        return
    if mode == "score":
        domains = result.get("domains")
        if not isinstance(domains, dict) or len(domains) != 5:
            raise OutputContractError("IPIP-50 score 输出缺少完整五因子结果")
        return
    raise OutputContractError(f"IPIP-50 输出 mode 非法：{mode}")


def _build_ipip_big_five_summary(
    delivered: ServiceResult, _request: BaseModel | None, /
) -> str:
    mode = delivered.get("mode")
    if mode == "list_items":
        items = delivered.get("items")
        if isinstance(items, list):
            domain_filter = delivered.get("domain_filter")
            scope = (
                f"维度 {domain_filter} {len(items)} 题"
                if isinstance(domain_filter, str) and domain_filter
                else f"全部 {len(items)} 题"
            )
            return (
                f"IPIP 50题大五人格因子标记量表条目清单：{scope}，作答刻度 1-5 整数。"
            )
    if mode == "score":
        domains = delivered.get("domains")
        if isinstance(domains, dict) and domains:
            domain_parts: list[str] = []
            for key, entry in domains.items():
                if not isinstance(entry, dict):
                    continue
                label = entry.get("domain_label_zh") or key
                mean = entry.get("mean")
                answered = entry.get("answered_count")
                total_items = entry.get("total_items", 10)
                if mean is not None:
                    domain_parts.append(f"{label}={mean}")
                elif answered is not None:
                    domain_parts.append(
                        f"{label}=insufficient_items({answered}/{total_items})"
                    )
            status = delivered.get("status")
            answered_count = delivered.get("answered_count")
            total_items = delivered.get("total_items")
            header_bits = [
                bit
                for bit in (
                    str(status) if isinstance(status, str) and status else None,
                    (
                        f"作答 {answered_count}/{total_items} 题"
                        if isinstance(answered_count, int)
                        and isinstance(total_items, int)
                        else None
                    ),
                )
                if bit
            ]
            header = (
                f"IPIP-50 计分（{'，'.join(header_bits)}）："
                if header_bits
                else "IPIP-50 计分："
            )
            if domain_parts:
                return f"{header}{'；'.join(domain_parts)}。"
    return "IPIP 50题大五人格量表结果已按所选字段返回。"


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="ipip_big_five",
        bind=bind_kwargs(calculate_ipip_big_five),
        request_model_loader=request_model_ref(
            "fatebridge.core.requests.psychometrics", "IpipBigFiveRequest"
        ),
        required_output_fields=("mode", "scale_id", "provenance", "summary"),
        required_output_validator=_validate_ipip_output,
        summary="IPIP 50题大五人格量表（Goldberg 1992）：列题项或按1–5分确定性正反向计分，返回原始维度得分。",
        operation_label_zh="IPIP大五人格量表",
        family="psychometrics",
        tradition="psychometrics",
        intent=("natal",),
        input_modes=("questionnaire",),
        tier="primary",
        keywords=(
            "性格",
            "人格",
            "大五人格",
            "心理测量",
            "自我评估",
            "量表",
            "问卷",
            "五因子",
            "外向性",
            "尽责性",
            "情绪稳定性",
            "开放性",
            "宜人性",
            "无需生辰",
            "personality",
            "big five",
            "ipip",
            "psychometrics",
            "assessment",
        ),
        rest_path="/api/psychometrics/ipip-big-five",
        uses_astronomy_runtime=False,
        omit_views={
            "item_breakdown": OmitView(
                paths=("item_breakdown",),
                purpose="展开 50 题逐项原始作答与正反向折算明细。",
            ),
        },
        summary_builder=_build_ipip_big_five_summary,
    )
]
