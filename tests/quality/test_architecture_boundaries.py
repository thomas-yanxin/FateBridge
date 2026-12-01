"""Keep domain computation independent of adapters and import cycles."""

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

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
        if matches(
            module, ("fatebridge.core", "fatebridge.analysis", "fatebridge.utils")
        ):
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
    # Includes function-local imports: postponing an import does not remove
    # the architectural dependency. External libraries are not traversed.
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
            "fatebridge.services.timing",
            "fatebridge.services.bazi",
            "fatebridge.services.calculation",
            "fatebridge.services.compatibility",
            "fatebridge.services.calendar_tools",
        }, module


def test_domain_catalogs_do_not_import_assembly_or_domain_services(
    dependency_graph,
) -> None:
    for module, imports in dependency_graph.items():
        if matches(module, ("fatebridge.services.catalog",)):
            assert "fatebridge.services.tool_catalog" not in imports, module
            assert not {
                dependency
                for dependency in imports
                if matches(dependency, ("fatebridge.services",))
                and not matches(dependency, ("fatebridge.services.catalog",))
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
        "fatebridge.core.response_models",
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


def test_utils_do_not_depend_on_core_or_analysis(dependency_graph) -> None:
    forbidden = ("fatebridge.core", "fatebridge.analysis")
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


def test_application_layer_has_zero_domain_imports(dependency_graph) -> None:
    allowed_shared_infra = (
        "fatebridge.application",
        "fatebridge.utils",
        "fatebridge.core.batch_cache",
        "fatebridge.core.execution_context",
        "fatebridge.core.public_output",
        "fatebridge.core.receipt_models",
        "fatebridge.core.reproducibility",
        "fatebridge.core.schema_cache",
    )
    violations: list[str] = []
    for module, imports in dependency_graph.items():
        if matches(module, ("fatebridge.application",)):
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
        '"sixyao"',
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


def test_core_broad_except_ratchet() -> None:
    allowed_non_reraising = frozenset(
        {
            ("core/human_design/cycles.py", "_derive_body_contacts"),
            ("core/metaphysics/ren_calendar.py", "solar_longitude_at"),
        }
    )

    def is_broad(handler: ast.ExceptHandler) -> bool:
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

    def terminates_with_raise(stmts: list[ast.stmt]) -> bool:
        if not stmts:
            return False
        last = stmts[-1]
        if isinstance(last, ast.Raise):
            return True
        if isinstance(last, ast.If):
            return terminates_with_raise(last.body) and terminates_with_raise(
                last.orelse
            )
        return False

    violations: set[tuple[str, str]] = set()
    for path in sorted((SOURCE / "core").rglob("*.py")):
        rel = path.relative_to(SOURCE).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"))

        def walk(node: ast.AST, qual: tuple[str, ...] = ()) -> None:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = (*qual, node.name)
            elif (
                isinstance(node, ast.ExceptHandler)
                and is_broad(node)
                and not terminates_with_raise(node.body)
            ):
                violations.add((rel, ".".join(qual)))
            for child in ast.iter_child_nodes(node):
                walk(child, qual)

        walk(tree)
    unexpected = sorted(violations - allowed_non_reraising)
    assert not unexpected, f"New non-reraising broad except in core/: {unexpected}"
