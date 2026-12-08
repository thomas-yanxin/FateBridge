"""Transport-independent declarations for one catalog tool."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal, NamedTuple, Protocol, runtime_checkable

from typing_extensions import NotRequired, TypedDict

if TYPE_CHECKING:
    from decimal import Decimal

    from pydantic import BaseModel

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
class BatchInputPolicy:
    """Declarative batch subject and shared context mapping policy for one tool."""

    subject_mode: Literal[
        "none",
        "birth_fields",
        "date_clock",
        "subject_list",
        "pair",
    ] = "none"
    list_field: str | None = None
    pair_prefixes: tuple[str, str] | tuple[()] = ()
    partner_field: str | None = None
    optional_pair_prefix: str | None = None
    context_clock_basis_field: str | None = None
    solar_clock_bases: tuple[str, ...] = ()
    true_solar_time_scope: Literal["birth", "analysis"] = "birth"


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
    random_seed_policy: RandomSeedPolicy | None = None
    omit_views: Mapping[str, OmitView] = field(default_factory=dict)
    batch_policy: BatchInputPolicy = field(default_factory=BatchInputPolicy)
    next_tools: tuple[str, ...] = ()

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
