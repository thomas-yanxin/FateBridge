"""Load a fixed-star catalogue independently of the physical ephemeris path."""

from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from typing import Iterator

from fatebridge.core.ephemeris_installation import ephemeris_path_fits
from fatebridge.core.ephemeris_runtime import (
    configured_ephemeris_path,
    preserve_ephemeris_path,
)


def _matching_existing_catalogue_dir(catalogue_bytes: bytes) -> Path | None:
    package_data = Path(__file__).resolve().parent.parent / "data"
    candidates = (
        package_data / "western_stars",
        package_data / "guolao",
    )
    for directory in candidates:
        star_file = directory / "sefstars.txt"
        try:
            if (
                star_file.is_file()
                and ephemeris_path_fits(directory)
                and star_file.read_bytes() == catalogue_bytes
            ):
                return directory
        except OSError:
            continue
    return None


@contextmanager
def fixed_star_catalogue(native: ModuleType, catalogue_bytes: bytes) -> Iterator[None]:
    """Load the verified bytes, then use the operator path for sky calculations.

    In Swiss 2.10.03, fixstar2_mag loads the same catalogue as fixstar2.
    set_ephe_path resets planetary files but retains those parsed star records.
    close clears the catalogue at both ends of the scope.
    """
    with preserve_ephemeris_path(initialize_path=False):
        selected = configured_ephemeris_path() or ""
        native.close()
        try:
            short_root = "/tmp" if os.name != "nt" and Path("/tmp").is_dir() else None
            try:
                tmp_ctx = TemporaryDirectory(prefix="fb-star-input-", dir=short_root)
                tmp_dir = tmp_ctx.__enter__()
            except OSError:
                existing_dir = _matching_existing_catalogue_dir(catalogue_bytes)
                if existing_dir is None:
                    raise
                operator = os.environ.pop("SE_EPHE_PATH", None)
                try:
                    native.set_ephe_path(str(existing_dir))
                    native.fixstar2_mag("1")
                finally:
                    if operator is not None:
                        os.environ["SE_EPHE_PATH"] = operator
                    native.set_ephe_path(selected)
                yield
                return
            try:
                path = Path(tmp_dir)
                if not ephemeris_path_fits(path):
                    raise ValueError(
                        "Temporary fixed-star directory is not a valid Swiss path"
                    )
                (path / "sefstars.txt").write_bytes(catalogue_bytes)
                operator = os.environ.pop("SE_EPHE_PATH", None)
                try:
                    native.set_ephe_path(tmp_dir)
                    native.fixstar2_mag("1")
                finally:
                    if operator is not None:
                        os.environ["SE_EPHE_PATH"] = operator
                    # Release Swiss's open catalogue handle before removing
                    # the temporary file. The parsed records stay loaded.
                    native.set_ephe_path(selected)
            finally:
                tmp_ctx.__exit__(None, None, None)
            yield
        finally:
            native.close()
