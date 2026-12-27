"""Opt in with VC_REAL=1 VC_MODELS=/path/to/models python -m pytest -q -s."""

import os
import time

import pytest
from fastapi.testclient import TestClient

from voicecheck import app, jobs, storage
from voicecheck.config import ROOT, capabilities
from voicecheck.inputs import parse_script


@pytest.mark.skipif(os.getenv("VC_REAL") != "1", reason="Requires local Whisper, CLIP and FFmpeg")
def test_video_only(tmp_path, monkeypatch):
    for mod in (app, jobs, storage):
        monkeypatch.setattr(mod, "DATA", tmp_path)
    monkeypatch.setenv("VC_NO_DEMO", "1")
    assert all(capabilities()[k] for k in ["whisper", "clip", "ffmpeg", "ocr", "bge"])
    base = ROOT / "examples/lab"
    with TestClient(app.app) as c:
        res = c.post(
            "/api/jobs",
            headers={"X-VoiceCheck": "studio"},
            files={
                "sources": ("lab.pdf", (base / "source.pdf").read_bytes()),
                "video": ("demo.mp4", (base / "sample.mp4").read_bytes()),
            },
            data={"mode": "rules"},
        )
        assert res.status_code == 200, res.text
        url = "/api/jobs/" + res.json()["id"]
        until = time.monotonic() + 170
        while time.monotonic() < until:
            r = c.get(url).json()
            if r["state"] in ("ready", "error"):
                break
            time.sleep(0.3)
        assert r["state"] == "ready", r.get("error", r["stage"])
        items = r["items"]
        print("ASR", [(t["start"], t["text"]) for t in items])
        assert len(items) >= 3 and all(x["end"] > x["start"] >= 0 for x in items)
        assert all(x["visual"]["match"]["total"] == len(items) for x in items)
        assert any(x["visual"]["ocr"] for x in items)
        assert (
            c.get(url + "/file/" + items[0]["visual"]["frame"]).headers["content-type"]
            == "image/jpeg"
        )
        exported = c.get(url + "/export/srt")
        assert exported.status_code == 200
        _, cues = parse_script(exported.content.decode())
        assert [x["text"] for x in cues] == [x["text"] for x in items]
        assert [x["start"] for x in cues] == [x["start"] for x in items]
