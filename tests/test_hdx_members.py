"""Our copy of who belongs to a provider organisation on HDX (src/gie/hdx_members.py).

Every person, address and organisation here is made up. No test talks to HDX: the one request
is made through an opener the test hands in.
"""

import importlib.util
import io
import json
import urllib.error
from pathlib import Path

import pytest

from gie import hdx_members

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "pipelines" / "hdx_members.py"

ANALYST = "ab03d35dc4cc6d34d5d9901cd2b87582"  # analyst@example.org
SECOND = "e05ba92384977a2dd7fe541303e3661a"  # second.analyst@example.org
FORMER = "b13b4abe4ad612efef697248ed4107df"  # former@example.org
STAFF = "e2b23e4a4b49c96e21ebb859836e650d"  # staff@example.net


def _user(email_hash, name, *, state="active", sysadmin=False, capacity="editor"):
    """One member as HDX gives it with an organisation: a profile and a fingerprint, no address."""
    return {
        "id": f"id-of-{name}",
        "name": name,
        "display_name": f"Display {name}",
        "fullname": f"Full {name}",
        "about": None,
        "created": "2024-01-01T00:00:00",
        "last_active": "2026-12-01T00:00:00",
        "image_url": None,
        "image_display_url": None,
        "number_created_packages": 3,
        "activity_streams_email_notifications": False,
        "capacity": capacity,
        "state": state,
        "sysadmin": sysadmin,
        "email_hash": email_hash,
    }


def _organisation(users):
    return {
        "id": "id-of-sample-lab",
        "name": "sample-lab",
        "title": "Sample Lab",
        "state": "active",
        "package_count": 5,
        "users": users,
    }


def _answer(result, status=200):
    body = io.BytesIO(json.dumps({"success": True, "result": result}).encode())
    body.status = status
    body.__enter__ = lambda self=body: self
    body.__exit__ = lambda *a: False
    return body


class _Opener:
    """Stands in for the network: keeps what was asked and answers with what the test gave it."""

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def open(self, request, timeout=None):
        self.asked.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture(scope="module")
def cli():
    spec = importlib.util.spec_from_file_location("hdx_members_cli", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# --- the fingerprint -----------------------------------------------------------------------


def test_a_fingerprint_is_hdxs_recipe_md5_of_the_address_trimmed_and_lower_cased():
    assert hdx_members.fingerprint("analyst@example.org") == ANALYST
    assert hdx_members.fingerprint("  Analyst@Example.ORG ") == ANALYST


# --- reducing HDX's answer -----------------------------------------------------------------


def test_reducing_keeps_the_fingerprints_of_active_members_and_nothing_else():
    payload = _organisation([_user(SECOND, "second"), _user(ANALYST, "analyst")])
    assert hdx_members.reduce_organisation(payload) == [ANALYST, SECOND]


def test_nothing_else_from_hdxs_answer_reaches_the_copy():
    payload = _organisation([_user(ANALYST, "analyst"), _user(SECOND, "second")])
    copy = hdx_members.member_copy(
        organisation="sample_lab",
        hdx_organisation="sample-lab",
        source="hdx-dev",
        fingerprints=hdx_members.reduce_organisation(payload),
        fetched_at="2026-12-23T10:00:00Z",
    )
    assert set(copy) == {
        "organisation",
        "hdx_organisation",
        "source",
        "fetched_at",
        "fingerprints",
    }
    written = json.dumps(copy)
    for leaked in ("id-of-", "Display ", "Full ", "last_active", "2024-01-01", "editor"):
        assert leaked not in written


def test_someone_removed_on_hdx_and_hdx_staff_are_not_members():
    payload = _organisation(
        [
            _user(ANALYST, "analyst"),
            _user(FORMER, "former", state="deleted"),
            _user(STAFF, "staff", sysadmin=True, capacity="admin"),
        ]
    )
    assert hdx_members.reduce_organisation(payload) == [ANALYST]


def test_an_organisation_with_no_members_is_an_empty_list_not_an_error():
    assert hdx_members.reduce_organisation(_organisation([])) == []


def test_an_answer_without_its_users_is_refused_not_read_as_nobody():
    payload = _organisation([])
    del payload["users"]
    with pytest.raises(hdx_members.Malformed, match="include_users"):
        hdx_members.reduce_organisation(payload)


@pytest.mark.parametrize("bad", [None, "", "not-a-fingerprint", ANALYST.upper(), ANALYST + "0"])
def test_a_member_without_a_proper_fingerprint_stops_the_reduction(bad):
    payload = _organisation([_user(ANALYST, "analyst"), _user(bad, "odd")])
    with pytest.raises(hdx_members.Malformed) as refused:
        hdx_members.reduce_organisation(payload)
    said = str(refused.value)
    assert "member 2 of 2" in said  # which one, by position
    assert "odd" not in said and (not bad or bad not in said)  # never by name or value


def test_a_member_whose_state_or_role_cannot_be_read_stops_the_reduction():
    user = _user(ANALYST, "analyst")
    user["sysadmin"] = "no"
    with pytest.raises(hdx_members.Malformed, match="sysadmin"):
        hdx_members.reduce_organisation(_organisation([user]))


# --- the copy ------------------------------------------------------------------------------


def _copy(**changed):
    fields = {
        "organisation": "sample_lab",
        "hdx_organisation": "sample-lab",
        "source": "fixture",
        "fingerprints": [ANALYST],
        "fetched_at": "2026-12-23T10:00:00Z",
    }
    return hdx_members.member_copy(**{**fields, **changed})


@pytest.mark.parametrize(
    "changed",
    [
        {"organisation": "Sample Lab"},
        {"organisation": "../sample_lab"},
        {"hdx_organisation": "sample lab"},
        {"source": "somewhere"},
        {"fingerprints": [ANALYST, "analyst@example.org"]},
        {"fingerprints": "ab03"},
        {"fetched_at": "yesterday"},
    ],
)
def test_a_copy_that_is_not_shaped_like_one_is_never_made(changed):
    with pytest.raises(hdx_members.Malformed):
        _copy(**changed)


def test_a_copy_lists_each_fingerprint_once_in_order():
    assert _copy(fingerprints=[SECOND, ANALYST, SECOND])["fingerprints"] == [ANALYST, SECOND]


# --- the one request to HDX ----------------------------------------------------------------


def test_fetching_makes_one_request_for_the_organisation_with_its_users():
    opener = _Opener(_answer(_organisation([_user(ANALYST, "analyst")])))
    got = hdx_members.fetch_organisation(
        "https://hdx.test", "the-token", "sample-lab", opener=opener
    )
    assert got["name"] == "sample-lab"
    assert len(opener.asked) == 1
    asked = opener.asked[0]
    assert asked.full_url == "https://hdx.test/api/3/action/organization_show"
    assert json.loads(asked.data) == {
        "id": "sample-lab",
        "include_users": True,
        "include_datasets": False,
    }


def test_the_token_travels_only_in_the_authorization_header():
    opener = _Opener(_answer(_organisation([])))
    hdx_members.fetch_organisation("https://hdx.test", "the-token", "sample-lab", opener=opener)
    asked = opener.asked[0]
    assert asked.get_header("Authorization") == "the-token"
    assert "the-token" not in asked.full_url
    assert b"the-token" not in asked.data


@pytest.mark.parametrize(
    "address",
    ["http://hdx.test", "https://hdx.test/somewhere", "https://user@hdx.test", "hdx.test"],
)
def test_the_token_is_not_sent_to_an_address_that_is_not_a_plain_https_site(address):
    opener = _Opener(_answer(_organisation([])))
    with pytest.raises(hdx_members.Refused):
        hdx_members.fetch_organisation(address, "the-token", "sample-lab", opener=opener)
    assert opener.asked == []


def test_a_redirect_is_never_followed_so_the_token_goes_nowhere_else():
    handler = hdx_members.NoRedirect()
    with pytest.raises(hdx_members.Refused, match="redirect"):
        handler.redirect_request(None, None, 302, "Found", {}, "https://elsewhere.test/")


def test_when_hdx_refuses_the_error_says_the_status_and_nothing_hdx_wrote():
    body = io.BytesIO(b'{"error": {"message": "User Full analyst not authorised"}}')
    refusal = urllib.error.HTTPError("https://hdx.test/x", 403, "Forbidden", {}, body)
    opener = _Opener(refusal)
    with pytest.raises(hdx_members.Refused) as refused:
        hdx_members.fetch_organisation("https://hdx.test", "the-token", "sample-lab", opener=opener)
    said = str(refused.value)
    assert "HTTP 403" in said and "organization_show" in said
    assert "analyst" not in said and "the-token" not in said and "hdx.test" not in said


def test_when_hdx_cannot_be_reached_the_error_does_not_name_the_address():
    opener = _Opener(urllib.error.URLError("no route to hdx.test"))
    with pytest.raises(hdx_members.Refused) as refused:
        hdx_members.fetch_organisation("https://hdx.test", "the-token", "sample-lab", opener=opener)
    assert "hdx.test" not in str(refused.value) and "the-token" not in str(refused.value)


def test_an_answer_about_another_organisation_is_refused():
    other = _organisation([_user(ANALYST, "analyst")])
    other["name"] = "another-lab"
    opener = _Opener(_answer(other))
    with pytest.raises(hdx_members.Malformed, match="another organisation"):
        hdx_members.fetch_organisation("https://hdx.test", "the-token", "sample-lab", opener=opener)


# --- the command ---------------------------------------------------------------------------


def test_the_fixture_command_writes_a_copy_of_made_up_members(cli, tmp_path, capsys):
    addresses = tmp_path / "addresses.txt"
    addresses.write_text("analyst@example.org\n\n  Second.Analyst@example.org  \n")
    out = tmp_path / "out"
    cli.main(
        [
            "fixture",
            "--organisation",
            "sample_lab",
            "--hdx-organisation",
            "sample-lab",
            "--addresses",
            str(addresses),
            "--out",
            str(out),
        ]
    )
    copy = json.loads((out / "_hdx_members" / "sample_lab.json").read_text())
    assert copy["source"] == "fixture"
    assert copy["fingerprints"] == [ANALYST, SECOND]
    said = capsys.readouterr().out
    assert "2 fingerprints" in said
    assert "@" not in said and ANALYST not in said  # counts only: no address, no fingerprint


def test_the_hdx_command_writes_only_the_reduced_copy_and_says_which_hdx_it_came_from(
    cli, tmp_path, monkeypatch, capsys
):
    asked = []

    def fetch(site, token, hdx_organisation):
        asked.append((site, token, hdx_organisation))
        return _organisation([_user(ANALYST, "analyst"), _user(STAFF, "staff", sysadmin=True)])

    monkeypatch.setattr(cli.hdx_members, "fetch_organisation", fetch)
    monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)  # the test's settings only
    monkeypatch.setenv("HDX_DEV_URL", "https://hdx.test")
    monkeypatch.setenv("HDX_DEV_API_TOKEN", "the-token")
    out = tmp_path / "out"
    cli.main(
        [
            "hdx",
            "--organisation",
            "sample_lab",
            "--hdx-organisation",
            "sample-lab",
            "--out",
            str(out),
        ]
    )
    assert asked == [("https://hdx.test", "the-token", "sample-lab")]
    written = (out / "_hdx_members" / "sample_lab.json").read_text()
    copy = json.loads(written)
    assert copy["source"] == "hdx-dev" and copy["fingerprints"] == [ANALYST]
    assert "analyst" not in written and "the-token" not in written and "hdx.test" not in written
    said = capsys.readouterr().out
    assert "the-token" not in said and "hdx.test" not in said and ANALYST not in said


def test_the_hdx_command_says_which_setting_is_missing(cli, tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "load_dotenv", lambda *a, **k: None)
    monkeypatch.delenv("HDX_DEV_URL", raising=False)
    monkeypatch.setenv("HDX_DEV_API_TOKEN", "the-token")
    with pytest.raises(SystemExit, match="HDX_DEV_URL"):
        cli.main(
            ["hdx", "--organisation", "sample_lab", "--hdx-organisation", "sample-lab"]
            + ["--out", str(tmp_path / "out")]
        )


def test_the_command_refuses_to_write_a_copy_where_git_would_track_it(cli, tmp_path):
    addresses = tmp_path / "addresses.txt"
    addresses.write_text("analyst@example.org\n")
    tracked = REPO / "tests" / "_never_written"
    with pytest.raises(SystemExit, match="git"):
        cli.main(
            [
                "fixture",
                "--organisation",
                "sample_lab",
                "--hdx-organisation",
                "sample-lab",
                "--addresses",
                str(addresses),
                "--out",
                str(tracked),
            ]
        )
    assert not tracked.exists()


def test_the_command_asks_the_repository_the_path_is_in_not_only_this_one(cli, tmp_path):
    """Another checkout (the main one, when this runs from a worktree) is public too."""
    import subprocess

    other = tmp_path / "another_checkout"
    other.mkdir()
    subprocess.run(["git", "init", "-q", str(other)], check=True)
    (other / ".gitignore").write_text("kept_out/\n")
    (other / "kept_out").mkdir()  # git matches "kept_out/" only against a folder that exists
    addresses = tmp_path / "addresses.txt"
    addresses.write_text("analyst@example.org\n")
    common = ["fixture", "--organisation", "sample_lab", "--hdx-organisation", "sample-lab"]
    common += ["--addresses", str(addresses)]
    with pytest.raises(SystemExit, match="git"):
        cli.main([*common, "--out", str(other / "tracked" / "deep")])
    assert not (other / "tracked").exists()
    cli.main([*common, "--out", str(other / "kept_out")])
    assert (other / "kept_out" / "_hdx_members" / "sample_lab.json").exists()


def test_the_command_refuses_a_list_of_addresses_that_git_would_track(cli, tmp_path):
    with pytest.raises(SystemExit, match="git"):
        cli.main(
            [
                "fixture",
                "--organisation",
                "sample_lab",
                "--hdx-organisation",
                "sample-lab",
                "--addresses",
                str(REPO / "README.md"),
                "--out",
                str(tmp_path / "out"),
            ]
        )


def test_the_fixture_command_refuses_a_line_that_is_not_an_address(cli, tmp_path):
    addresses = tmp_path / "addresses.txt"
    addresses.write_text("analyst@example.org\nnot an address\n")
    with pytest.raises(SystemExit, match="line 2"):
        cli.main(
            [
                "fixture",
                "--organisation",
                "sample_lab",
                "--hdx-organisation",
                "sample-lab",
                "--addresses",
                str(addresses),
                "--out",
                str(tmp_path / "out"),
            ]
        )
