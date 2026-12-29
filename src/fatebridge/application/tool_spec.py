"""Transport-independent declarations for one catalog tool."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from threading import Lock
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Protocol, runtime_checkable

from typing_extensions import NotRequired, TypedDict

if TYPE_CHECKING:
    from decimal import Decimal

    from pydantic import BaseModel

    from fatebridge.core.receipt_models import EpistemicClass
    from fatebridge.utils.birth_input import PersonInfo

ServiceResult = dict[str, Any]
if TYPE_CHECKING:
    ServiceInput = (
        str
        | int
        | float
        | bool
        | Decimal
        | None
        | Sequence["ServiceInput"]
        | Mapping[str, "ServiceInput"]
        | Mapping[int, "ServiceInput"]
    )
    ServicePositionalInput = ServiceInput | PersonInfo | BaseModel
else:
    ServiceInput = Any
    ServicePositionalInput = Any


Tradition = Literal[
    "bazi",
    "ziwei",
    "western",
    "vedic",
    "guolao",
    "sanshi",
    "yijing",
    "human_design",
    "fengshui",
    "sukuyo",
    "mayan",
    "numerology",
    "psychometrics",
    "reference",
]

Intent = Literal[
    "natal",
    "timing",
    "compatibility",
    "event_divination",
    "spatial",
    "reference",
]

InputMode = Literal[
    "birth_timed",
    "birth_date_only",
    "pair_birth",
    "event_clock",
    "explicit_casting",
    "spatial",
    "questionnaire",
    "reference_lookup",
]


class EvidenceView(TypedDict):
    fields: list[str]
    purpose: NotRequired[str]


EvidenceViews = dict[str, EvidenceView]


@dataclass(frozen=True)
class OmitView:
    """Single source of truth for one omitted payload block and its include view."""

    paths: tuple[str, ...]
    purpose: str
    unomit_when: Callable[[BaseModel], bool] | None = None
    omit_when: Callable[[BaseModel], bool] | None = None
    unomit_when_payload: Callable[[Mapping[str, object]], bool] | None = None


def has_time_window(request: BaseModel) -> bool:
    """Return True when a request specifies window_start or window_end."""
    return (
        getattr(request, "window_start", None) is not None
        or getattr(request, "window_end", None) is not None
    )


@runtime_checkable
class ResolvedService(Protocol):
    """Domain entry point as exposed to the dynamic registration boundary."""

    def __call__(
        self, *positional: ServicePositionalInput, **keywords: ServiceInput
    ) -> ServiceResult: ...


class BoundServiceCall(NamedTuple):
    service: ResolvedService
    positional_arguments: tuple[ServicePositionalInput, ...]
    keyword_arguments: dict[str, ServiceInput]


class Bind(Protocol):
    """Bind a validated request to its service and arguments."""

    def __call__(
        self, request: BaseModel, /
    ) -> tuple[
        ResolvedService, tuple[ServicePositionalInput, ...], dict[str, ServiceInput]
    ]: ...


class OutputValidator(Protocol):
    def __call__(
        self,
        spec: ToolSpec,
        result: ServiceResult,
        request: BaseModel | None,
        validated: BaseModel | None,
        /,
    ) -> None: ...


class RequiredOutputValidator(Protocol):
    def __call__(
        self, spec: ToolSpec, result: ServiceResult, request: BaseModel | None, /
    ) -> None: ...


class OutputContractError(RuntimeError):
    """A service bug, never a user-input error."""


@dataclass(frozen=True)
class RandomSeedPolicy:
    """Declarative random-seed replay condition for one tool."""

    field: str
    needs_seed: Callable[[BaseModel], bool]


@dataclass(frozen=True)
class ConditionalSubjectRestriction:
    """Declarative restriction disallowing subject mapping for a specific argument value."""

    arg_name: str
    disallowed_value: object
    message: str


@dataclass(frozen=True)
class ConditionalSubjectFieldFilter:
    """Declarative field whitelist applied when an argument does not match when_not_equals."""

    arg_name: str
    default_value: object
    when_not_equals: object
    allowed_fields: frozenset[str]


@dataclass(frozen=True)
class BatchInputPolicy:
    """Declarative batch subject and shared context mapping policy for one tool."""

    subject_mode: Literal[
        "none",
        "birth_fields",
        "date_clock",
        "subject_list",
        "pair",
        "psychometrics",
    ] = "none"
    list_field: str | None = None
    pair_prefixes: tuple[str, str] | tuple[()] = ()
    partner_field: str | None = None
    optional_pair_prefix: str | None = None
    pair_inherits_primary_timezone: bool = False
    preserve_lunar_calendar_when_clockless: bool = False
    context_clock_basis_field: str | None = None
    solar_clock_bases: tuple[str, ...] = ()
    context_timezone_field: str | None = None
    true_solar_time_scope: Literal["birth", "analysis"] = "birth"
    psychometric_scale: str | None = None
    psychometric_scale_field: str | None = None
    psychometric_scale_max_items: tuple[tuple[str, int], ...] = ()
    reject_unsupported_birth_second: bool = False
    subject_restrictions: tuple[ConditionalSubjectRestriction, ...] = ()
    conditional_subject_fields: tuple[ConditionalSubjectFieldFilter, ...] = ()


_UNSET_OUTPUT_MODEL: Any = object()
_UNSET_REQUEST_MODEL: Any = object()


@dataclass(frozen=True)
class ToolSpec:
    """Single source of truth for one FateBridge tool across all surfaces."""

    name: str
    bind: Bind
    summary: str
    operation_label_zh: str
    family: str = ""
    tradition: Tradition | None = None
    intent: tuple[Intent, ...] = ()
    input_modes: tuple[InputMode, ...] = ()
    keywords: tuple[str, ...] = ()
    request_model: type[BaseModel] = _UNSET_REQUEST_MODEL
    request_model_loader: Callable[[], type[BaseModel]] | None = field(
        default=None, repr=False, compare=False
    )
    rest_path: str = ""
    cpu_bound: bool = False
    output_model: type[BaseModel] | None = _UNSET_OUTPUT_MODEL
    output_model_loader: Callable[[], type[BaseModel] | None] | None = field(
        default=None, repr=False, compare=False
    )
    # note (output validation): Complete service results must include these roots before projection.
    required_output_fields: tuple[str, ...] = ()
    required_output_validator: RequiredOutputValidator | None = None
    output_validators: tuple[OutputValidator, ...] = ()
    metadata_warning_extractor: (
        Callable[[Mapping[str, object], BaseModel | None], Sequence[str]] | None
    ) = None
    random_seed_policy: RandomSeedPolicy | None = None
    omit_views: Mapping[str, OmitView] = field(default_factory=dict)
    batch_policy: BatchInputPolicy = field(default_factory=BatchInputPolicy)
    next_tools: tuple[str, ...] = ()
    is_birth_time_rectifier: bool = False
    epistemic_class: EpistemicClass | None = None

    @property
    def default_omit(self) -> tuple[str, ...]:
        """Derive static default-omitted paths from omit_views (SSoT)."""
        paths: list[str] = []
        for view in self.omit_views.values():
            if view.omit_when is None:
                paths.extend(view.paths)
        return tuple(dict.fromkeys(paths))

    def effective_omit_paths(self, request: BaseModel | None = None) -> tuple[str, ...]:
        """Resolve active omitted paths for a request, honoring request-intent unomit_when."""
        unomitted: set[str] = set()
        if request is not None:
            for view in self.omit_views.values():
                if view.unomit_when is not None and view.unomit_when(request):
                    unomitted.update(view.paths)
        active: list[str] = []
        for view in self.omit_views.values():
            if view.omit_when is not None:
                if request is None or not view.omit_when(request):
                    continue
            for path in view.paths:
                if path not in unomitted:
                    active.append(path)
        return tuple(dict.fromkeys(active))

    def __getattribute__(self, name: str) -> Any:
        if name == "required_output_fields":
            attrs = object.__getattribute__(self, "__dict__")
            explicit = attrs.get("required_output_fields", ())
            if explicit:
                return explicit
            output_model = self.output_model
            if output_model is None:
                return ()
            from fatebridge.core.public_output import is_audit_schema_field

            derived = tuple(
                field_name
                for field_name, field_info in output_model.model_fields.items()
                if not is_audit_schema_field(field_name, field_info, depth=0)
                and isinstance(field_info.json_schema_extra, dict)
                and field_info.json_schema_extra.get("x-fatebridge-full-result")
                == "non_null"
            )
            object.__setattr__(self, "required_output_fields", derived)
            return derived
        if name == "output_model":
            attrs = object.__getattribute__(self, "__dict__")
            value = attrs.get("output_model", _UNSET_OUTPUT_MODEL)
            if value is _UNSET_OUTPUT_MODEL:
                loader = attrs.get("output_model_loader")
                if loader is None:
                    return None
                value = loader()
                object.__setattr__(self, "output_model", value)
            return value
        if name == "request_model":
            attrs = object.__getattribute__(self, "__dict__")
            value = attrs.get("request_model", _UNSET_REQUEST_MODEL)
            if value is _UNSET_REQUEST_MODEL:
                loader = attrs.get("request_model_loader")
                if loader is None:
                    raise AttributeError("ToolSpec missing request_model")
                value = loader()
                object.__setattr__(self, "request_model", value)
            return value
        return object.__getattribute__(self, name)


_LunarConverterFn = Callable[..., Mapping[str, object]]
_CanonicalProfileLoader = Callable[[], Iterable[type["BaseModel"]]]

_CAPABILITY_REGISTRY_LOCK = Lock()
_LUNAR_CONVERTER: _LunarConverterFn | None = None
_CANONICAL_PROFILE_LOADER: _CanonicalProfileLoader | None = None
_BIRTH_TIME_RECTIFIER_TOOL: str | None = None
_PSYCHOMETRIC_SCALES: frozenset[str] = frozenset()


def register_lunar_converter(converter: _LunarConverterFn) -> None:
    """Register the lazy lunar-to-solar converter without importing batch or domain code."""
    global _LUNAR_CONVERTER
    with _CAPABILITY_REGISTRY_LOCK:
        _LUNAR_CONVERTER = converter


def registered_lunar_converter() -> _LunarConverterFn | None:
    """Return the registered lunar-to-solar converter, if any."""
    with _CAPABILITY_REGISTRY_LOCK:
        return _LUNAR_CONVERTER


def register_canonical_profile_loader(loader: _CanonicalProfileLoader) -> None:
    """Register the lazy canonical profile model loader without importing description."""
    global _CANONICAL_PROFILE_LOADER
    with _CAPABILITY_REGISTRY_LOCK:
        _CANONICAL_PROFILE_LOADER = loader


def registered_canonical_profile_loader() -> _CanonicalProfileLoader | None:
    """Return the registered canonical profile model loader, if any."""
    with _CAPABILITY_REGISTRY_LOCK:
        return _CANONICAL_PROFILE_LOADER


def register_birth_time_rectifier(name: str | None) -> None:
    """Register the catalog's birth-time rectification tool name."""
    global _BIRTH_TIME_RECTIFIER_TOOL
    with _CAPABILITY_REGISTRY_LOCK:
        _BIRTH_TIME_RECTIFIER_TOOL = name


def birth_time_rectifier_tool_name() -> str | None:
    """Return the registered birth-time rectification tool name, if any."""
    with _CAPABILITY_REGISTRY_LOCK:
        return _BIRTH_TIME_RECTIFIER_TOOL


def birth_time_rectifier_constraints(
    action: str,
    *,
    include_discover_filter: bool = True,
    fallback_hint: str | None = None,
) -> dict[str, object]:
    """Build actionable birth-time rectification constraints without hardcoding tool names."""
    rectifier = birth_time_rectifier_tool_name()
    if rectifier:
        hint = (
            f"请先用 {rectifier} {action}，或用 discover_tools(input_mode='birth_date_only') 查找支持{'未知生时' if action == '定盘' else '时间窗口'}的工具"
            if include_discover_filter
            else f"请先用 {rectifier} {action}，或为第二个对象提供确定的出生时刻"
        )
    else:
        hint = (
            fallback_hint
            or "请用 discover_tools(input_mode='birth_date_only') 查找支持未知生时的工具"
        )
    constraints: dict[str, object] = {"hint": hint}
    if rectifier:
        constraints["next_tools"] = [rectifier]
    if include_discover_filter:
        constraints["discover_filter"] = {"input_mode": "birth_date_only"}
    return constraints


def register_psychometric_scales(scales: Iterable[str]) -> None:
    """Register valid psychometric scale names declared by catalog tools."""
    global _PSYCHOMETRIC_SCALES
    with _CAPABILITY_REGISTRY_LOCK:
        _PSYCHOMETRIC_SCALES = frozenset(scales)


def registered_psychometric_scales() -> frozenset[str]:
    """Return registered psychometric scale names."""
    with _CAPABILITY_REGISTRY_LOCK:
        return _PSYCHOMETRIC_SCALES
