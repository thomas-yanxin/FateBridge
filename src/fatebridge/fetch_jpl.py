"""Install a pinned full DE441 kernel or prepare a continuous source span.

Full-file identity uses a local content pin. Span identity uses HTTP ranges and a shared ETag.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import struct
import sys
import tempfile
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, Protocol, TypedDict

from fatebridge.core.ephemeris_download import (
    DEFAULT_TIMEOUT_SECONDS,
    build_tls_context,
)
from fatebridge.core.ephemeris_installation import (
    default_jpl_dir,
    ephemeris_path_fits,
)
from fatebridge.core.ephemeris_runtime import bump_ephemeris_generation
from fatebridge.core.jpl_ephemeris import jpl_header


@dataclass(frozen=True)
class _KernelSpec:
    filename: str
    url: str
    bytes: int
    start_jd_tdb: float
    end_jd_tdb: float


class KernelVerification(TypedDict):
    filename: str
    bytes: int
    time_scale: Literal["TDB"]
    start_julian_day_tdb: float
    end_julian_day_tdb: float
    de_number: int
    file_content_verified: bool
    astronomical_accuracy_certified: bool


class AcquisitionReceipt(TypedDict, total=False):
    existing_verified_file_reused: bool
    network_request_performed: bool
    url: str
    expected_bytes: int
    verification_disabled: bool
    http_status: int
    headers: dict[str, str]
    received_bytes: int
    file_content_verified: bool
    final_metadata: KernelVerification


class DownloadProgress(Protocol):
    def __call__(self, received_bytes: int, expected_bytes: int, /) -> None: ...


DE441: Final = _KernelSpec(
    "linux_m13000p17000.441",
    "https://ssd.jpl.nasa.gov/ftp/eph/planets/Linux/de441/linux_m13000p17000.441",
    2788676624,
    -3027215.5,
    7930192.5,
)
CHUNK = 1024 * 1024
PROGRESS_INTERVAL_BYTES = 256 * 1024 * 1024


def _signature(path: Path) -> tuple[int, int, int, int]:
    state = path.stat()
    return state.st_dev, state.st_ino, state.st_size, state.st_mtime_ns


def _verify(path: Path, spec: _KernelSpec) -> KernelVerification:
    if path.is_symlink() or not path.is_file():
        raise ValueError("Kernel must be a regular file, not a symlink")
    original_device, original_inode, original_size_bytes, original_mtime_ns = (
        _signature(path)
    )
    if original_size_bytes != spec.bytes:
        raise ValueError("Kernel size does not match the fixed content pin")
    header = jpl_header(path)
    if (
        header["start_julian_day_tdb"] != spec.start_jd_tdb
        or header["end_julian_day_tdb"] != spec.end_jd_tdb
        or _signature(path)
        != (original_device, original_inode, original_size_bytes, original_mtime_ns)
    ):
        raise ValueError("Kernel header or file changed during verification")
    return {
        "filename": spec.filename,
        "bytes": spec.bytes,
        "time_scale": "TDB",
        "start_julian_day_tdb": spec.start_jd_tdb,
        "end_julian_day_tdb": spec.end_jd_tdb,
        "de_number": header["de_number"],
        "file_content_verified": True,
        "astronomical_accuracy_certified": False,
    }


def verify_de441(path: Path) -> KernelVerification:
    return _verify(path, DE441)


def default_dest() -> Path:
    return default_jpl_dir()


def _acquire(
    destination: Path,
    spec: _KernelSpec,
    *,
    ca_file: Path | None = None,
    progress: DownloadProgress | None = None,
    receipt: AcquisitionReceipt | None = None,
) -> Path:
    if not ephemeris_path_fits(destination, filename=spec.filename):
        raise ValueError(
            "Choose a destination within native path limits and without search-path delimiters"
        )
    target = destination / spec.filename
    if target.exists() or target.is_symlink():
        _verify(target, spec)
        if receipt is not None:
            receipt["existing_verified_file_reused"] = True
            receipt["network_request_performed"] = False
        return target
    destination.mkdir(parents=True, exist_ok=True)
    descriptor, staging_name = tempfile.mkstemp(
        prefix=".de441-download-", dir=destination
    )
    pending = Path(staging_name)
    operational: AcquisitionReceipt = receipt if receipt is not None else {}
    operational.update(
        {
            "url": spec.url,
            "expected_bytes": spec.bytes,
            "verification_disabled": False,
            "network_request_performed": False,
        }
    )
    try:
        with os.fdopen(descriptor, "wb") as output:
            context = build_tls_context(ca_file)
            request = urllib.request.Request(
                spec.url,
                headers={
                    "User-Agent": "FateBridge-data/1.0",
                    "Accept-Encoding": "identity",
                },
            )
            operational["network_request_performed"] = True
            with urllib.request.urlopen(
                request, timeout=DEFAULT_TIMEOUT_SECONDS, context=context
            ) as response:
                operational["http_status"] = response.status
                operational["headers"] = dict(response.headers.items())
                if response.status != 200 or response.headers.get("Content-Range"):
                    raise ValueError(
                        "Full acquisition requires an unambiguous HTTP 200 response"
                    )
                length = response.headers.get("Content-Length")
                if length is not None and int(length) != spec.bytes:
                    raise ValueError(
                        "Server Content-Length differs from the fixed kernel size"
                    )
                received = 0
                for block in iter(lambda: response.read(CHUNK), b""):
                    received += len(block)
                    operational["received_bytes"] = received
                    if received > spec.bytes:
                        raise ValueError(
                            "Server returned more bytes than the fixed kernel size"
                        )
                    output.write(block)
                    if progress is not None:
                        progress(received, spec.bytes)
                output.flush()
                os.fsync(output.fileno())
        metadata = _verify(pending, spec)
        # note (installation): Publish an exclusive hard link so an existing file survives.
        try:
            os.link(pending, target)
        except FileExistsError:
            _verify(target, spec)
        operational["file_content_verified"] = True
        operational["final_metadata"] = metadata
        bump_ephemeris_generation()
        return target
    finally:
        pending.unlink(missing_ok=True)


def fetch_de441(
    destination: Path | None = None,
    *,
    ca_file: Path | None = None,
    progress: DownloadProgress | None = None,
    receipt: AcquisitionReceipt | None = None,
) -> Path:
    return _acquire(
        destination if destination is not None else default_dest(),
        DE441,
        ca_file=ca_file,
        progress=progress,
        receipt=receipt,
    )


DE441_URL = DE441.url
RECORD_BYTES = 8144
CHUNK_RECORDS = 4096


def january_first(year: int) -> float:
    previous = year - 1
    return (
        1721425.5 + previous * 365 + previous // 4 - previous // 100 + previous // 400
    )


def original_header(raw: bytes) -> tuple[float, float]:
    if len(raw) != RECORD_BYTES:
        raise ValueError("Incomplete original DE441 header")
    begin, end, step = struct.unpack_from("<3d", raw, 2652)
    if not (
        struct.unpack_from("<i", raw, 2840)[0] == 441
        and step == 32
        and math.isfinite(begin)
        and math.isfinite(end)
        and begin < end
        and (end - begin) % step == 0
        and struct.unpack_from("<d", raw, 2680)[0] == 149597870.7
        and 81 < struct.unpack_from("<d", raw, 2688)[0] < 82
        and struct.unpack_from("<3i", raw, 2696 + 9 * 12)[0:] == (441, 13, 8)
        and struct.unpack_from("<3i", raw, 2844) == (899, 10, 4)
    ):
        raise ValueError("Unsupported original DE441 direct-access layout")
    return begin, end


def source_range(
    start: int,
    size: int,
    etag: str | None = None,
    *,
    ca_file: Path | None = None,
) -> tuple[bytes, dict[str, str]]:
    end = start + size - 1
    headers = {
        "Range": f"bytes={start}-{end}",
        "Accept-Encoding": "identity",
        "User-Agent": "FateBridge complete DE441 span preparer",
    }
    if etag is not None:
        headers["If-Match"] = etag
    request = urllib.request.Request(DE441_URL, headers=headers)
    with urllib.request.urlopen(
        request,
        context=build_tls_context(ca_file),
        timeout=DEFAULT_TIMEOUT_SECONDS,
    ) as response:
        raw = response.read(size + 1)
        identity_fields = {"content-range": "Content-Range", "etag": "ETag"}
        volatile_headers = frozenset(
            {
                "date",
                "expires",
                "age",
                "set-cookie",
                "cf-ray",
                "x-request-id",
                "x-amz-request-id",
                "via",
                "x-cache",
            }
        )
        received = {
            identity_fields.get(name.lower(), name): value
            for name, value in response.headers.items()
            if name.lower() not in volatile_headers
        }
        content_range = re.fullmatch(
            r"bytes ([0-9]+)-([0-9]+)/([0-9]+)",
            received.get("Content-Range", ""),
            flags=re.IGNORECASE,
        )
        if (
            response.status != 206
            or len(raw) != size
            or content_range is None
            or (int(content_range[1]), int(content_range[2])) != (start, end)
            or int(content_range[3]) <= end
            or not received.get("ETag")
            or (etag is not None and received["ETag"] != etag)
        ):
            raise ValueError("Original DE441 byte range or source identity changed")
    return raw, received


def prepare(
    output: Path,
    start_year: int,
    end_year: int,
    *,
    ca_file: Path | None = None,
) -> dict[str, object]:
    if not 1 <= start_year < end_year <= 10000:
        raise ValueError("Require 1 <= start-year < end-year <= 10000")
    manifest_path = output.with_suffix(output.suffix + ".manifest.json")
    partial = output.with_suffix(output.suffix + ".partial")
    if any(path.exists() for path in (output, manifest_path, partial)):
        raise ValueError("An output, manifest or partial source already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    ranges: list[dict[str, int | str]] = []
    manifest: dict[str, object] = {
        "format": "fatebridge_complete_de441_span_v1",
        "source_url": DE441_URL,
        "output": output.name,
        "requested_start_year": start_year,
        "requested_end_year_exclusive": end_year,
        "time_scale": "TDB",
        "guard_days_each_side": 32,
        "all_bodies_and_coefficients_retained": True,
        "runtime_default_changed": False,
        "status": "planned",
        "ranges": ranges,
    }

    def save() -> None:
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    save()
    try:
        raw, headers = (
            source_range(0, 2 * RECORD_BYTES, ca_file=ca_file)
            if ca_file is not None
            else source_range(0, 2 * RECORD_BYTES)
        )
        header, constants = raw[:RECORD_BYTES], raw[RECORD_BYTES:]
        begin, end = original_header(header)
        total = int(headers["Content-Range"].split("/")[1])
        if total != (int((end - begin) / 32) + 2) * RECORD_BYTES:
            raise ValueError("Original DE441 object length and header disagree")
        first = math.floor((january_first(start_year) - 32 - begin) / 32)
        stop = math.ceil((january_first(end_year) + 32 - begin) / 32)
        if not 0 <= first < stop <= (end - begin) / 32:
            raise ValueError("Requested complete span exceeds official source coverage")
        actual_begin, actual_end = begin + first * 32, begin + stop * 32
        modified = bytearray(header)
        title = b"FateBridge complete continuous DE441 span; original coefficient words retained"
        modified[:252] = title.ljust(252, b" ")
        struct.pack_into("<2d", modified, 2652, actual_begin, actual_end)
        manifest.update(
            status="downloading",
            original_object_bytes=total,
            original_headers=headers,
            original_first_record=first,
            record_count=stop - first,
            start_julian_day_tdb=actual_begin,
            end_julian_day_tdb=actual_end,
            header_modified_byte_ranges=[[0, 251], [2652, 2667]],
            downloaded_coefficient_bytes=0,
        )
        save()
        downloaded = 0
        with partial.open("xb") as target:
            target.write(modified)
            target.write(constants)
            for index in range(first, stop, CHUNK_RECORDS):
                count = min(CHUNK_RECORDS, stop - index)
                offset, size = (index + 2) * RECORD_BYTES, count * RECORD_BYTES
                manifest["active_range"] = {"start": offset, "bytes": size}
                save()
                block, response_headers = (
                    source_range(offset, size, headers["ETag"], ca_file=ca_file)
                    if ca_file is not None
                    else source_range(offset, size, headers["ETag"])
                )
                if int(response_headers["Content-Range"].split("/")[1]) != total:
                    raise ValueError("Original DE441 object extent changed")
                for k in range(count):
                    record = block[k * RECORD_BYTES : (k + 1) * RECORD_BYTES]
                    values = struct.unpack("<1018d", record)
                    expected = begin + (index + k) * 32
                    if values[:2] != (expected, expected + 32) or not all(
                        math.isfinite(value) for value in values
                    ):
                        raise ValueError(
                            "Nonconsecutive or nonfinite original DE441 record"
                        )
                target.write(block)
                ranges.append({"start": offset, "bytes": size})
                downloaded += size
                manifest["downloaded_coefficient_bytes"] = downloaded
                save()
                print(
                    f"DE441 {index + count - first}/{stop - first} complete records",
                    flush=True,
                )
        info = jpl_header(partial)
        if (info["start_julian_day_tdb"], info["end_julian_day_tdb"]) != (
            actual_begin,
            actual_end,
        ):
            raise ValueError("Prepared native source extent changed")
        manifest.update(
            status="ready",
            active_range=None,
            output_bytes=partial.stat().st_size,
        )
        partial.rename(output)
        save()
    except (OSError, ValueError, struct.error) as error:
        manifest.update(
            status="failed", error_type=type(error).__name__, error=str(error)
        )
        save()
        raise
    return manifest


def verify(output: Path) -> dict[str, object]:
    loaded: object = json.loads(
        output.with_suffix(output.suffix + ".manifest.json").read_text()
    )
    if not isinstance(loaded, dict):
        raise ValueError("The source manifest must be a JSON object")
    manifest: dict[str, object] = loaded
    if manifest["status"] != "ready" or manifest["output"] != output.name:
        raise ValueError("The source manifest is not ready or bound to this basename")
    info = jpl_header(output)
    if (
        output.stat().st_size != manifest["output_bytes"]
        or info["start_julian_day_tdb"] != manifest["start_julian_day_tdb"]
        or info["end_julian_day_tdb"] != manifest["end_julian_day_tdb"]
    ):
        raise ValueError("The prepared source bytes or extent changed")
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dest",
        type=Path,
        default=None,
        help="target directory (default: $FATEBRIDGE_HOME/jpl-de441 or ~/.fatebridge/jpl-de441)",
    )
    parser.add_argument(
        "--output", type=Path, help="prepare or verify a continuous span at this path"
    )
    parser.add_argument("--start-year", type=int)
    parser.add_argument(
        "--end-year", type=int, help="exclusive end of the requested continuous span"
    )
    parser.add_argument(
        "--ca-file",
        type=Path,
        help="optional trusted CA bundle; TLS verification stays enabled",
    )
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args(argv)
    if args.output is not None:
        if args.dest is not None:
            parser.error("--output span mode cannot be combined with --dest")
        if args.verify_only:
            if args.start_year is not None or args.end_year is not None:
                parser.error(
                    "span --verify-only uses the saved manifest, not year arguments"
                )
        try:
            output_path = args.output.expanduser()
            ca_file = args.ca_file.expanduser() if args.ca_file is not None else None
            if args.verify_only:
                result = verify(output_path)
            else:
                start_year: int | None = args.start_year
                end_year: int | None = args.end_year
                if start_year is None or end_year is None:
                    parser.error(
                        "span preparation requires --start-year and --end-year"
                    )
                result = prepare(output_path, start_year, end_year, ca_file=ca_file)
        except (OSError, ValueError) as error:
            print(f"error: {error}", file=sys.stderr)
            return 1
        print(json.dumps(result, indent=2))
        return 0
    if args.start_year is not None or args.end_year is not None:
        parser.error("year arguments require --output span mode")
    ca_file = args.ca_file.expanduser() if args.ca_file is not None else None
    try:
        destination = (
            args.dest.expanduser() if args.dest is not None else default_dest()
        )
        path = destination / DE441.filename
        if args.verify_only:
            verify_de441(path)
        else:
            last_milestone = -1

            def progress(received_bytes: int, total_bytes: int) -> None:
                nonlocal last_milestone
                milestone = received_bytes // PROGRESS_INTERVAL_BYTES
                if milestone != last_milestone or received_bytes == total_bytes:
                    print(f"DE441 {received_bytes}/{total_bytes} bytes", flush=True)
                    last_milestone = milestone

            path = fetch_de441(destination, ca_file=ca_file, progress=progress)
    except (OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"Full content pin verified: {path}")
    if args.verify_only and not ephemeris_path_fits(
        destination, filename=DE441.filename
    ):
        print(
            "Swiss Ephemeris cannot load the file from this path. "
            "Copy the verified file to a Swiss-compatible directory before use."
        )
    elif (
        destination.resolve() == default_jpl_dir().resolve()
        and not os.environ.get("SE_EPHE_PATH")
        and ephemeris_path_fits(destination, filename=DE441.filename)
    ):
        print(
            f"Select explicitly with FATEBRIDGE_JPL_FILE={DE441.filename} (FateBridge auto-discovers {destination} when SE_EPHE_PATH is unset); restart the client before use."
        )
    else:
        print(
            f"Select explicitly with SE_EPHE_PATH={destination} and FATEBRIDGE_JPL_FILE={DE441.filename}; restart the client before use."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
