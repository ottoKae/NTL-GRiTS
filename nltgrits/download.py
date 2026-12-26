"""Bounded LAADS directory discovery and explicit, budgeted file transfers."""

import csv
import hashlib
import io
import json
import netrc
import os
import re
import shutil
import time
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from itertools import islice
from pathlib import Path
from urllib.parse import urlsplit

from .inventory import (
    BASE,
    PATH,
    PRODUCTS,
    TILE,
    doy,
    inventory,
    period_start,
    plan,
    select,
)

GAP = 0.4
ATTEMPTS = 4
CLOUD = "https://data.laadsdaac.earthdatacloud.nasa.gov/prod-lads/"
PROBE_NAME = "VNP46A2.A2024183.h10v04.002.2025037202244.h5"


def register(commands):
    auth = commands.add_parser("auth", help="check Earthdata access")
    check = auth.add_subparsers(required=True).add_parser(
        "check",
        help="inspect local configuration without showing secrets",
        allow_abbrev=False,
    )
    check.add_argument(
        "--online",
        action="store_true",
        help="also request the first 8 bytes of a NASA A2 file",
    )
    check.set_defaults(handler=check_auth)

    find = commands.add_parser(
        "discover", help="list LAADS directories online (no imagery)"
    )
    find.add_argument(
        "--output", type=Path, required=True, help="new manifest directory"
    )
    find.set_defaults(handler=discover)

    get = commands.add_parser(
        "fetch", help="preview a local inventory or download it with --execute"
    )
    get.add_argument("inventory", type=Path)
    get.add_argument("--raw-root", type=Path, required=True)
    get.add_argument("--max-bytes", type=int, required=True)
    for cmd in (check, get):
        cmd.add_argument(
            "--earthdata-cloud",
            action="store_true",
            help="use the LAADS Earthdata Cloud endpoint with Earthdata Login via netrc",
        )
    get.add_argument(
        "--execute",
        action="store_true",
        help="download missing files using Earthdata Login",
    )
    get.set_defaults(handler=fetch)
    for cmd in (find, get):
        required = cmd is find
        cmd.add_argument("--product", choices=PRODUCTS, required=required)
        cmd.add_argument("--start", type=date.fromisoformat, required=required)
        cmd.add_argument("--end", type=date.fromisoformat, required=required)
        area = cmd.add_mutually_exclusive_group(required=required)
        area.add_argument("--tile", action="append")
        area.add_argument("--all-tiles", action="store_true")


def _check_scope(args):
    if args.start and args.end and args.start > args.end:
        raise ValueError("start must be <= end")
    if any(not re.fullmatch(TILE, t) for t in args.tile or []):
        raise ValueError("invalid tile")


def _retry_delay(header, attempt):
    try:
        delay = int(header)
    except ValueError:
        try:
            delay = parsedate_to_datetime(header).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            delay = 0
    return max(2**attempt, delay)


def _credentials():
    host = "urs.earthdata.nasa.gov"
    try:
        try:
            login = netrc.netrc().hosts.get(host)
        except FileNotFoundError:
            path = Path.home() / "_netrc"
            login = (
                netrc.netrc(path).hosts.get(host)
                if os.name == "nt" and path.exists()
                else None
            )
    except (OSError, netrc.NetrcParseError, UnicodeError):
        raise ValueError(
            "invalid Earthdata netrc configuration or permissions"
        ) from None
    if not login:
        raise ValueError("missing netrc entry for urs.earthdata.nasa.gov")
    if not login[0].strip() or not login[2].strip():
        raise ValueError("Earthdata netrc requires both login and password")
    return login[0], login[2]


def _token():
    token = os.getenv("EARTHDATA_TOKEN", "").strip()
    if token and not (token.isascii() and token.isprintable() and " " not in token):
        raise ValueError("invalid EARTHDATA_TOKEN")
    return token


def check_auth(args):
    token = "" if args.earthdata_cloud else _token()
    if not token:
        _credentials()
    if args.online:
        client = _Client(earthdata_cloud=args.earthdata_cloud)
        with client.session:
            client.probe(token)
    print(
        json.dumps(
            {
                "endpoint": "earthdata-cloud" if args.earthdata_cloud else "laads",
                "credential": "token" if token else "netrc",
                "online": "verified" if args.online else "not_tested",
            }
        )
    )


class _Client:
    base = BASE

    def __init__(self, budget=0, *, earthdata_cloud=False):
        try:
            import requests
        except ImportError:
            raise ValueError("install nltgrits[download] for LAADS access") from None

        class EarthdataSession(requests.Session):
            use_login = False

            def rebuild_auth(self, request, response):
                super().rebuild_auth(request, response)
                url = urlsplit(request.url)
                if url.scheme != "https" or url.username is not None:
                    raise ValueError("unsafe Earthdata redirect")
                if self.use_login and url.netloc == "urs.earthdata.nasa.gov":
                    try:
                        request.prepare_auth(_credentials())
                    except UnicodeError:
                        raise ValueError(
                            "invalid Earthdata netrc configuration"
                        ) from None

        self.session = EarthdataSession()
        # Only the Earthdata redirect may consult netrc. Never replace a Bearer token.
        self.session.trust_env = False
        self.earthdata_cloud = earthdata_cloud
        if earthdata_cloud:
            self.base = CLOUD
        self.network_error = requests.RequestException
        self.next_request = 0
        self.budget = budget
        self.transferred = 0

    def file_path(self, g):
        return f"{g.product}/{g.name}" if self.earthdata_cloud else g.path

    def _file_headers(self, token):
        self.session.use_login = not token
        headers = {"Accept-Encoding": "identity"}
        if token:
            headers["Authorization"] = "Bearer " + token
        return headers

    def probe(self, token):
        """Read only the HDF5 signature, even when the server ignores Range."""
        folder = "VNP46A2/" if self.earthdata_cloud else "VNP46A2/2024/183/"
        headers = self._file_headers(token)
        headers["Range"] = "bytes=0-7"
        try:
            with self.session.get(
                self.base + folder + PROBE_NAME,
                headers=headers,
                stream=True,
                timeout=(15, 60),
            ) as response:
                status = response.status_code
                if status not in (200, 206):
                    raise ValueError(f"Earthdata sample unavailable (HTTP {status})")
                if (
                    response.headers.get("Content-Encoding", "identity") != "identity"
                    or response.headers.get("Content-Type", "")
                    .lower()
                    .startswith(("text/html", "application/xhtml+xml"))
                    or (
                        status == 206
                        and not re.fullmatch(
                            r"bytes 0-7/[1-9][0-9]*",
                            response.headers.get("Content-Range", ""),
                        )
                    )
                    or b"".join(islice(response.iter_content(1), 8))
                    != b"\x89HDF\r\n\x1a\n"
                ):
                    raise ValueError("Earthdata sample did not return an HDF5 header")
        except self.network_error:
            raise ValueError("Earthdata sample request failed") from None

    def get(self, relative, part=None, size=0):
        """Retry the full read, including a broken body, with a fresh Range."""
        for attempt in range(ATTEMPTS):
            headers = {"Accept-Encoding": "identity"}
            offset = 0
            if part is not None:
                headers = self._file_headers("" if self.earthdata_cloud else _token())
                validator = part.with_suffix(".validator")
                if part.exists() and validator.exists():
                    tag = validator.read_text(encoding="ascii").strip()
                    if tag and part.stat().st_size:
                        offset = part.stat().st_size
                        headers["Range"] = f"bytes={offset}-"
                        headers["If-Range"] = tag
                if self.transferred + size - offset > self.budget:
                    raise ValueError("transfer exceeds --max-bytes")
            time.sleep(max(0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + GAP
            delay = 2**attempt
            try:
                with self.session.get(
                    self.base + relative, headers=headers, stream=True, timeout=(15, 60)
                ) as response:
                    status = response.status_code
                    if status in {408, 429, 500, 502, 503, 504}:
                        delay = _retry_delay(
                            response.headers.get("Retry-After", ""), attempt
                        )
                        reason = f"HTTP {status}"
                    elif status not in (200, 206):
                        raise ValueError(f"HTTP {status}")
                    elif (
                        response.headers.get("Content-Encoding", "identity")
                        != "identity"
                    ):
                        raise ValueError("unexpected content encoding")
                    elif part is None:
                        if status != 200:
                            raise ValueError(f"directory HTTP {status}")
                        body = response.content
                        if len(body) != int(
                            response.headers.get("Content-Length", len(body))
                        ):
                            raise ConnectionError("truncated directory")
                        return body.decode("utf-8-sig")
                    else:
                        before = self.transferred
                        try:
                            self._copy(response, part, validator, offset, size)
                        finally:
                            # Chunked reads may leave tell() at zero. On truncation,
                            # a fixed-length stream may have buffered more than it yielded.
                            self.transferred = max(
                                self.transferred, before + response.raw.tell()
                            )
                        return
            except (self.network_error, ConnectionError, TimeoutError) as exc:
                reason = type(exc).__name__
            if attempt + 1 == ATTEMPTS:
                raise ValueError(f"{reason} after {ATTEMPTS} attempts")
            self.next_request = time.monotonic() + delay

    def _copy(self, response, part, validator, offset, size):
        headers = response.headers
        if (
            headers.get("Content-Type", "")
            .lower()
            .startswith(("text/html", "application/xhtml+xml"))
        ):
            raise ValueError("unexpected HTML instead of HDF5")
        if response.status_code == 206:
            if (
                not offset
                or headers.get("Content-Range") != f"bytes {offset}-{size - 1}/{size}"
            ):
                raise ValueError("invalid Content-Range")
            tag = validator.read_text(encoding="ascii").strip()
            if (
                headers.get("ETag" if tag.startswith('"') else "Last-Modified", tag)
                != tag
            ):
                raise ValueError("range validator changed")
        else:
            offset = 0
        length = size - offset
        if int(headers.get("Content-Length", length)) != length:
            raise ValueError("wrong Content-Length")
        if self.transferred + length > self.budget:
            raise ValueError("transfer exceeds --max-bytes")
        # Never append a full response to previous scratch bytes.
        with part.open("ab" if offset else "wb") as stream:
            if not offset:
                etag = headers.get("ETag", "")
                tag = etag if etag.startswith('"') else headers.get("Last-Modified", "")
                validator.write_text(tag, encoding="ascii")
            for block in response.iter_content(65536):
                self.transferred += len(block)
                if len(block) > length:
                    raise ValueError("excess response data")
                stream.write(block)
                length -= len(block)
            if length:
                raise ConnectionError("truncated response")
            stream.flush()
            os.fsync(stream.fileno())


def _listing(client, path):
    rows = csv.DictReader(io.StringIO(client.get(path + ".csv")), strict=True)
    if not {"name", "size"}.issubset(rows.fieldnames or ()):
        raise ValueError("invalid LAADS directory header")
    entries = {}
    for row in rows:
        name, size = row["name"], row["size"]
        if (
            None in row
            or None in row.values()
            or not name
            or name in entries
            or not size
            or not size.isdecimal()
        ):
            raise ValueError("invalid or duplicate LAADS row")
        entries[name] = int(size)
    return entries


def _granules(client, folder, tiles):
    files = []
    listed = 0
    for name, size in _listing(client, folder).items():
        if not name.lower().endswith(".h5"):
            continue
        rel = f"{folder}/{name}"
        match = PATH.fullmatch(rel)
        if not match or not size:
            raise ValueError("unexpected Black Marble granule")
        listed += 1
        if not tiles or match["t"] in tiles:
            files.append((rel, size, BASE + rel))
    return listed, files


def discover(args):
    _check_scope(args)
    client = _Client()
    out = args.output
    out.mkdir(parents=True)
    scope = {
        "product": args.product,
        "start": str(args.start),
        "end": str(args.end),
        "tiles": args.tile,
    }
    (out / "scope.json").write_text(json.dumps(scope, indent=2), encoding="utf-8")
    scratch = out / "inventory.csv.part"
    selected = failed = 0
    with (
        client.session,
        scratch.open("x", encoding="utf-8", newline="") as data,
        (out / "directories.csv").open("x", encoding="utf-8", newline="") as dirs,
        (out / "failures.csv").open("x", encoding="utf-8", newline="") as errors,
    ):
        files, status, failures = map(csv.writer, (data, dirs, errors))
        files.writerow(["relative_path", "size_bytes", "url"])
        status.writerow(["product", "date", "status", "listed", "selected"])
        failures.writerow(["type", "relative_path", "reason"])
        for year in range(args.start.year, args.end.year + 1):
            prefix = f"{args.product}/{year:04}"
            try:
                days = set()
                for name, size in _listing(client, prefix).items():
                    if not size:
                        if not re.fullmatch(r"[0-9]{3}", name):
                            raise ValueError("invalid day directory")
                        days.add(doy(year, name))
            except (ValueError, OSError, csv.Error) as exc:
                days = None
                failures.writerow(["directory", prefix, str(exc)])
                failed += 1
            first = max(args.start, date(year, 1, 1))
            last = min(args.end, date(year, 12, 31))
            for i in range((last - first).days + 1):
                day = first + timedelta(days=i)
                if day != period_start(args.product, day) and (
                    not days or day not in days
                ):
                    continue
                key = (args.product, day)
                if days is None:
                    status.writerow((*key, "failed", "", ""))
                elif day not in days:
                    status.writerow((*key, "not_listed", 0, 0))
                else:
                    folder = f"{prefix}/{day:%j}"
                    try:
                        count, rows = _granules(client, folder, args.tile)
                    except (ValueError, OSError, csv.Error) as exc:
                        failures.writerow(["directory", folder, str(exc)])
                        status.writerow((*key, "failed", "", ""))
                        failed += 1
                        continue
                    files.writerows(rows)
                    status.writerow((*key, "ok", count, len(rows)))
                    selected += len(rows)
        data.flush()
        if selected:
            try:
                plan(inventory(scratch))
            except ValueError as exc:
                failures.writerow(["inventory", scratch.name, str(exc)])
                raise
    if failed:
        raise ValueError(f"{failed} directory failures; see {out / 'failures.csv'}")
    final = out / "inventory.csv"
    scratch.rename(final)
    print(json.dumps({"inventory": str(final), "granules": selected}))


def _receipt_hashes(root, entries):
    """Index previous successful transfers once, scoped to exact source paths."""
    logs = root / "_download_logs"
    if not logs.exists():
        return {}
    selected = {g.path for g in entries}
    hashes = {}
    for run in logs.iterdir():
        if not run.name.startswith("fetch-") or not run.is_dir():
            continue
        path = run / "files.csv"
        if not path.is_file():
            continue
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"unsafe download receipt: {path}")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream, strict=True):
                rel = row.get("relative_path")
                if rel not in selected:
                    continue
                sha = row.get("sha256") or ""
                if not re.fullmatch("[0-9a-f]{64}", sha):
                    raise ValueError(f"invalid receipt SHA-256 for {rel} in {path}")
                if hashes.setdefault(rel, sha) != sha:
                    raise ValueError(f"conflicting receipt SHA-256 for {rel} in {logs}")
    return hashes


def _verify(path, g, expected_sha=None):
    import h5py

    from .blackmarble import scalar

    if path.stat().st_size != g.size:
        raise ValueError(f"size mismatch: {g.name}")
    with h5py.File(path, "r") as hdf:
        if scalar(hdf.attrs.get("LocalGranuleID", "")) != g.name:
            raise ValueError(f"invalid LocalGranuleID: {g.name}")
    with path.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    if expected_sha is not None and sha != expected_sha:
        raise ValueError(f"receipt SHA-256 mismatch: {g.name}")
    return sha


def _target(root, g):
    target = root / g.path
    if target.is_symlink() or not target.resolve().is_relative_to(root):
        raise ValueError("unsafe destination")
    return target


def _download(client, root, g, expected_sha):
    target = _target(root, g)
    if target.exists():
        return "existing", _verify(target, g, expected_sha)
    target.parent.mkdir(parents=True, exist_ok=True)
    suffix = ".nlt.cloud.part" if client.earthdata_cloud else ".nlt.part"
    part = target.with_name(g.name + suffix)
    validator = part.with_suffix(".validator")
    for tmp in (part, validator):
        if tmp.is_symlink() or (tmp.exists() and tmp.stat().st_nlink != 1):
            raise ValueError("unsafe scratch path")
    if part.exists() and part.stat().st_size > g.size:
        raise ValueError(f"oversized partial: {g.name}")
    if not part.exists() or part.stat().st_size < g.size:
        client.get(client.file_path(g), part, g.size)
    sha = _verify(part, g, expected_sha)
    # Atomic, no-replace publication on filesystems that support hard links.
    os.link(part, target)
    part.unlink()
    validator.unlink(missing_ok=True)
    return "downloaded", sha


def fetch(args):
    _check_scope(args)
    entries = list(
        select(args.inventory, args.product, args.start, args.end, args.tile)
    )
    plan(entries)
    if args.tile and set(args.tile) != {g.tile for g in entries}:
        raise ValueError("requested tile absent from inventory")
    root = args.raw_root.resolve()
    parent = next((p for p in (root, *root.parents) if p.exists()), None)
    if parent is None or not parent.is_dir():
        raise ValueError("raw root must be on a mounted filesystem under a directory")
    pending = 0
    for g in entries:
        target = _target(root, g)
        if not target.exists():
            pending += g.size
        elif not args.execute and (
            not target.is_file() or target.stat().st_size != g.size
        ):
            raise ValueError(f"existing file size mismatch: {g.name}")
    free = shutil.disk_usage(parent).free
    summary = {
        "granules": len(entries),
        "listed_bytes": sum(g.size for g in entries),
        "pending_bytes": pending,
        "free_bytes": free,
        "max_bytes": args.max_bytes,
        "execute": args.execute,
        "endpoint": "earthdata-cloud" if args.earthdata_cloud else "laads",
    }
    print(json.dumps(summary), flush=True)
    if pending > args.max_bytes or pending > free:
        raise ValueError("insufficient budget or disk space")
    if not args.execute:
        return
    from .locking import writer_lock

    client = _Client(args.max_bytes, earthdata_cloud=args.earthdata_cloud)
    logs = root / "_download_logs"
    if not logs.resolve().is_relative_to(root):
        raise ValueError("unsafe log directory")
    with client.session, writer_lock(logs / "fetch.lock"):
        previous = _receipt_hashes(root, entries)
        run = logs / datetime.now(UTC).strftime("fetch-%Y%m%dT%H%M%S%fZ")
        run.mkdir()
        with (run / "inventory.csv").open(
            "x", encoding="utf-8", newline=""
        ) as snapshot:
            writer = csv.writer(snapshot)
            writer.writerow(["relative_path", "size_bytes", "url"])
            writer.writerows((g.path, g.size, BASE + g.path) for g in entries)
        (run / "budget.json").write_text(
            json.dumps(summary, indent=2), encoding="utf-8"
        )
        with (
            (run / "files.csv").open("x", encoding="utf-8", newline="") as files,
            (run / "failures.csv").open("x", encoding="utf-8", newline="") as errors,
        ):
            report, failures = csv.writer(files), csv.writer(errors)
            report.writerow(
                "relative_path status size_bytes sha256 url transferred_bytes".split()
            )
            failures.writerow(["type", "relative_path", "reason", "transferred_bytes"])
            for g in entries:
                before = client.transferred
                try:
                    state, sha = _download(client, root, g, previous.get(g.path))
                except (ValueError, OSError, KeyboardInterrupt) as exc:
                    reason = str(exc) or type(exc).__name__
                    failures.writerow(
                        ["file", g.path, reason, client.transferred - before]
                    )
                    raise
                url = client.base + client.file_path(g)
                report.writerow(
                    [g.path, state, g.size, sha, url, client.transferred - before]
                )
                files.flush()
    print(json.dumps({"receipt": str(run), "transferred_bytes": client.transferred}))
