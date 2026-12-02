"""Skip published package versions before building or requesting a PyPI token."""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen


def package_name(
    pyproject_path: Path = Path(__file__).resolve().parents[1] / "pyproject.toml",
) -> str:
    """Read [project].name from pyproject.toml without extra dependencies."""
    in_project = False
    for raw in pyproject_path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("["):
            in_project = line == "[project]"
            continue
        if in_project and line.startswith("name"):
            key, sep, value = line.partition("=")
            if sep and key.strip() == "name":
                name = ast.literal_eval(value.strip())
                if isinstance(name, str) and name.strip():
                    return name
    return "fatebridge"


def package_version(path: Path) -> str:
    """Read the static version without importing the package or its dependencies."""
    module = ast.parse(path.read_text(encoding="utf-8"))
    for node in module.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in node.targets
        ):
            version = ast.literal_eval(node.value)
            if isinstance(version, str) and version.strip():
                return version
            break
    raise ValueError("Package must declare a nonempty static __version__ string")


def already_published(version: str) -> bool:
    """Only a missing version (404) permits publishing; other failures stop CI."""
    name = package_name()
    url = f"https://pypi.org/pypi/{quote(name, safe='')}/{quote(version, safe='')}/json"
    try:
        with urlopen(url, timeout=30) as response:
            payload: object = json.load(response)
    except HTTPError as error:
        if error.code == 404:
            return False
        else:
            raise
    if not isinstance(payload, dict):
        raise ValueError("PyPI returned a non-object JSON payload")
    files = payload["urls"]
    if not isinstance(files, list):
        raise ValueError("PyPI returned an invalid release file list")
    return bool(files)


def main() -> int:
    """Check whether the current package version is already published on PyPI."""
    version = package_version(Path("src/fatebridge/__init__.py"))
    tag = os.environ.get("RELEASE_TAG", "")
    if tag and not tag.startswith("v"):
        message = f"release tag {tag!r}: non-package release; skip build and publish"
        print(message)
        if output := os.environ.get("GITHUB_OUTPUT"):
            with Path(output).open("a", encoding="utf-8") as stream:
                stream.write("should_publish=false\n")
                stream.write(f"version={version}\n")
        if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
            with Path(summary).open("a", encoding="utf-8") as stream:
                stream.write(message + "\n")
        return 0
    if tag and tag != f"v{version}":
        raise ValueError(f"Release tag {tag!r} does not match v{version}")
    should_publish = not already_published(version)
    message = (
        f"fatebridge {version}: new version; build and publish"
        if should_publish
        else f"fatebridge {version}: already on PyPI; skip build and publish"
    )
    print(message)
    if output := os.environ.get("GITHUB_OUTPUT"):
        with Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"should_publish={str(should_publish).lower()}\n")
            stream.write(f"version={version}\n")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            stream.write(message + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
