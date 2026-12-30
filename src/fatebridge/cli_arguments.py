"""Build CLI arguments from the public tool catalog and transport controls."""

from __future__ import annotations

import argparse
import difflib
import json
import re
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Annotated, Literal, NoReturn, get_args, get_origin

from fatebridge import __version__ as APP_VERSION
from fatebridge.application.delivery_flags import (
    FIELDS_FLAG_DESC,
    FORMAT_FLAG_DESC,
    INCLUDE_FLAG_DESC,
)
from fatebridge.application.tool_catalog import all_catalog, get_spec
from fatebridge.application.tool_spec import InputMode, Intent, ServiceResult, Tradition
from fatebridge.core.ephemeris_download import parse_auto_download_policy
from fatebridge.core.execution_context import ExecutionOptions
from fatebridge.fetch_data import build_fetch_data_parser
from fatebridge.utils.errors import _EXTRA_FIELD_SYNONYMS, usage_error_payload
from fatebridge.utils.typing_utils import (
    UNION_ORIGINS,
    is_model_field,
    unwrap_annotated,
    unwrap_optional,
)

if TYPE_CHECKING:
    from pydantic import BaseModel
    from pydantic.fields import FieldInfo

    from fatebridge.application.tool_spec import ToolSpec

BUILTIN_CLI_COMMANDS = frozenset(
    {
        "__root__",
        "__version__",
        "list",
        "discover",
        "doctor",
        "batch",
        "read",
        "fetch-data",
    }
)

BOOL_TRUE_TOKENS = {"true", "1", "yes", "y", "on"}
BOOL_FALSE_TOKENS = {"false", "0", "no", "n", "off"}


def _escape_help(text: str | None) -> str | None:
    """Escape percent signs so argparse help formatting treats them literally."""
    return None if text is None else text.replace("%", "%%")


def emit_error(payload: ServiceResult, code: int) -> int:
    """Write an error envelope to stdout and return its exit status."""
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return code


class _JsonErrorParser(argparse.ArgumentParser):
    """Write argparse usage errors as JSON on stdout and exit with status 2."""

    def __init__(
        self,
        *,
        prog: str | None = None,
        description: str | None = None,
        allow_abbrev: bool = False,
    ) -> None:
        super().__init__(prog=prog, description=description, allow_abbrev=allow_abbrev)
        self._negative_number_matcher = re.compile(
            r"^-(?:(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?|\d{1,2}:\d{2}(?::\d{2})?|\d+(?:\.\d+)?[NSEWnsew]\d+(?:\.\d+)?)$"
        )

    def error(self, message: str) -> NoReturn:
        issues: list[dict[str, object]] | None = None
        if "unrecognized arguments:" in message:
            raw_tail = message.split("unrecognized arguments:", 1)[1].strip()
            active_actions = (
                getattr(self, "_active_command_actions", None) or self._actions
            )
            allowed_fields = sorted(
                {
                    action.dest
                    for action in active_actions
                    if action.dest and action.dest not in {"help", "SUPPRESS"}
                }
            )
            allowed_set = set(allowed_fields)
            parsed_issues: list[dict[str, object]] = []
            for tok in raw_tail.split():
                if not tok.startswith("-"):
                    continue
                field_name = tok.lstrip("-").replace("-", "_")
                synonym_hits = [
                    candidate
                    for candidate in _EXTRA_FIELD_SYNONYMS.get(field_name.lower(), ())
                    if candidate in allowed_set
                ]
                fuzzy_hits = difflib.get_close_matches(
                    field_name, allowed_fields, n=5, cutoff=0.5
                )
                suggestions = list(dict.fromkeys([*synonym_hits, *fuzzy_hits]))[:5]
                constraints: dict[str, object] = {}
                if suggestions:
                    constraints["suggestions"] = suggestions
                    constraints["suggested_flags"] = [
                        "--" + s.replace("_", "-") for s in suggestions
                    ]
                issue: dict[str, object] = {
                    "path": field_name or tok,
                    "code": "extra_forbidden",
                    "message": f"未知命令行参数: {tok}",
                }
                if constraints:
                    issue["constraints"] = constraints
                parsed_issues.append(issue)
            if parsed_issues:
                issues = parsed_issues
        raise SystemExit(emit_error(usage_error_payload(message, issues=issues), 2))


class _BooleanFlagAction(argparse.Action):
    """Accept bare flags, negated flags, explicit boolean values, and optional null."""

    def __init__(
        self,
        option_strings: list[str],
        dest: str,
        default: str | bool | None = None,
        required: bool = False,
        help: str | None = None,
        allow_null: bool = False,
    ) -> None:
        self._allow_null = allow_null
        expanded: list[str] = []
        for option in option_strings:
            expanded.append(option)
            if option.startswith("--"):
                expanded.append("--no-" + option[2:])
        super().__init__(
            option_strings=expanded,
            dest=dest,
            nargs="?",
            default=default,
            required=required,
            help=help,
            metavar="{true,false,null}" if allow_null else "{true,false}",
        )

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[str] | None,
        option_string: str | None = None,
    ) -> None:
        is_negated = option_string is not None and option_string.startswith("--no-")
        result: bool | None
        if is_negated:
            if values is not None:
                parser.error(
                    f"{option_string} 为关闭开关，不接受取值（直接用 {option_string}）"
                )
            result = False
        elif values is None:
            result = True
        else:
            token = str(values).strip().lower()
            if token in BOOL_TRUE_TOKENS:
                result = True
            elif token in BOOL_FALSE_TOKENS:
                result = False
            elif self._allow_null and token == "null":
                result = None
            else:
                expected = "true/false/null" if self._allow_null else "true/false"
                parser.error(
                    f"{option_string} 的取值无法识别为布尔值：{values!r}"
                    f"（用 {expected}；或省略值表示 true、用 --no- 前缀表示 false）"
                )
        setattr(namespace, self.dest, result)


class _AutoDownloadAction(argparse.Action):
    """Accept bare --auto-download-ephemeris, --no-auto-download-ephemeris, or a policy value."""

    def __init__(
        self,
        option_strings: list[str],
        dest: str,
        default: object = argparse.SUPPRESS,
        required: bool = False,
        help: str | None = None,
    ) -> None:
        expanded: list[str] = []
        for option in option_strings:
            expanded.append(option)
            if option.startswith("--"):
                expanded.append("--no-" + option[2:])
        super().__init__(
            option_strings=expanded,
            dest=dest,
            nargs="?",
            default=default,
            required=required,
            help=help,
            metavar="{true,false,all,de440_solar,de441,solar_spk,se1}",
        )

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[str] | None,
        option_string: str | None = None,
    ) -> None:
        is_negated = option_string is not None and option_string.startswith("--no-")
        if is_negated:
            if values is not None:
                parser.error(
                    f"{option_string} 为关闭开关，不接受取值（直接用 {option_string}）"
                )
            setattr(namespace, self.dest, False)
            return
        result: bool | str = True if values is None else str(values).strip()
        try:
            parse_auto_download_policy(result)
        except ValueError as error:
            parser.error(str(error))
        setattr(namespace, self.dest, result)


def _argument_type(annotation: object) -> object:
    """Unwrap field types for lexical parsing before Pydantic validates values."""
    if get_origin(annotation) is Annotated:
        return _argument_type(get_args(annotation)[0])
    if get_origin(annotation) in UNION_ORIGINS:
        members = [a for a in get_args(annotation) if a is not type(None)]
        resolved = [_argument_type(a) for a in members]
        if str in resolved:
            return str
        if resolved:
            return resolved[0]
    return annotation


def _allows_none(annotation: object) -> bool:
    unwrapped = unwrap_annotated(annotation)
    return get_origin(unwrapped) in UNION_ORIGINS and type(None) in get_args(unwrapped)


def _before_validated_fields(model: type[BaseModel]) -> frozenset[str]:
    names: set[str] = set()
    for cls in model.__mro__:
        decorators = getattr(cls, "__pydantic_decorators__", None)
        if decorators is None:
            continue
        for dec in decorators.field_validators.values():
            if dec.info.mode == "before":
                names.update(dec.info.fields)
    return frozenset(names)


def _parse_nullable_integer(value: str) -> int | None:
    """Keep missing list positions and preserve argparse's integer error text."""
    if value == "null":
        return None
    else:
        try:
            return int(value)
        except ValueError as error:
            raise argparse.ArgumentTypeError(f"invalid int value: {value!r}") from error


def _parse_nullable_float(value: str) -> float | None:
    if value == "null":
        return None
    try:
        return float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid float value: {value!r}") from error


def _parse_nullable_str(value: str) -> str | None:
    return None if value.lower() == "null" else value


def _reject_duplicate_json_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj: dict[str, object] = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError(f"duplicate json key: {key!r}")
        obj[key] = val
    return obj


def _parse_json_argument(value: str) -> object:
    try:
        return json.loads(value, object_pairs_hook=_reject_duplicate_json_keys)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"invalid json value: {value!r}") from error


def _is_nested_list(annotation: object) -> bool:
    if get_origin(annotation) is not list:
        return False
    members = get_args(annotation)
    if not members:
        return False
    element = unwrap_optional(_argument_type(members[0]))
    return is_model_field(element) or get_origin(element) is dict


def _add_field_argument(
    parser: argparse.ArgumentParser,
    name: str,
    field: FieldInfo,
    *,
    relax_required: bool = False,
    preserve_raw_str: bool = False,
) -> None:
    annotation = _argument_type(field.annotation)
    allow_null = _allows_none(field.annotation)
    origin = get_origin(annotation)
    required = field.is_required() and not relax_required
    default = argparse.SUPPRESS
    flag = "--" + name.replace("_", "-")
    help_text = field.description or ""

    if (
        origin is dict
        or is_model_field(field.annotation)
        or _is_nested_list(annotation)
    ):
        parser.add_argument(
            flag,
            dest=name,
            type=_parse_json_argument,
            default=default,
            required=required,
            help=_escape_help(
                help_text + "（JSON 对象或数组；也可使用 --request-file）"
            ),
        )
    elif annotation is bool:
        no_flag = flag.replace("--", "--no-", 1)
        null_hint = "/null" if allow_null else ""
        bool_hint = f"开关；亦可写 {flag} true/false{null_hint}，关闭用 {no_flag}"
        bool_help = f"{help_text}（{bool_hint}）" if help_text else bool_hint
        parser.add_argument(
            flag,
            dest=name,
            action=_BooleanFlagAction,
            allow_null=allow_null,
            default=default,
            help=_escape_help(bool_help),
        )
    elif origin is list:
        list_members = get_args(annotation)
        element_annotation = list_members[0] if list_members else str
        element_type = _argument_type(element_annotation)
        if get_origin(element_type) is Literal:
            choices = get_args(element_type)
            element_type = (
                type(choices[0])
                if choices
                and all(type(choice) is type(choices[0]) for choice in choices)
                else str
            )
        is_nullable_integer = element_type is int and type(None) in get_args(
            element_annotation
        )
        scalar_type = (
            int if element_type is int else float if element_type is float else str
        )
        parser.add_argument(
            flag,
            dest=name,
            nargs="*",
            type=_parse_nullable_integer if is_nullable_integer else scalar_type,
            default=default,
            required=required,
            help=_escape_help(help_text),
        )
    else:
        if preserve_raw_str:
            arg_type: Callable[[str], object] = (
                _parse_nullable_str if allow_null else str
            )
        elif annotation is int:
            arg_type = _parse_nullable_integer if allow_null else int
        elif annotation is float:
            arg_type = _parse_nullable_float if allow_null else float
        else:
            arg_type = str
        parser.add_argument(
            flag,
            dest=name,
            type=arg_type,
            default=default,
            required=required,
            help=_escape_help(help_text),
        )


def build_parser(
    relaxed_required: set[str] | None = None,
    *,
    command: str | None = None,
    relax_all_required: bool = False,
) -> argparse.ArgumentParser:
    relaxed = relaxed_required or set()
    parser = _JsonErrorParser(
        prog="fatebridge",
        description="FateBridge 确定性计算 CLI（由中央工具目录动态生成）。",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"fatebridge {APP_VERSION}",
        help="显示版本号并退出",
    )
    _add_format_flag(parser, is_root=True)
    _add_pretty_flag(parser, is_root=True)
    sub = parser.add_subparsers(dest="command", metavar="<tool>")

    listing = sub.add_parser("list", help="以分类文本列出工具，支持筛选")
    _add_discovery_flags(listing)

    discovery = sub.add_parser(
        "discover",
        help="发现工具目录或读取指定工具的调用契约与示例（默认 Markdown，支持 --format json）",
    )
    discovery.add_argument(
        "tool_pos",
        nargs="*",
        metavar="tool",
        help="可选：精确查询一个或多个工具的调用契约与示例（支持 batch）",
    )
    _add_discovery_flags(discovery)
    discovery.add_argument(
        "--tools",
        help="精确选择多个工具，可用逗号分隔",
    )
    discovery.add_argument(
        "--detail",
        choices=("brief", "summary", "full"),
        default=None,
        help="brief 返回紧凑入参、input_models、output_shape 与视图导航（指定 tool/tools 时默认）；summary 返回分组目录或工具摘要（无筛选时默认）；full 返回完整 input_schema 与 output_fields（需显式 --include-output-schema 才附带 output_schema）",
    )
    discovery.add_argument(
        "--include-output-schema",
        action="store_true",
        default=False,
        help="仅配合 --detail full 使用：额外附带完整 output_schema",
    )
    _add_format_flag(discovery)
    _add_pretty_flag(discovery)

    doctor = sub.add_parser("doctor", help="检查安装；--mcp 验证独立 stdio 进程")
    doctor.add_argument("--mcp", action="store_true")
    doctor.add_argument("--family", help="检查这些 MCP 分类（CSV）")
    _add_pretty_flag(doctor)

    batch = sub.add_parser(
        "batch",
        help="从 JSON 请求文件（或标准输入 -）批量执行多对象多工具计算；支持 --schema / --example",
    )
    batch.add_argument(
        "--request-file",
        required=False,
        default=None,
        metavar="PATH|-",
        help="批量计算 JSON 请求文件路径，或传 - 从标准输入读取",
    )
    batch.add_argument(
        "--schema",
        action="store_true",
        default=False,
        help="输出 batch 接口契约、限制与 BatchRequest JSON Schema",
    )
    batch.add_argument(
        "--example",
        action="store_true",
        default=False,
        help="输出可配合 --request-file 使用的批量计算示例 JSON",
    )
    batch.add_argument(
        "--out",
        metavar="PATH",
        default=None,
        help="将 100%% 自包含的完整批量 JSON 写入 PATH，并在 stdout 输出紧凑的逐条摘要清单",
    )
    _add_auto_download_flag(batch)
    _add_format_flag(batch)
    _add_pretty_flag(batch)

    fetch_data = sub.add_parser(
        "fetch-data",
        help="从 GitHub Releases 下载并校验高精度离线星历数据（de440_solar / de441 / solar_spk / se1 / all）",
    )
    build_fetch_data_parser(fetch_data)

    reader = sub.add_parser(
        "read",
        help="读取批量或单工具 JSON，解析 $ref、按 --fields 投影并以 Markdown 或规范 JSON 输出",
    )
    reader.add_argument(
        "file",
        metavar="FILE",
        help="要读取的 JSON 文件路径，或传 - 从标准输入读取",
    )
    reader.add_argument(
        "call_ids",
        nargs="*",
        metavar="call_id",
        help="可选：从 batch 结果中按 call id 筛选一条或多条调用结果",
    )
    reader.add_argument(
        "--tool",
        default=None,
        metavar="TOOL",
        help="可选：显式指定单工具规范名，以便对不含 run_metadata.tool_name 的单工具结果按声明视图名投影",
    )
    reader.add_argument(
        "--fields",
        nargs="*",
        default=None,
        metavar="KEY",
        help=_escape_help(FIELDS_FLAG_DESC),
    )
    _add_format_flag(reader)
    _add_pretty_flag(reader)

    target_specs: list[ToolSpec]
    if command is None or command == "__root__":
        target_specs = all_catalog()
    elif command in BUILTIN_CLI_COMMANDS:
        target_specs = []
    else:
        matched_spec = get_spec(command)
        target_specs = [matched_spec] if matched_spec is not None else []

    for spec in target_specs:
        sp = sub.add_parser(spec.name, help=_escape_help(spec.summary))
        if command is not None and command != spec.name:
            continue
        before_fields = _before_validated_fields(spec.request_model)
        for fname, field in spec.request_model.model_fields.items():
            _add_field_argument(
                sp,
                fname,
                field,
                relax_required=relax_all_required or (fname in relaxed),
                preserve_raw_str=fname in before_fields,
            )
        sp.add_argument(
            "--request-file",
            metavar="PATH",
            help="完整 JSON 请求文件；显式字段参数覆盖文件中的同名顶层字段，按公开模型严格校验",
        )
        _add_transport_flags(sp)
        sp.set_defaults(_spec=spec)
        if command == spec.name:
            parser._active_command_actions = sp._actions  # type: ignore[attr-defined]
    return parser


def _add_execution_flags(parser: argparse.ArgumentParser) -> None:
    for name, definition in ExecutionOptions.model_fields.items():
        parser.add_argument(
            "--" + name.replace("_", "-"),
            default=definition.default,
            help=_escape_help(definition.description),
            choices=(
                get_args(definition.annotation)
                if get_origin(definition.annotation) is Literal
                else None
            ),
        )


def _add_format_flag(
    parser: argparse.ArgumentParser,
    *,
    is_root: bool = False,
) -> None:
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown" if is_root else None,
        help=_escape_help(FORMAT_FLAG_DESC),
    )


def _add_pretty_flag(parser: argparse.ArgumentParser, *, is_root: bool = False) -> None:
    parser.add_argument(
        "--pretty",
        action="store_true",
        default=False if is_root else argparse.SUPPRESS,
        help="以缩进 JSON 格式输出（仅在 --format json 下生效）",
    )


def _add_auto_download_flag(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--auto-download-ephemeris",
        action=_AutoDownloadAction,
        default=argparse.SUPPRESS,
        help="本地缺失星历时允许按需自动下载（开关，或传入 de440_solar/de441/solar_spk/se1/all；关闭用 --no-auto-download-ephemeris）",
    )


def _add_transport_flags(parser: argparse.ArgumentParser) -> None:
    """Attach shared execution and delivery projection controls to each tool command."""
    _add_execution_flags(parser)
    _add_auto_download_flag(parser)
    parser.add_argument(
        "--include",
        nargs="*",
        default=None,
        metavar="KEY",
        help=_escape_help(INCLUDE_FLAG_DESC),
    )
    parser.add_argument(
        "--fields",
        nargs="*",
        default=None,
        metavar="KEY",
        help=_escape_help(FIELDS_FLAG_DESC),
    )
    _add_format_flag(parser)
    _add_pretty_flag(parser)


def _add_discovery_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--family", help="工具分类，可用逗号指定多个分类")
    parser.add_argument(
        "--intent",
        help=f"按意图筛选（{'/'.join(get_args(Intent))}，可逗号分隔）",
    )
    parser.add_argument(
        "--tradition",
        help=f"按体系筛选（{'/'.join(get_args(Tradition))}，可逗号分隔）",
    )
    parser.add_argument(
        "--input-mode",
        help=f"按输入形态筛选（{'/'.join(get_args(InputMode))}，可逗号分隔）",
    )
    parser.add_argument(
        "--q",
        dest="q",
        help="按工具名、关键词、体系、意图、输入形态、视图与描述多词搜索",
    )
    parser.add_argument("--tool", help="精确选择一个工具")
