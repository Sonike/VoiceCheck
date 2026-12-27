import time

import pytest
from fastapi.testclient import TestClient

from voicecheck import app, config, jobs, storage

H = {"X-VoiceCheck": "studio"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    for mod in [app, storage, jobs]:
        monkeypatch.setattr(mod, "DATA", tmp_path)
    monkeypatch.setattr(config, "MODELS", tmp_path / "empty")
    monkeypatch.setenv("VC_NO_DEMO", "1")
    with TestClient(app.app) as c:
        yield c


def wait(c, key):
    for _ in range(200):
        j = c.get("/api/jobs/" + key).json()
        if j["state"] in ("ready", "error", "paused"):
            return j
        time.sleep(0.025)
    raise AssertionError("Task did not terminate")


def create(c, text="货物 10 件。", ref="货物 12 件。", mode="rules"):
    r = c.post(
        "/api/jobs",
        headers=H,
        files={"sources": ("fact.txt", ref.encode())},
        data={"text": text, "mode": mode, "title": "<script>hi</script>"},
    )
    assert r.is_success, r.text
    return wait(c, r.json()["id"])


def test_review_exports(client):
    c = client
    j = create(c)
    assert j["items"][0]["label"] == "矛盾"
    root = "/api/jobs/" + j["id"]
    data = dict(version=0, decision="accepted", row="VO_001", revision="实际共 12 件。")
    assert c.post(root + "/review", json=data, headers=H).json()["canUndo"]
    assert c.post(root + "/review", json=data, headers=H).status_code == 409
    assert c.get(root + "/export/script").content.decode() == "实际共 12 件。"
    assert b"<script>" not in c.get(root + "/export/report").content
    assert c.get(root + "/export/json").json()["items"][0]["text"] == "货物 10 件。"
    assert c.get(root + "/export/srt").status_code == 400
    assert c.get(root + "/file/projects.sqlite").status_code == 404
    assert c.post(root + "/review", json={"decision": "undo", "version": 1}, headers=H).is_success
    assert c.get(root + "/export/script").content.decode() == "货物 10 件。"
    assert c.post(root + "/control/delete", headers=H).is_success
    assert c.get(root).status_code == 404


def test_permissions(client):
    c = client
    assert c.post("/api/demo").status_code == 403
    assert (
        c.post("/api/demo", headers={**H, "Origin": "https://not-local.invalid"}).status_code == 403
    )
    assert (
        c.post(
            "/api/jobs",
            headers=H,
            files={"sources": ("test.py", b"hello")},
            data={"text": "aaa"},
        ).status_code
        == 422
    )
    assert (
        c.post(
            "/api/jobs",
            headers=H,
            files={"sources": ("test.txt", b"hello")},
            data={"mode": "remote", "text": "abc"},
        ).status_code
        == 422
    )
    assert c.get("/api/jobs").json() == []


def test_failure_state(client):
    j = create(client, ref="   ")
    assert j["state"] == "error" and "提取" in j["error"]


def test_demo(client):
    r = client.post("/api/demo", headers=H).json()
    assert r["demo"] and r["state"] == "ready" and not r["canUndo"]
    base = "/api/jobs/" + r["id"]
    assert (
        client.get(base + "/file/sample.mp4", headers={"Range": "bytes=10-19"}).status_code == 206
    )
    assert any("92%" in e["quote"] for e in client.get(base + "/source/0?page=2").json())
    assert client.get(base + "/export/srt").status_code == 200


def test_pause_resume(client, monkeypatch):
    from threading import Event

    before, after = Event(), Event()
    original = jobs.Auditor.run

    def slow(a, t):
        before.set()
        after.wait(3)
        return original(a, t)

    monkeypatch.setattr(jobs.Auditor, "run", slow)
    r = client.post(
        "/api/jobs",
        headers=H,
        files={"sources": ("info.txt", "示例。".encode())},
        data={"text": "示例。测试。"},
    )
    key = r.json()["id"]
    assert before.wait(2)
    root = "/api/jobs/" + key
    assert client.post(root + "/control/pause", headers=H).is_success
    after.set()
    j = wait(client, key)
    assert (
        j["state"] == "paused" and j["items"][0]["label"] == "支持" and "label" not in j["items"][1]
    )
    assert client.post(root + "/control/resume", headers=H).is_success
    assert wait(client, key)["state"] == "ready"


def test_bench_references(client):
    from bench.run import options, proved

    reports = client.get("/api/bench").json()
    assert reports
    for report in reports:
        assert set(report) == {"dataset", "method", "model", "metrics"}
        url = f"/api/bench/{report['dataset']}/{report['method']}"
        rows = client.get(url).json()["rows"]
        assert len(rows) == report["metrics"]["total"]
        for row in rows:
            assert (row["pass"] and row["citationPass"]) == proved(row)
            assert [x["key"] for x in row["reference"]] == list(
                dict.fromkeys(k for g in options(row["gold"]) for k in g)
            )
    assert client.get("/api/bench/unknown/agent").status_code == 404
    assert client.get("/api/bench/dev/agent.json").status_code == 404


def test_alternative_citations(client, tmp_path, monkeypatch):
    from bench.run import cases

    monkeypatch.setattr(app, "ROOT", tmp_path)
    folder = tmp_path / "bench/results"
    folder.mkdir(parents=True)
    rows = []
    for report, docs, _ in cases("cfever-test"):
        rows.append(
            dict(
                report=report,
                text="测试",
                truth="支持",
                label="支持",
                gold=[[1, 2], [3]],
                evidence=[dict(key=k) for k in ([2, 3] if not rows else [1])],
            )
        )
        if len(rows) == 2:
            break
    data = dict(dataset="cfever-test", method="agent", metrics={}, model="mock", rows=rows)
    (folder / "cfever-test-agent.json").write_text(storage.dump(data))
    result = client.get("/api/bench/cfever-test/agent").json()["rows"]
    assert [r["citationPass"] for r in result] == [True, False]
    assert result[1]["reference"][0]["quote"] == docs[0]["quote"]


def test_recover_after_restart(client):
    job = jobs.initial("断点", "rules")
    job.update(state="running", items=[dict(id="VO_001", label="支持")])
    storage.save(job)
    storage.init()
    paused = storage.get(job["id"])
    assert paused["state"] == "paused" and paused["items"] == job["items"]


def test_remote_requires_confirmation(client, monkeypatch):
    import httpx

    requests = []

    def stub(url, **kw):
        requests.append((url, kw))
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"label":"支持","ids":[1],"reason":"一致"}'}}]
            },
        )

    monkeypatch.setattr(httpx, "post", stub)
    monkeypatch.setenv("VC_API_BASE", "https://stub.invalid/v1")
    monkeypatch.setenv("VC_MODEL", "mock")
    monkeypatch.setenv("VC_API_KEY", "test-only")
    data = {"mode": "remote", "text": "小河结冰。"}
    files = {"sources": ("a.txt", "小河已经结冰。".encode())}
    assert client.post("/api/jobs", headers=H, files=files, data=data).status_code == 422
    assert not requests
    j = client.post("/api/jobs", headers=H, files=files, data={**data, "consent": True}).json()
    final = wait(client, j["id"])
    assert final["state"] == "ready" and len(requests) == 1
    assert requests[0][0] == "https://stub.invalid/v1/chat/completions"
    assert final["items"][0]["provider"] == "stub.invalid" and "test-only" not in str(final)
    assert final["items"][0]["model"] == "mock"


def test_script_warnings(client):
    j = create(client, "# 文稿\n[VO_001] 货物。\n漏掉的正文\n> 引用")
    assert len(j["warnings"]) == 1 and "第 3 行" in j["warnings"][0]
    raw = "WEBVTT\n\nSTYLE\n::cue {}\n\nNOTE test\nignore\n\nREGION\nid:X\n\nID\n00:01.000 --> 00:02.000\n货物"
    assert create(client, raw)["warnings"] == []


@pytest.mark.parametrize("ext", ["vtt", "srt"])
def test_fake_subtitle(client, ext):
    r = client.post(
        "/api/jobs", headers=H, files={"sources": ("x.txt", b"x"), "script": ("x." + ext, b"hello")}
    )
    j = wait(client, r.json()["id"])
    assert j["state"] == "error" and "第 1 行" in j["error"]


def test_queue_generation(client, monkeypatch):
    pending = []
    monkeypatch.setattr(jobs.pool, "submit", lambda fn, *args: pending.append(lambda: fn(*args)))
    j = jobs.initial("测试", "rules")
    j.update(original="货物。", docs=[dict(doc=0, page=1, quote="货物。", source="x")])
    jobs.enqueue(j)

    def act(name):
        return client.post("/api/jobs/" + j["id"] + "/control/" + name, headers=H).json()

    assert act("pause")["state"] == "paused"
    act("resume")
    pending.pop(0)()
    assert storage.get(j["id"])["state"] == "queued"
    storage.init()
    act("resume")
    pending.pop(0)()
    assert storage.get(j["id"])["state"] == "queued"
    act("pause")
    act("delete")
    pending.pop(0)()
    assert storage.history() == []


def test_last_pause(client, monkeypatch):
    original = jobs.checkpoint

    def wrapped(job, stage, *args, **kwargs):
        original(job, stage, *args, **kwargs)
        if stage.startswith("已完成"):
            app.control(job["id"], "pause")

    monkeypatch.setattr(jobs, "checkpoint", wrapped)
    j = create(client)
    assert j["state"] == "paused" and j["items"][0]["label"]
    app.control(j["id"], "resume")
    assert wait(client, j["id"])["state"] == "ready"


def test_changed_model(client, monkeypatch):
    monkeypatch.setenv("VC_API_BASE", "https://stub.invalid")
    monkeypatch.setenv("VC_MODEL", "new")
    j = jobs.initial("授权", "remote")
    j.update(state="paused", consent_url="https://stub.invalid", consent_model="old")
    storage.save(j)
    monkeypatch.setattr(jobs.pool, "submit", lambda *a: None)
    url = "/api/jobs/" + j["id"] + "/control/resume"
    assert client.post(url, headers=H).status_code == 409
    monkeypatch.setenv("VC_MODEL", "old")
    monkeypatch.setenv("VC_API_BASE", "https://other.invalid")
    assert client.post(url, headers=H).status_code == 409


def test_stream_limit(client, monkeypatch):
    import httpx

    monkeypatch.setattr(app, "MAX_UPLOAD", 200, raising=False)
    req = httpx.Request(
        "POST",
        "http://testserver/api/jobs",
        files={"sources": ("a.txt", b"a" * 300)},
        data={"text": "test"},
    )
    body = req.read()
    r = client.post(
        "/api/jobs",
        headers={**H, "content-type": req.headers["content-type"]},
        content=iter([body[:170], body[170:]]),
    )
    assert r.status_code == 413 and not storage.history()


def test_migrate_legacy(client):
    j = jobs.initial("旧库", "rules")
    j.update(
        state="ready",
        updated=1,
        docs=[{"quote": "原文"}],
        items=[{"label": "支持"}],
        history=[{"index": 0}],
    )
    with storage.connection() as db:
        db.execute("INSERT INTO jobs VALUES(?,?,?)", (j["id"], 1, storage.dump(j)))
    storage.init()
    storage.init()
    assert storage.get(j["id"]) == j and storage.history()[0]["done"] == 1
    with storage.connection() as db:
        assert "原文" not in db.execute("SELECT value FROM jobs").fetchone()[0]


def test_remote_rule_shortcut(client, monkeypatch):
    monkeypatch.setenv("VC_API_BASE", "https://stub.invalid")
    monkeypatch.setenv("VC_MODEL", "mock")
    import httpx

    monkeypatch.setattr(httpx, "post", lambda *a, **kw: pytest.fail("unexpected remote request"))
    r = client.post(
        "/api/jobs",
        headers=H,
        files={"sources": ("a.txt", b"hello")},
        data={"mode": "remote", "text": "hello", "consent": True},
    )
    row = wait(client, r.json()["id"])["items"][0]
    assert row["calls"] == 0 and "provider" not in row and row["model"] == "rules"
