"""Download and verify FateBridge offline ephemeris datasets from GitHub Releases."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from fatebridge.core import de440_solar
from fatebridge.core.ephemeris_download import (
    ALL_DATASETS,
    fetch_datasets_report,
)
from fatebridge.core.ephemeris_runtime import bump_ephemeris_generation
from fatebridge.utils.errors import EPHEMERIS_DOWNLOAD_ERROR_CODE, ParameterError
from fatebridge.utils.runtime import load_runtime_env


def _emit_error(payload: dict[str, object], code: int) -> int:
    print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    return code


def _dataset_choice(value: str) -> str:
    allowed = (*ALL_DATASETS, "all")
    if value not in allowed:
        raise argparse.ArgumentTypeError(
            f"invalid choice: {value!r} (choose from {', '.join(allowed)})"
        )
    return value


def build_fetch_data_parser(
    parser: argparse.ArgumentParser | None = None,
) -> argparse.ArgumentParser:
    target = parser or argparse.ArgumentParser(
        description=(
            "Download and verify high-precision offline ephemeris datasets for FateBridge."
        )
    )
    target.add_argument(
        "datasets",
        nargs="*",
        type=_dataset_choice,
        metavar="{" + ",".join([*ALL_DATASETS, "all"]) + "}",
        default=[],
        help=(
            "Datasets to download or verify (default: de440_solar). "
            "'se1' is the base 1800-2399 subset (*_18.se1); use 'python -m fatebridge.fetch_ephe --profile human_design' "
            "for extended century blocks. 'all' selects all GitHub Release datasets (de440_solar, de441, solar_spk)."
        ),
    )
    target.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="Override target directory (only valid when fetching a single dataset).",
    )
    target.add_argument(
        "--base-url",
        default=None,
        help="Mirror base URL for release assets (default: official GitHub Releases).",
    )
    target.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional path to a custom release manifest JSON file.",
    )
    target.add_argument(
        "--ca-file",
        type=Path,
        default=None,
        help="Optional PEM CA bundle for TLS verification.",
    )
    policy = target.add_mutually_exclusive_group()
    policy.add_argument(
        "--force",
        action="store_true",
        help="Re-download files even when local verified copies already exist.",
    )
    policy.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify existing local files offline without downloading.",
    )
    target.add_argument(
        "--pretty",
        action="store_true",
        default=False if parser is None else argparse.SUPPRESS,
        help="Indent JSON output.",
    )
    return target


def run_fetch_data(args: argparse.Namespace) -> dict[str, object]:
    report = fetch_datasets_report(
        args.datasets,
        dest=args.dest,
        base_url=args.base_url,
        force=args.force,
        verify_only=args.verify_only,
        ca_file=args.ca_file,
        manifest=args.manifest,
    )
    if not args.verify_only:
        bump_ephemeris_generation()
        de440_solar.cache_clear()
    return report


def main(argv: Sequence[str] | None = None) -> int:
    load_runtime_env()
    parser = build_fetch_data_parser()
    args = parser.parse_args(argv)
    try:
        report = run_fetch_data(args)
    except ParameterError as error:
        return _emit_error(error.as_result(), 2)
    except ValueError as error:
        return _emit_error(
            {
                "error": str(error),
                "error_code": EPHEMERIS_DOWNLOAD_ERROR_CODE,
                "status_code": 503,
                "retryable": False,
            },
            1,
        )
    except OSError as error:
        return _emit_error(
            {
                "error": str(error),
                "error_code": EPHEMERIS_DOWNLOAD_ERROR_CODE,
                "status_code": 503,
                "retryable": True,
            },
            1,
        )
    if getattr(args, "pretty", False):
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(report, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
