"""Exercise discovery and file transfers on a loopback-only HTTP mirror."""

import argparse
import csv
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import urlsplit

import h5py
import pytest
import requests

from nltgrits import download
from nltgrits.inventory import BASE, inventory

REL = "VNP46A2/2024/001/VNP46A2.A2024001.h10v04.002.2024071123400.h5"
CLOUD_URL = (
    "https://data.laadsdaac.earthdatacloud.nasa.gov/prod-lads/VNP46A2/"
    + REL.split("/")[-1]
)


def cli(*argv):
    parser = argparse.ArgumentParser()
    download.register(parser.add_subparsers())
    args = parser.parse_args(list(map(str, argv)))
    args.handler(args)


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


@pytest.fixture
def mirror(tmp_path, monkeypatch):
    seen = []
    responses = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path[1:], self.headers))
            if not responses:
                self.send_error(403)
                return
            status, headers, body = responses.pop(0)
            self.send_response(status)
            if "Transfer-Encoding" not in headers:
                headers = {"Content-Length": len(body), **headers}
            for name, value in headers.items():
                self.send_header(name, str(value))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
    thread.start()
    monkeypatch.setattr(
        download._Client, "base", f"http://127.0.0.1:{server.server_port}/"
    )
    monkeypatch.setattr(download, "_token", lambda: "local-only")
    monkeypatch.setattr(download, "_retry_delay", lambda *_: 0)
    monkeypatch.setattr(download, "GAP", 0)
    source = tmp_path / "synthetic.h5"
    with h5py.File(source, "x") as h5:
        h5.attrs["LocalGranuleID"] = REL.split("/")[-1]
        h5.create_dataset("payload", data=bytearray(200000))
    data = source.read_bytes()
    manifest = tmp_path / "input.csv"
    manifest.write_text(
        f"relative_path,size_bytes,url\n{REL},{len(data)},{BASE}{REL}\n",
        encoding="utf-8",
    )
    root = tmp_path / "raw"
    try:
        yield SimpleNamespace(
            seen=seen,
            responses=responses,
            data=data,
            root=root,
            target=root / REL,
            fetch=["fetch", manifest, "--raw-root", root, "--max-bytes"],
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


@pytest.mark.parametrize(
    "product,labels",
    [
        ("VNP46A2", ["001", "002", "032"]),
        ("VNP46A3", ["001", "032"]),
        ("VNP46A4", ["001"]),
    ],
)
def test_discover_filter_and_calendar(tmp_path, mirror, product, labels):
    out = tmp_path / "run"
    mirror.responses.append(
        (
            200,
            {},
            b"name,size\n001,0\n002,0\n032,0\n"
            if product == "VNP46A2"
            else ("name,size\n" + "".join(f"{day},0\n" for day in labels)).encode(),
        )
    )
    for day in labels:
        filename = (
            REL.split("/")[-1]
            .replace("VNP46A2", product)
            .replace("A2024001", "A2024" + day)
        )
        mirror.responses.append(
            (
                200,
                {},
                f"name,size\n{filename},42\n{filename.replace('h10v04', 'h00v00')},10\n".encode(),
            )
        )
    cli(
        "discover",
        "--product",
        product,
        "--start",
        "2024-01-01",
        "--end",
        "2024-02-01",
        "--tile",
        "h10v04",
        "--output",
        out,
    )
    assert [g.tile for g in inventory(out / "inventory.csv")] == ["h10v04"] * len(
        labels
    )
    assert [p for p, _ in mirror.seen] == [f"{product}/2024.csv"] + [
        f"{product}/2024/{d}.csv" for d in labels
    ]
    assert all("Authorization" not in h for _, h in mirror.seen)
    statuses = rows(out / "directories.csv")
    assert [s["listed"] for s in statuses if s["status"] == "ok"] == ["2"] * len(labels)
    assert sum(s["status"] == "not_listed" for s in statuses) == (
        29 if product == "VNP46A2" else 0
    )
    assert not rows(out / "failures.csv")


def test_incomplete_directory_never_published(tmp_path, mirror, monkeypatch):
    monkeypatch.setattr(download, "ATTEMPTS", 1)
    mirror.responses.extend(
        [
            (200, {}, b"name,size\n001,0\n"),
            (200, {"Content-Length": 500}, b"name,size\n"),
        ]
    )
    out = tmp_path / "broken"
    with pytest.raises(ValueError, match="directory failures"):
        cli(
            "discover",
            "--product",
            "VNP46A2",
            "--start",
            "2024-01-01",
            "--end",
            "2024-01-01",
            "--all-tiles",
            "--output",
            out,
        )
    assert not (out / "inventory.csv").exists()
    assert rows(out / "directories.csv")[0]["status"] == "failed"
    assert rows(out / "failures.csv")[0]["relative_path"] == "VNP46A2/2024/001"


def test_preview_and_budget_do_not_contact_server(mirror, capsys):
    cli(*mirror.fetch, len(mirror.data))
    result = json.loads(capsys.readouterr().out)
    assert result["pending_bytes"] == len(mirror.data) and not result["execute"]
    with pytest.raises(ValueError, match="insufficient budget"):
        cli(*mirror.fetch, 1, "--execute")
    assert not mirror.seen and not mirror.root.exists()


def test_failed_discovery_is_not_a_source_for_production(tmp_path, mirror):
    out = tmp_path / "incomplete"
    mirror.responses.extend(
        [
            (200, {}, b"name,size\n001,0\n002,0\n"),
            (200, {}, f"name,size\n{REL.split('/')[-1]},{len(mirror.data)}\n".encode()),
            (403, {}, b""),
        ]
    )
    with pytest.raises(ValueError, match="directory failures"):
        cli(
            "discover",
            "--product",
            "VNP46A2",
            "--start",
            "2024-01-01",
            "--end",
            "2024-01-02",
            "--all-tiles",
            "--output",
            out,
        )
    partial = out / "inventory.csv.part"
    assert [g.path for g in inventory(partial)] == [REL]
    with pytest.raises(ValueError, match="unpublished"):
        cli("fetch", partial, *mirror.fetch[2:], len(mirror.data), "--execute")
    assert len(mirror.seen) == 3 and not mirror.root.exists()


@pytest.mark.parametrize("present", [True, False])
def test_previous_download_digest_rejects_same_size_drift(mirror, present):
    mirror.responses.append((200, {}, mirror.data))
    cli(*mirror.fetch, len(mirror.data), "--execute")
    with h5py.File(mirror.target, "r+") as hdf:
        hdf["payload"][0] = 1
    changed = mirror.target.read_bytes()
    assert len(changed) == len(mirror.data) and changed != mirror.data
    if not present:
        mirror.target.unlink()
        mirror.responses.append((200, {}, changed))
    with pytest.raises(ValueError, match="receipt SHA-256"):
        cli(*mirror.fetch, len(mirror.data), "--execute")
    assert len(mirror.seen) == (1 if present else 2)
    assert mirror.target.exists() is present
    if present:
        assert mirror.target.read_bytes() == changed
    failures = [
        row
        for path in mirror.root.glob("_download_logs/*/failures.csv")
        for row in rows(path)
    ]
    assert len(failures) == 1
    assert int(failures[0]["transferred_bytes"]) == (0 if present else len(changed))


def test_restore_missing_file_and_fetch_later_production_separately(mirror):
    args = [*mirror.fetch, len(mirror.data), "--execute"]
    mirror.responses.extend([(200, {}, mirror.data)] * 2)
    cli(*args)
    mirror.target.unlink()
    cli(*args)
    assert mirror.target.read_bytes() == mirror.data

    later = REL.replace("2024071123400", "2024071123401")
    body = mirror.data.replace(b"2024071123400", b"2024071123401")
    mirror.fetch[1].write_text(
        f"relative_path,size_bytes,url\n{later},{len(body)},{BASE}{later}\n",
        encoding="utf-8",
    )
    mirror.responses.append((200, {}, body))
    cli(*args)
    assert (mirror.root / later).read_bytes() == body
    assert mirror.target.read_bytes() == mirror.data


@pytest.fixture
def cloud(mirror, monkeypatch):
    # Keep HTTPS redirects and cookie/auth scopes, route all transport to loopback.
    send = requests.adapters.HTTPAdapter.send

    def loopback(adapter, request, **kwargs):
        local = request.copy()
        local.url = download._Client.base + urlsplit(request.url).path.lstrip("/")
        response = send(adapter, local, **kwargs)
        response.request = request
        response.url = request.url
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", loopback)
    monkeypatch.setattr(download, "_credentials", lambda: ("example", "dummy"))
    monkeypatch.setattr(download, "_token", lambda: pytest.fail("LAADS token read"))
    return [*mirror.fetch, len(mirror.data), "--earthdata-cloud"]


def test_cloud_login_and_receipt(cloud, mirror, capsys):
    cli(*cloud)
    assert json.loads(capsys.readouterr().out)["endpoint"] == "earthdata-cloud"
    with pytest.raises(ValueError, match="insufficient budget"):
        cli(*mirror.fetch, 1, "--earthdata-cloud", "--execute")
    assert not mirror.seen and not mirror.root.exists()
    mirror.responses.extend(
        [
            (
                302,
                {
                    "Location": "https://urs.earthdata.nasa.gov/oauth?state=private",
                    "Set-Cookie": "session=private; Secure; Path=/",
                },
                b"",
            ),
            (302, {"Location": CLOUD_URL + "?code=private"}, b""),
            (302, {"Location": "https://example.invalid/file?sig=private"}, b""),
            (200, {}, mirror.data),
        ]
    )
    cli(*cloud, "--execute")
    assert mirror.target.read_bytes() == mirror.data
    assert mirror.seen[0][0] == urlsplit(CLOUD_URL).path[1:]
    assert [i for i, (_, h) in enumerate(mirror.seen) if "Authorization" in h] == [1]
    assert mirror.seen[1][1]["Authorization"].startswith("Basic ")
    assert [i for i, (_, h) in enumerate(mirror.seen) if "Cookie" in h] == [2]
    run = next(mirror.root.glob("_download_logs/fetch-*"))
    assert (
        json.loads((run / "budget.json").read_text())["endpoint"] == "earthdata-cloud"
    )
    assert rows(run / "files.csv")[0]["url"] == CLOUD_URL
    assert [g.path for g in inventory(run / "inventory.csv")] == [REL]
    assert "private" not in capsys.readouterr().out
    assert all("private" not in p.read_text() for p in run.iterdir())


def test_cloud_resume_isolated_from_laads(cloud, mirror, monkeypatch):
    data = mirror.data
    monkeypatch.setattr(download, "ATTEMPTS", 1)
    mirror.target.parent.mkdir(parents=True)
    old = mirror.target.with_name(mirror.target.name + ".nlt.part")
    old.write_bytes(b"preserve")
    old.with_suffix(".validator").write_text('"old"', encoding="ascii")
    mirror.responses.append(
        (200, {"Content-Length": len(data), "ETag": '"cloud"'}, data[:65536])
    )
    with pytest.raises(ValueError, match="attempts"):
        cli(*cloud, "--execute")
    assert "Range" not in mirror.seen[0][1]
    mirror.responses.append(
        (
            206,
            {"Content-Range": f"bytes 65536-{len(data) - 1}/{len(data)}"},
            data[65536:],
        )
    )
    cli(*cloud, "--execute")
    assert mirror.seen[-1][1]["If-Range"] == '"cloud"'
    assert mirror.seen[-1][1]["Range"] == "bytes=65536-"
    assert old.read_bytes() == b"preserve"
    assert mirror.target.read_bytes() == data


@pytest.mark.parametrize("use_cloud", [True, False])
@pytest.mark.parametrize(
    "location", ["http://example.invalid/", "https://private@example.invalid/"]
)
def test_rejects_insecure_redirect(mirror, request, use_cloud, location):
    args = (
        request.getfixturevalue("cloud")
        if use_cloud
        else [*mirror.fetch, len(mirror.data)]
    )
    mirror.responses.append((302, {"Location": location + "?sig=private"}, b""))
    with pytest.raises(ValueError, match="unsafe Earthdata redirect"):
        cli(*args, "--execute")
    assert not mirror.target.exists() and len(mirror.seen) == 1
    assert (
        "private"
        not in next(mirror.root.glob("_download_logs/*/failures.csv")).read_text()
    )


def test_rollback_range_and_idempotent_receipt(mirror, monkeypatch):
    data = mirror.data
    size = len(data)
    monkeypatch.setattr(download, "ATTEMPTS", 1)
    mirror.responses.append(
        (200, {"Content-Length": size, "ETag": '"v1"'}, data[:65536])
    )
    with pytest.raises(ValueError, match="attempts"):
        cli(*mirror.fetch, size, "--execute")
    assert not mirror.target.exists()
    partial = mirror.target.with_name(mirror.target.name + ".nlt.part")
    assert partial.read_bytes() == data[:65536]
    monkeypatch.setattr(download, "ATTEMPTS", 2)
    mirror.responses.extend(
        [
            (429, {"Retry-After": "1"}, b""),
            (206, {"Content-Range": f"bytes 65536-{size - 1}/{size}"}, data[65536:]),
        ]
    )
    cli(*mirror.fetch, size, "--execute")
    req = mirror.seen[-1][1]
    assert req["Authorization"] == "Bearer local-only"
    assert req["If-Range"] == '"v1"' and req["Range"] == "bytes=65536-"
    assert mirror.target.read_bytes() == data and not partial.exists()
    cli(*mirror.fetch, 0, "--execute")
    assert len(mirror.seen) == 3
    reports = [
        row for p in mirror.root.glob("_download_logs/*/files.csv") for row in rows(p)
    ]
    assert {r["status"] for r in reports} == {"downloaded", "existing"}
    assert {r["sha256"] for r in reports} == {hashlib.sha256(data).hexdigest()}
    assert {r["status"]: int(r["transferred_bytes"]) for r in reports} == {
        "downloaded": size - 65536,
        "existing": 0,
    }
    failed = [
        r for p in mirror.root.glob("_download_logs/*/failures.csv") for r in rows(p)
    ]
    assert [r["transferred_bytes"] for r in failed] == ["65536"]


def chunk(body):
    return f"{len(body):x}\r\n".encode() + body + b"\r\n"


@pytest.mark.parametrize("resume,extra", [(False, 0), (True, 0), (True, 1234)])
def test_chunked_retry_budget_and_receipts(mirror, capsys, resume, extra):
    # Deliver one chunk and close before the terminating zero-length chunk.
    data = mirror.data
    headers = {"Transfer-Encoding": "chunked"}
    if resume:
        headers["ETag"] = '"v1"'
    mirror.responses.extend(
        [
            (200, headers, chunk(data[:1234])),
            # The server ignores Range and offers the complete file.
            (200, headers, chunk(data) + b"0\r\n\r\n"),
        ]
    )
    budget = len(data) + extra
    args = [*mirror.fetch, budget, "--execute"]
    if extra:
        cli(*args)
        assert mirror.target.read_bytes() == data
        assert (
            json.loads(capsys.readouterr().out.splitlines()[-1])["transferred_bytes"]
            == budget
        )
        report = "files.csv"
    else:
        with pytest.raises(ValueError, match="exceeds --max-bytes"):
            cli(*args)
        assert not mirror.target.exists()
        report = "failures.csv"
    assert len(mirror.seen) == (2 if resume else 1)
    if resume:
        assert mirror.seen[1][1]["Range"] == "bytes=1234-"
    receipt = rows(next(mirror.root.glob(f"_download_logs/*/{report}")))
    assert [int(r["transferred_bytes"]) for r in receipt] == [budget if extra else 1234]


def test_multi_file_chunked_resume_exact_budget(mirror, capsys):
    size = len(mirror.data)
    second = REL.replace("h10v04", "h11v04")
    data = mirror.data.replace(b"h10v04", b"h11v04")
    with mirror.fetch[1].open("a", encoding="utf-8") as stream:
        stream.write(f"{second},{size},{BASE}{second}\n")
    headers = {"Transfer-Encoding": "chunked", "ETag": '"v1"'}
    mirror.responses.extend(
        [
            (200, {}, mirror.data),
            (200, headers, chunk(data[:1234])),
            (
                206,
                {**headers, "Content-Range": f"bytes 1234-{size - 1}/{size}"},
                chunk(data[1234:]) + b"0\r\n\r\n",
            ),
        ]
    )
    cli(*mirror.fetch, 2 * size, "--execute")
    assert mirror.seen[-1][1]["Range"] == "bytes=1234-"
    assert (mirror.root / second).read_bytes() == data
    report = rows(next(mirror.root.glob("_download_logs/*/files.csv")))
    assert [int(r["transferred_bytes"]) for r in report] == [size, size]
    assert (
        json.loads(capsys.readouterr().out.splitlines()[-1])["transferred_bytes"]
        == 2 * size
    )


def test_bad_range_and_full_fallback(mirror):
    size = len(mirror.data)
    mirror.target.parent.mkdir(parents=True)
    part = mirror.target.with_name(mirror.target.name + ".nlt.part")
    part.write_bytes(b"preserve")
    part.with_suffix(".validator").write_text('"v1"', encoding="ascii")
    mirror.responses.extend(
        [
            (206, {"Content-Range": "bytes 0-9/10"}, b"0123456789"),
            (200, {}, mirror.data),
        ]
    )
    with pytest.raises(ValueError, match="Content-Range"):
        cli(*mirror.fetch, size, "--execute")
    assert part.read_bytes() == b"preserve" and not mirror.target.exists()
    cli(*mirror.fetch, size, "--execute")
    assert mirror.target.read_bytes() == mirror.data


def test_login_and_unrelated_files_protected(mirror):
    mirror.responses.append((200, {"Content-Type": "text/html"}, b"<html>login</html>"))
    with pytest.raises(ValueError, match="HTML"):
        cli(*mirror.fetch, len(mirror.data), "--execute")
    assert not mirror.target.exists()
    mirror.target.write_bytes(b"protected")
    with pytest.raises(ValueError, match="size mismatch"):
        cli(*mirror.fetch, 0, "--execute")
    assert mirror.target.read_bytes() == b"protected"
    assert all(
        "local-only" not in p.read_text()
        for p in mirror.root.glob("_download_logs/*/*.csv")
    )


def test_auth_scoping_without_real_login(monkeypatch):
    # Prepare requests locally, never send them.
    headers = {"Authorization": "Bearer local-only"}
    response = requests.Response()
    response.request = requests.Request("GET", BASE + REL, headers=headers).prepare()
    monkeypatch.setattr(download, "_credentials", lambda: ("example", "dummy"))
    with download._Client().session as session:
        for use_login, url, expected in [
            (False, "https://urs.earthdata.nasa.gov/oauth", False),
            (True, "https://urs.earthdata.nasa.gov/oauth", True),
            (True, "https://example.invalid/", False),
        ]:
            request = requests.Request("GET", url, headers=headers).prepare()
            session.use_login = use_login
            session.rebuild_auth(request, response)
            assert ("Authorization" in request.headers) == expected
            if expected:
                assert request.headers["Authorization"].startswith("Basic ")


@pytest.fixture
def auth_home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.delenv("EARTHDATA_TOKEN", raising=False)
    return tmp_path / ".netrc"


def test_auth_local_check_is_offline_and_uses_selected_credential(
    auth_home, monkeypatch, capsys
):
    monkeypatch.setattr(download, "_Client", lambda **kw: pytest.fail("network client"))
    with pytest.raises(ValueError, match="missing netrc"):
        cli("auth", "check")
    auth_home.write_text(
        "machine urs.earthdata.nasa.gov login dummy password private\n"
    )
    auth_home.chmod(0o600)
    cli("auth", "check")
    assert json.loads(capsys.readouterr().out) == {
        "endpoint": "laads",
        "credential": "netrc",
        "online": "not_tested",
    }
    monkeypatch.setenv("EARTHDATA_TOKEN", "secret-token")
    cli("auth", "check")
    assert json.loads(capsys.readouterr().out) == {
        "endpoint": "laads",
        "credential": "token",
        "online": "not_tested",
    }
    monkeypatch.setenv("EARTHDATA_TOKEN", "invalid token")
    with pytest.raises(ValueError, match="invalid EARTHDATA_TOKEN"):
        cli("auth", "check")
    cli("auth", "check", "--earthdata-cloud")
    assert json.loads(capsys.readouterr().out) == {
        "endpoint": "earthdata-cloud",
        "credential": "netrc",
        "online": "not_tested",
    }


@pytest.mark.parametrize("entry", ["login private", "password private", "private"])
def test_netrc_incomplete_or_invalid_never_echoes_secrets(auth_home, entry):
    auth_home.write_text("machine urs.earthdata.nasa.gov " + entry + "\n")
    auth_home.chmod(0o600)
    with pytest.raises(ValueError, match="netrc") as error:
        cli("auth", "check", "--earthdata-cloud")
    assert "private" not in str(error.value)
    assert str(auth_home.parent) not in str(error.value)


def test_windows_netrc_fallback_only_if_primary_absent(auth_home, monkeypatch):
    monkeypatch.setattr(download, "os", SimpleNamespace(name="nt"))
    auth_home.with_name("_netrc").write_text(
        "machine urs.earthdata.nasa.gov login dummy password secret\n"
    )
    assert download._credentials() == ("dummy", "secret")
    auth_home.write_text("machine example.invalid login other password other\n")
    auth_home.chmod(0o600)
    with pytest.raises(ValueError, match="missing netrc"):
        download._credentials()


def test_auth_online_token_range(mirror, capsys):
    mirror.responses.append(
        (206, {"Content-Range": f"bytes 0-7/{len(mirror.data)}"}, mirror.data[:8])
    )
    cli("auth", "check", "--online")
    assert json.loads(capsys.readouterr().out) == {
        "endpoint": "laads",
        "credential": "token",
        "online": "verified",
    }
    ((path, headers),) = mirror.seen
    assert path == "VNP46A2/2024/183/" + download.PROBE_NAME
    assert headers["Authorization"] == "Bearer local-only"
    assert headers["Range"] == "bytes=0-7"
    assert not mirror.root.exists()


def test_auth_online_reads_split_header_without_downloading_body(mirror, capsys):
    # Only the eight-byte signature is served. Reading further would fail.
    mirror.responses.append(
        (
            200,
            {"Transfer-Encoding": "chunked"},
            chunk(mirror.data[:3]) + chunk(mirror.data[3:8]),
        )
    )
    cli("auth", "check", "--online")
    assert json.loads(capsys.readouterr().out)["online"] == "verified"


def test_auth_online_cloud_redirect_and_range_ignored(cloud, mirror, capsys):
    mirror.responses.extend(
        [
            (
                302,
                {"Location": "https://urs.earthdata.nasa.gov/oauth?state=private"},
                b"",
            ),
            (302, {"Location": CLOUD_URL + "?code=private"}, b""),
            (200, {}, mirror.data),
        ]
    )
    cli("auth", "check", "--earthdata-cloud", "--online")
    assert json.loads(capsys.readouterr().out) == {
        "endpoint": "earthdata-cloud",
        "credential": "netrc",
        "online": "verified",
    }
    assert mirror.seen[0][0] == "prod-lads/VNP46A2/" + download.PROBE_NAME
    assert [i for i, (_, h) in enumerate(mirror.seen) if "Authorization" in h] == [1]
    assert mirror.seen[-1][1]["Range"] == "bytes=0-7"
    assert not mirror.root.exists()


@pytest.mark.parametrize(
    "status, headers, body",
    [
        (403, {}, b"private"),
        (302, {}, b""),
        (200, {"Content-Type": "text/html"}, b"\x89HDF\r\n\x1a\n"),
        (200, {}, b"<html>private login page</html>"),
        (206, {"Content-Range": "bytes 1-8/123"}, b"\x89HDF\r\n\x1a\n"),
        (200, {}, b"\x89HDF"),
    ],
)
def test_auth_online_refuses_invalid_response(mirror, capsys, status, headers, body):
    mirror.responses.append((status, headers, body))
    with pytest.raises(ValueError, match="Earthdata sample") as error:
        cli("auth", "check", "--online")
    assert "private" not in str(error.value)
    assert not capsys.readouterr().out and not mirror.root.exists()


def test_retry_after():
    assert download._retry_delay("15", 0) == 15
    assert download._retry_delay("not a date", 2) == 4


def test_invalid_storage_root(mirror):
    mirror.root.write_text("keep", encoding="utf-8")
    with pytest.raises(ValueError, match="raw root"):
        cli(*mirror.fetch, len(mirror.data), "--execute")
    assert mirror.root.read_text(encoding="utf-8") == "keep"
    assert not mirror.seen


def test_selected_snapshot(mirror):
    manifest = mirror.fetch[1]
    with manifest.open("a", encoding="utf-8") as stream:
        for other in [
            REL.replace("h10v04", "h11v04"),
            REL.replace("VNP46A2", "VNP46A1"),
            REL.replace("/001/", "/002/").replace("A2024001", "A2024002"),
        ]:
            stream.write(f"{other},1000000,{BASE}{other}\n")
    mirror.responses.append((200, {}, mirror.data))
    cli(
        *mirror.fetch,
        len(mirror.data),
        "--product",
        "VNP46A2",
        "--start",
        "2024-01-01",
        "--end",
        "2024-01-01",
        "--tile",
        "h10v04",
        "--execute",
    )
    assert [rel for rel, _ in mirror.seen] == [REL]
    frozen = next(mirror.root.glob("_download_logs/*/inventory.csv"))
    assert [g.path for g in inventory(frozen)] == [REL]


def test_wrong_identity_not_published(mirror):
    unrelated = mirror.data.replace(
        REL.split("/")[-1].encode(), b"0" * len(REL.split("/")[-1])
    )
    assert unrelated != mirror.data
    mirror.responses.append((200, {}, unrelated))
    with pytest.raises(ValueError, match="LocalGranuleID"):
        cli(*mirror.fetch, len(mirror.data), "--execute")
    assert not mirror.target.exists()


def test_range_validator_change(mirror):
    mirror.target.parent.mkdir(parents=True)
    part = mirror.target.with_name(mirror.target.name + ".nlt.part")
    part.write_bytes(mirror.data[:1024])
    part.with_suffix(".validator").write_text('"v1"', encoding="ascii")
    size = len(mirror.data)
    mirror.responses.append(
        (
            206,
            {"Content-Range": f"bytes 1024-{size - 1}/{size}", "ETag": '"v2"'},
            mirror.data[1024:],
        )
    )
    with pytest.raises(ValueError, match="validator changed"):
        cli(*mirror.fetch, size, "--execute")
    assert part.read_bytes() == mirror.data[:1024] and not mirror.target.exists()
