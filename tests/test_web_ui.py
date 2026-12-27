"""The web page starts runs that change a YouTube channel, so check who can use it."""

import json
import stat
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "shorts-management")]

import web_ui  # noqa: E402
from shared.youtube_auth import save_token  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(web_ui, "manager", web_ui.ProcessingManager())
    (tmp_path / "videos_today.json").write_text(json.dumps([{"id": n} for n in range(5)]))
    return web_ui.app.test_client()


def script(tmp_path, text):
    (tmp_path / "shorts_updater.py").write_text(text)


def wait_until_done(client):
    for _ in range(100):
        status = client.get("/api/status").get_json()
        if not status["is_processing"]:
            return status
        time.sleep(0.05)
    pytest.fail("the run did not end")


def test_page_opens_on_this_machine_only(client):
    assert client.get("/").status_code == 200
    assert client.get("/", headers={"Host": "127.0.0.1:5000"}).status_code == 200
    assert client.get("/", headers={"Host": "attacker.example"}).status_code == 400


@pytest.mark.parametrize("path", ["/api/start", "/api/stop", "/api/resume"])
def test_other_sites_cannot_send_forms(client, path):
    assert client.post(path, data={"limit": "1"}).status_code == 415


@pytest.mark.parametrize("limit", [0, -1, "3", True, 1.5])
def test_limit_must_be_a_positive_number(client, limit):
    assert client.post("/api/start", json={"limit": limit}).status_code == 400


def test_run_reports_every_line_and_success(client, tmp_path):
    script(tmp_path, "for n in range(300): print(n)")
    assert client.post("/api/start", json={"limit": 2}).get_json()["success"]
    status = wait_until_done(client)
    assert (status["exit_code"], status["log_total"], len(status["log"])) == (0, 300, 200)
    assert status["log"][-1]["message"] == "299"


def test_run_reports_failure(client, tmp_path):
    script(tmp_path, "raise SystemExit(3)")
    client.post("/api/start", json={})
    assert wait_until_done(client)["exit_code"] == 3


def test_stop_and_no_second_run(client, tmp_path):
    script(tmp_path, "import time; print('on', flush=True); time.sleep(30)")
    client.post("/api/start", json={})
    assert not client.post("/api/start", json={}).get_json()["success"]
    assert client.post("/api/resume", json={"video_number": 2}).status_code == 409
    while not client.get("/api/status").get_json()["log"]:
        time.sleep(0.05)
    assert client.post("/api/stop", json={}).get_json()["success"]
    assert wait_until_done(client)["stopped"]


def test_resume_keeps_the_full_list(client, tmp_path):
    assert client.post("/api/resume", json={"video_number": 3}).get_json()["success"]
    assert [v["id"] for v in json.loads((tmp_path / "videos_today.json").read_text())] == [2, 3, 4]
    assert len(json.loads((tmp_path / "videos_today.json.backup").read_text())) == 5


@pytest.mark.parametrize("number", [0, -2, None, "2"])
def test_resume_rejects_other_numbers(client, tmp_path, number):
    assert client.post("/api/resume", json={"video_number": number}).status_code == 400
    assert len(json.loads((tmp_path / "videos_today.json").read_text())) == 5


def test_token_is_private_even_if_the_file_was_not(tmp_path):
    token = tmp_path / "token.pickle"
    token.write_bytes(b"old")
    token.chmod(0o644)
    save_token(str(token), {"a": 1})
    assert stat.S_IMODE(token.stat().st_mode) == 0o600
