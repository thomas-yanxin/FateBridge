"""Keep domain computation independent of adapters and import cycles."""

import ast
import sys
from importlib.util import resolve_name
from pathlib import Path

import pytest

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

SOURCE = Path(__file__).resolve().parents[2] / "src/fatebridge"
ADAPTERS = (
    "fatebridge.transports",
    "fatebridge.api",
    "fatebridge.cli",
    "fatebridge.mcp_server",
    "fastapi",
    "fastmcp",
    "mcp",
)


@pytest.fixture(scope="module")
def dependency_graph():
    modules = {
        path: (
            "fatebridge." + ".".join(path.relative_to(SOURCE).with_suffix("").parts)
        ).removesuffix(".__init__")
        for path in SOURCE.rglob("*.py")
    }
    known = set(modules.values())
    graph = {}
    for path, module in modules.items():
        package = module if path.name == "__init__.py" else module.rpartition(".")[0]
        imports = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom):
                dependency = (
                    resolve_name("." * node.level + (node.module or ""), package)
                    if node.level
                    else node.module
                )
                if dependency:
                    imports.add(dependency)
                    imports.update(
                        dependency + "." + alias.name
                        for alias in node.names
                        if dependency + "." + alias.name in known
                    )
                else:
                    pass
            elif isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            else:
                pass
        graph[module] = imports
    return graph


def matches(module, prefixes):
    return any(
        module == prefix or module.startswith(prefix + ".") for prefix in prefixes
    )


def test_domain_and_shared_utilities_do_not_depend_on_outer_layers(
    dependency_graph,
) -> None:
    forbidden = (
        *ADAPTERS,
        "fatebridge.application",
        "fatebridge.services",
    )
    violations = []
    for module, imports in dependency_graph.items():
        if matches(module, ("fatebridge.core", "fatebridge.utils")):
            violations.extend(
                f"{module} -> {dependency}"
                for dependency in imports
                if matches(dependency, forbidden)
            )
        else:
            pass
    assert not violations, "\n".join(sorted(violations))


def test_application_and_services_do_not_depend_on_protocol_adapters(
    dependency_graph,
) -> None:
    violations = []
    for module, imports in dependency_graph.items():
        if matches(module, ("fatebridge.application", "fatebridge.services")):
            violations.extend(
                f"{module} -> {dependency}"
                for dependency in imports
                if matches(dependency, ADAPTERS)
            )
        else:
            pass
    assert not violations, "\n".join(sorted(violations))


def test_internal_static_import_graph_has_no_cycles(dependency_graph) -> None:
    graph = dependency_graph
    visited = set()
    active = []

    def visit(module):
        assert module not in active, " -> ".join(active + [module])
        if module in visited:
            return
        else:
            pass
        active.append(module)
        for dependency in sorted(graph[module]):
            if dependency in graph:
                visit(dependency)
            else:
                pass
        active.pop()
        visited.add(module)

    for module in sorted(graph):
        visit(module)


def test_shared_birth_and_timing_builders_do_not_import_service_entry_points(
    dependency_graph,
) -> None:
    graph = dependency_graph
    for module in (
        "fatebridge.services.birth_context",
        "fatebridge.services.birth_payload",
        "fatebridge.services.timing_state",
    ):
        assert not graph[module] & {
            "fatebridge.services.bazi_timing",
            "fatebridge.services.bazi",
            "fatebridge.services.calculation",
            "fatebridge.services.compatibility",
            "fatebridge.services.calendar_tools",
        }, module


def test_domain_catalogs_do_not_import_assembly_or_domain_services(
    dependency_graph,
) -> None:
    for module, imports in dependency_graph.items():
        if matches(module, ("fatebridge.application.catalog",)):
            assert "fatebridge.application.tool_catalog" not in imports, module
            assert not {
                dependency
                for dependency in imports
                if matches(dependency, ("fatebridge.services",))
            }, module
        else:
            pass


def test_shared_execution_layer_has_no_domain_specific_imports(
    dependency_graph,
) -> None:
    forbidden_domain_validators = (
        "fatebridge.core.sukuyo.suzhan_clock_input",
        "fatebridge.core.numerology.numerology_clock_input",
        "fatebridge.core.numerology.canping_schedule_validation",
        "fatebridge.core.contracts.bazi",
        "fatebridge.core.contracts.sanshi",
        "fatebridge.core.physical_ephemeris_policy",
        "fatebridge.core.astro",
    )
    for orchestrator in (
        "fatebridge.application.execution",
        "fatebridge.application.bindings",
        "fatebridge.application.batch",
        "fatebridge.application.description",
        "fatebridge.application.examples",
    ):
        execution_imports = dependency_graph[orchestrator]
        violations = [
            dep
            for dep in execution_imports
            if matches(dep, forbidden_domain_validators)
        ]
        assert not violations, (orchestrator, sorted(violations))


def test_utils_do_not_depend_on_core(dependency_graph) -> None:
    forbidden = ("fatebridge.core",)
    violations = [
        f"{module} -> {dependency}"
        for module, imports in dependency_graph.items()
        if matches(module, ("fatebridge.utils",))
        for dependency in imports
        if matches(dependency, forbidden)
    ]
    assert not violations, "\n".join(sorted(violations))


def test_application_does_not_depend_on_services(dependency_graph) -> None:
    violations = [
        f"{module} -> {dependency}"
        for module, imports in dependency_graph.items()
        if matches(module, ("fatebridge.application",))
        for dependency in imports
        if matches(dependency, ("fatebridge.services",))
    ]
    assert not violations, "\n".join(sorted(violations))


def test_services_do_not_depend_on_application(dependency_graph) -> None:
    violations = [
        f"{module} -> {dependency}"
        for module, imports in dependency_graph.items()
        if matches(module, ("fatebridge.services",))
        for dependency in imports
        if matches(dependency, ("fatebridge.application",))
    ]
    assert not violations, "\n".join(sorted(violations))


def test_application_layer_has_zero_domain_imports(dependency_graph) -> None:
    allowed_shared_infra = (
        "fatebridge.application",
        "fatebridge.utils",
        "fatebridge.core.batch_cache",
        "fatebridge.core.execution_context",
        "fatebridge.core.public_output",
        "fatebridge.core.receipt_models",
        "fatebridge.core.solar_model_policy",
        "fatebridge.core.schema_cache",
    )
    violations: list[str] = []
    for module, imports in dependency_graph.items():
        if matches(module, ("fatebridge.application",)) and not matches(
            module,
            ("fatebridge.application.catalog", "fatebridge.application.tool_catalog"),
        ):
            for dep in imports:
                if (
                    dep.startswith("fatebridge.")
                    and dep != "fatebridge.core"
                    and not matches(dep, allowed_shared_infra)
                ):
                    violations.append(f"{module} -> {dep}")
    assert not violations, "\n".join(sorted(violations))


def test_shared_orchestrators_do_not_hardcode_domain_keys() -> None:
    forbidden_tokens = (
        '"suzhan"',
        '"meihua_analysis"',
        '"meihua_cast"',
        '"heluo"',
        '"canping"',
        '"liuyao"',
        '"jinkou"',
        '"fengshui_"',
        '"astro_chart"',
        '"astro_relative_chart"',
    )
    for rel in (
        "application/execution.py",
        "application/bindings.py",
        "application/batch.py",
        "application/description.py",
        "application/examples.py",
        "application/response_delivery.py",
        "application/run_metadata.py",
        "mcp_server.py",
    ):
        text = (SOURCE / rel).read_text(encoding="utf-8")
        found = [token for token in forbidden_tokens if token in text]
        assert not found, (rel, found)


def test_core_does_not_import_installers_or_obsolete_layers(dependency_graph) -> None:
    violations: list[str] = []
    for module, imports in dependency_graph.items():
        if not matches(module, ("fatebridge.core",)):
            continue
        parts = module.split(".")
        is_domain_pkg = (
            len(parts) >= 3
            and parts[2] not in {"contracts", "requests"}
            and (SOURCE / "core" / parts[2]).is_dir()
        )
        for dep in imports:
            if (
                dep.startswith("fatebridge.fetch_")
                or matches(dep, ("fatebridge.core.local_techniques",))
                or dep.startswith("fatebridge.core.contracts.output_")
                or (is_domain_pkg and matches(dep, ("fatebridge.core.requests",)))
            ):
                violations.append(f"{module} -> {dep}")
    assert not violations, "\n".join(sorted(violations))


def test_core_cross_domain_imports_are_explicitly_allowlisted(
    dependency_graph,
) -> None:
    allowed_substrates = (
        "fatebridge.core.astro",
        "fatebridge.core.bazi.calendar",
        "fatebridge.core.bazi.timing",
        "fatebridge.core.metaphysics.common",
        "fatebridge.core.metaphysics.seed",
        "fatebridge.core.contracts",
    )
    allowed_legacy_edges = frozenset(
        {
            (
                "fatebridge.core.heluo.chart",
                "fatebridge.core.numerology.numerology_inputs",
            ),
            (
                "fatebridge.core.heluo.heluo",
                "fatebridge.core.numerology.numerology_inputs",
            ),
            ("fatebridge.core.metaphysics.seed", "fatebridge.core.ziwei.calendar"),
            ("fatebridge.core.metaphysics.sanshi", "fatebridge.core.qimen"),
        }
    )
    violations: list[str] = []
    for module, imports in dependency_graph.items():
        if not module.startswith("fatebridge.core."):
            continue
        parts = module.split(".")
        if len(parts) < 3:
            continue
        pkg = parts[2]
        if pkg in {"contracts", "requests"} or not (SOURCE / "core" / pkg).is_dir():
            continue
        for dep in imports:
            if not dep.startswith("fatebridge.core."):
                continue
            other_pkg = dep.split(".")[2]
            if other_pkg == pkg or not (SOURCE / "core" / other_pkg).is_dir():
                continue
            if (
                matches(dep, allowed_substrates)
                or (module, dep) in allowed_legacy_edges
            ):
                continue
            violations.append(f"{module} -> {dep}")
    assert not violations, "\n".join(sorted(violations))


def _is_broad_except(handler: ast.ExceptHandler) -> bool:
    if handler.type is None:
        return True
    if isinstance(handler.type, ast.Name):
        return handler.type.id in {"Exception", "BaseException"}
    if isinstance(handler.type, ast.Tuple):
        return any(
            isinstance(elt, ast.Name) and elt.id in {"Exception", "BaseException"}
            for elt in handler.type.elts
        )
    return False


def _terminates_with_raise(stmts: list[ast.stmt]) -> bool:
    if not stmts:
        return False
    last = stmts[-1]
    if isinstance(last, ast.Raise):
        return True
    if isinstance(last, ast.If):
        return _terminates_with_raise(last.body) and _terminates_with_raise(last.orelse)
    return False


def _non_reraising_broad_excepts(root: Path) -> set[tuple[str, str]]:
    violations: set[tuple[str, str]] = set()
    for path in sorted(root.rglob("*.py")):
        rel = path.relative_to(SOURCE).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))

        def walk(node: ast.AST, qual: tuple[str, ...] = ()) -> None:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = (*qual, node.name)
            elif (
                isinstance(node, ast.ExceptHandler)
                and _is_broad_except(node)
                and not _terminates_with_raise(node.body)
            ):
                violations.add((rel, ".".join(qual)))
            for child in ast.iter_child_nodes(node):
                walk(child, qual)

        walk(tree)
    return violations


def test_core_broad_except_ratchet() -> None:
    allowed_non_reraising = frozenset(
        {
            ("core/human_design/cycles.py", "_derive_body_contacts"),
            ("core/metaphysics/ren_calendar.py", "solar_longitude_at"),
        }
    )
    violations = _non_reraising_broad_excepts(SOURCE / "core")
    unexpected = sorted(violations - allowed_non_reraising)
    assert not unexpected, f"New non-reraising broad except in core/: {unexpected}"


def test_services_forbid_non_reraising_broad_except() -> None:
    violations = sorted(_non_reraising_broad_excepts(SOURCE / "services"))
    assert not violations, f"Non-reraising broad except in services/: {violations}"


def test_application_broad_except_ratchet() -> None:
    """Lock application/ non-reraising broad excepts to existing top-level error boundaries."""
    allowed = frozenset(
        {
            ("application/batch.py", "execute_batch"),
            (
                "application/execution.py",
                "execute_with_receipt._attach_failure_replay_metadata",
            ),
            ("application/execution.py", "execute_with_receipt"),
            ("application/execution.py", "run_tool"),
            ("application/execution.py", "run_guarded_operation"),
        }
    )
    violations = _non_reraising_broad_excepts(SOURCE / "application")
    unexpected = sorted(violations - allowed)
    assert (
        not unexpected
    ), f"New non-reraising broad except in application/: {unexpected}"


def test_zero_llm_sdk_dependencies_and_imports() -> None:
    forbidden_pkgs = frozenset(
        {
            "openai",
            "anthropic",
            "google.genai",
            "litellm",
            "langchain",
            "llama_index",
            "transformers",
            "torch",
        }
    )
    pyproject = tomllib.loads(
        (SOURCE.parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    project = pyproject.get("project", {})
    dep_specs: list[str] = list(project.get("dependencies", []))
    for group in project.get("optional-dependencies", {}).values():
        dep_specs.extend(group)
    bad_deps = [
        spec
        for spec in dep_specs
        if spec.split("[", 1)[0]
        .split("<", 1)[0]
        .split(">", 1)[0]
        .split("=", 1)[0]
        .split(";", 1)[0]
        .strip()
        .lower()
        .replace("-", "_")
        in {pkg.replace(".", "_").replace("-", "_") for pkg in forbidden_pkgs}
        or any(spec.lower().startswith(pkg.replace(".", "-")) for pkg in forbidden_pkgs)
    ]
    assert not bad_deps, f"Forbidden LLM SDK dependencies in pyproject.toml: {bad_deps}"

    bad_imports: list[str] = []
    for path in sorted(SOURCE.rglob("*.py")):
        rel = path.relative_to(SOURCE).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if (
                        alias.name in forbidden_pkgs
                        or alias.name.split(".")[0] in forbidden_pkgs
                    ):
                        bad_imports.append(f"{rel}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if (
                    node.module in forbidden_pkgs
                    or node.module.split(".")[0] in forbidden_pkgs
                ):
                    bad_imports.append(f"{rel}: from {node.module}")
    assert not bad_imports, f"Forbidden LLM SDK imports in src/: {bad_imports}"


def test_explicit_any_ratchet() -> None:
    limits = {
        "core/requests": 0,
        "application/catalog": 0,
        "application": 10,
        "core/contracts": 4,
        "services": 226,
    }
    breaches: list[str] = []
    evasions: list[str] = []
    for subdir, max_count in limits.items():
        count = 0
        for path in sorted((SOURCE / subdir).rglob("*.py")):
            rel = path.relative_to(SOURCE).as_posix()
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and node.id == "Any":
                    count += 1
                elif isinstance(node, ast.Attribute) and node.attr == "Any":
                    count += 1
                elif (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                    and node.args
                    and isinstance(node.args[0], ast.Name)
                    and node.args[0].id == "typing"
                ):
                    evasions.append(
                        f"{rel}:{node.lineno}: dynamic getattr(typing, ...)"
                    )
        if count > max_count:
            breaches.append(f"{subdir}: {count} > ratchet {max_count}")
    assert not evasions, f"Dynamic typing.Any evasion detected: {evasions}"
    assert not breaches, f"Explicit Any ratchet exceeded: {breaches}"


_ALLOWED_DIRECT_SWE_GLOBAL_MODULES = frozenset(
    {
        "core/astro/astrology_events.py",
        "core/astro/astrology_lifespan.py",
        "core/astro/birth_clock.py",
        "core/astro/equatorial_directions.py",
        "core/astro/geometry.py",
        "core/astro/lunar_mansions.py",
        "core/astro/meridian_houses.py",
        "core/astro/solar_ephemeris.py",
        "core/astro/time_scales.py",
        "core/astro/zodiac.py",
        "core/astro_models.py",
        "core/compressed_ephemeris.py",
        "core/date_window_search.py",
        "core/ephemeris_runtime.py",
        "core/fixed_star_paths.py",
        "core/fixed_stars.py",
        "core/guolao/ephemeris.py",
        "core/jpl_ephemeris.py",
        "core/jyotish/ephemeris.py",
        "core/jyotish/panchanga.py",
        "core/jyotish/yogas.py",
    }
)


def test_direct_swisseph_state_calls_are_confined_to_allowlisted_modules() -> None:
    """Forbid raw set_sid_mode/set_ephe_path/houses_armc/get_current_file_data calls outside locked ephemeris modules."""
    guarded_attrs = frozenset(
        {"set_sid_mode", "set_ephe_path", "houses_armc", "get_current_file_data"}
    )
    src_root = Path(__file__).resolve().parents[2] / "src" / "fatebridge"
    violations: list[str] = []
    for path in sorted(src_root.rglob("*.py")):
        rel = path.relative_to(src_root).as_posix()
        if rel in _ALLOWED_DIRECT_SWE_GLOBAL_MODULES:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in guarded_attrs
            ):
                violations.append(f"{rel}:{node.lineno}: .{node.func.attr}()")
    assert not violations, (
        "Direct Swiss Ephemeris global-state/file-data calls found outside allowlisted "
        f"locked modules: {violations}"
    )


def _docstring_node_ids(tree: ast.AST) -> set[int]:
    ids: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                ids.add(id(node.body[0].value))
    return ids


def test_application_layer_has_no_hardcoded_catalog_tool_names() -> None:
    """Keep application/ orchestration generic: zero concrete catalog tool-name string literals."""
    from fatebridge.application.tool_catalog import known_tool_names

    tool_names = frozenset(known_tool_names())
    app_dir = SOURCE / "application"
    excluded = frozenset({"examples.py", "tool_spec.py", "tool_catalog.py"})
    violations: list[str] = []
    for path in sorted(app_dir.glob("*.py")):
        if path.name in excluded:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        doc_ids = _docstring_node_ids(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in doc_ids
                and node.value in tool_names
            ):
                violations.append(f"{path.name}:{node.lineno}: {node.value!r}")
    assert not violations, f"Hardcoded catalog tool names in application/: {violations}"
