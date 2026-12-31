"""From an HDX link to a verified local file. No network: HDX's record and the download
stream are replaced by fixtures."""

import hashlib
import urllib.error

import pytest

from gie.delivery import hdx

RID = "1b2c3d4e-0000-4000-8000-000000000001"
DID = "9a8b7c6d-0000-4000-8000-00000000000a"
OTHER = "0000aaaa-0000-4000-8000-000000000002"


def record(**over):
    """A minimal package_show result: the file under test and one sibling."""
    res = {
        "id": RID,
        "name": "Buildings.gpkg",
        "format": "Geopackage",
        "size": 11,
        "url_type": "upload",
        "url": f"{hdx.HDX}/dataset/{DID}/resource/{RID}/download/buildings.gpkg",
    }
    res.update(over)
    other = {
        "id": OTHER,
        "name": "aoi.geojson",
        "format": "GeoJSON",
        "size": 5,
        "url_type": "upload",
        "url": f"{hdx.HDX}/dataset/{DID}/resource/{OTHER}/download/aoi.geojson",
    }
    return {
        "id": DID,
        "name": "some-dataset",
        "title": "Some title",
        "license_title": "CC BY",
        "methodology": "Other",
        "methodology_other": "Remote sensing",
        "caveats": "Preliminary",
        "dataset_date": "[2026-06-24T00:00:00 TO 2026-06-27T23:59:59]",
        "organization": {"title": "Some Organisation"},
        "groups": [{"title": "Venezuela"}],
        "resources": [res, other],
    }


def test_parse_link_takes_the_file_page_and_the_download_address():
    for link in (
        f"{hdx.HDX}/dataset/some-dataset/resource/{RID}",
        f"{hdx.HDX}/dataset/some-dataset/resource/{RID}/",
        f"{hdx.HDX}/dataset/some-dataset/resource/{RID}/download/buildings.gpkg?x=1#top",
    ):
        assert hdx.parse_link(link) == ("some-dataset", RID)


def test_parse_link_refuses_anything_else_and_says_why():
    with pytest.raises(hdx.HdxError, match="whole dataset"):
        hdx.parse_link(f"{hdx.HDX}/dataset/some-dataset")
    for bad in (
        "https://example.org/dataset/x/resource/" + RID,
        "http://data.humdata.org/dataset/x/resource/" + RID,
        "not a link",
    ):
        with pytest.raises(hdx.HdxError, match="not a link to a file on HDX"):
            hdx.parse_link(bad)


def test_the_record_gives_the_file_what_hdx_states_and_its_siblings():
    f = hdx.file_from_record(record(), RID)
    assert (f.dataset_id, f.resource_id, f.name, f.bytes) == (DID, RID, "buildings.gpkg", 11)
    assert f.record == {
        "organisation": "Some Organisation",
        "title": "Some title",
        "licence": "CC BY",
        "method": "Remote sensing",
        "caveats": "Preliminary",
        "period": "[2026-06-24T00:00:00 TO 2026-06-27T23:59:59]",
        "countries": ["Venezuela"],
        "dataset_name": "some-dataset",
    }
    assert [(s.name, s.is_upload) for s in f.siblings] == [("aoi.geojson", True)]


def test_only_a_file_uploaded_to_hdx_under_its_own_download_path_is_accepted():
    with pytest.raises(hdx.HdxError, match="not a file stored by HDX"):
        hdx.file_from_record(record(url_type="api"), RID)
    with pytest.raises(hdx.HdxError, match="outside HDX's download path"):
        hdx.file_from_record(record(url="https://example.org/buildings.gpkg"), RID)
    with pytest.raises(hdx.HdxError, match="no file with that id"):
        hdx.file_from_record(record(), "ffffffff-0000-4000-8000-000000000009")


def test_a_missing_size_is_kept_as_missing_not_as_zero():
    assert hdx.file_from_record(record(size=None), RID).bytes is None


def test_download_writes_the_file_and_returns_checksum_and_size(tmp_path):
    f = hdx.file_from_record(record(), RID)
    path, sha, n = hdx.download(
        f, tmp_path, open_stream=lambda url, prefix: iter([b"hello ", b"world"])
    )
    assert (path, n) == (tmp_path / "buildings.gpkg", 11)
    assert sha == hashlib.sha256(b"hello world").hexdigest()
    assert path.read_bytes() == b"hello world"


def test_download_asks_for_redirects_only_into_the_files_own_folder(tmp_path):
    seen = {}

    def stream(url, prefix):
        seen["prefix"] = prefix
        return iter([b"hello world"])

    hdx.download(hdx.file_from_record(record(), RID), tmp_path, open_stream=stream)
    assert seen["prefix"] == hdx.STORE + RID + "/"


def test_download_refuses_a_size_that_differs_from_what_hdx_states(tmp_path):
    f = hdx.file_from_record(record(), RID)
    with pytest.raises(hdx.HdxError, match="HDX states 11 bytes"):
        hdx.download(f, tmp_path, open_stream=lambda u, p: iter([b"hello"]))
    with pytest.raises(hdx.HdxError, match="more than the 11 bytes"):
        hdx.download(f, tmp_path, open_stream=lambda u, p: iter([b"hello world", b"!"]))
    # a refused download leaves nothing behind for a later step to open by mistake
    assert not (tmp_path / "buildings.gpkg").exists()


def test_download_stops_at_the_cap_when_hdx_states_no_size(tmp_path):
    f = hdx.file_from_record(record(size=None), RID)
    with pytest.raises(hdx.HdxError, match="larger than the 8 bytes"):
        hdx.download(f, tmp_path, open_stream=lambda u, p: iter([b"hello", b"world"]), max_bytes=8)


def test_a_link_hdx_answers_403_or_404_for_is_a_refusal_and_a_server_error_is_a_crash(tmp_path):
    def answer(code):
        def fetch(url):
            raise urllib.error.HTTPError(url, code, "x", {}, None)

        return fetch

    with pytest.raises(hdx.HdxError, match="HDX has no dataset at this link"):
        hdx.lookup("some-dataset", RID, fetch_json=answer(404))
    with pytest.raises(hdx.HdxError, match="HDX does not let this dataset be read"):
        hdx.lookup("some-dataset", RID, fetch_json=answer(403))
    with pytest.raises(urllib.error.HTTPError):
        hdx.lookup("some-dataset", RID, fetch_json=answer(503))

    def gone(url, prefix):
        raise urllib.error.HTTPError(url, 404, "x", {}, None)

    with pytest.raises(hdx.HdxError, match="HDX did not serve the file"):
        hdx.download(hdx.file_from_record(record(), RID), tmp_path, open_stream=gone)


def test_a_redirect_anywhere_else_is_refused_without_its_query_string():
    pin = hdx.OnlyTo(hdx.STORE + RID + "/")
    with pytest.raises(hdx.HdxError, match=r"refused a redirect to https://example\.org/x$"):
        pin.redirect_request(None, None, 302, "Found", {}, "https://example.org/x?sig=secret")


def test_lookup_asks_hdx_for_the_dataset_record_and_reads_the_file_from_it():
    asked = []

    def fetch(url):
        asked.append(url)
        return {"success": True, "result": record()}

    f = hdx.lookup("some-dataset", RID, fetch_json=fetch)
    assert asked == [f"{hdx.HDX}/api/3/action/package_show?id=some-dataset"]
    assert (f.dataset_id, f.resource_id) == (DID, RID)


# --- from the review of the whole branch -------------------------------------------------------


def test_a_link_that_cannot_even_be_parsed_is_refused_not_crashed():
    with pytest.raises(hdx.HdxError, match="not a link to a file on HDX"):
        hdx.parse_link("https://[x")


def test_a_stated_size_over_the_cap_is_refused_before_anything_is_downloaded(tmp_path):
    def never(url, prefix):
        raise AssertionError("the download was started")

    f = hdx.file_from_record(record(), RID)  # HDX states 11 bytes
    with pytest.raises(hdx.HdxError, match="larger than the 5 bytes"):
        hdx.download(f, tmp_path, open_stream=never, max_bytes=5)


def test_ids_and_names_from_hdx_are_checked_before_they_are_used_as_folder_names():
    odd_sibling = record()
    odd_sibling["resources"][1]["id"] = "../../escaped"
    with pytest.raises(hdx.HdxError, match="is not an id"):
        hdx.file_from_record(odd_sibling, RID)
    with pytest.raises(hdx.HdxError, match="is not an id"):
        hdx.file_from_record({**record(), "id": "../up"}, RID)
    dots = f"{hdx.HDX}/dataset/{DID}/resource/{RID}/download/.."
    with pytest.raises(hdx.HdxError, match="outside HDX's download path"):
        hdx.file_from_record(record(url=dots), RID)


def test_the_real_download_follows_a_redirect_into_the_allowed_folder_and_no_other():
    """The redirect pin, driven through the real opener against a server on this machine."""
    import http.server
    import threading

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            here = f"http://127.0.0.1:{self.server.server_address[1]}"
            moves = {"/good": f"{here}/store/{RID}/file", "/bad": f"{here}/elsewhere/file"}
            if self.path in moves:
                self.send_response(302)
                self.send_header("Location", moves[self.path])
                self.end_headers()
                return
            body = b"hello world" if self.path == f"/store/{RID}/file" else b"NOT FOR THE READER"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        here = f"http://127.0.0.1:{server.server_address[1]}"
        allowed = f"{here}/store/{RID}/"
        assert b"".join(hdx._open_stream(f"{here}/good", allowed)) == b"hello world"
        with pytest.raises(hdx.HdxError, match="refused a redirect"):
            b"".join(hdx._open_stream(f"{here}/bad", allowed))
        with pytest.raises(hdx.HdxError, match="refused a redirect"):
            hdx._fetch_json(f"{here}/bad")  # the record request follows redirects only within HDX
    finally:
        server.shutdown()
        server.server_close()


def test_the_file_carries_when_hdx_says_it_last_changed_or_none_when_hdx_says_nothing():
    changed = hdx.file_from_record(record(last_modified="2026-12-30T10:00:00.000000"), RID)
    assert changed.modified == "2026-12-30T10:00:00.000000"
    assert hdx.file_from_record(record(), RID).modified is None
    assert hdx.file_from_record(record(last_modified=20261230), RID).modified is None
