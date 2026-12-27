import json
import sqlite3
import time
from contextlib import contextmanager

from fastapi import HTTPException

from .config import DATA


@contextmanager
def connection():
    db = sqlite3.connect(DATA / "projects.sqlite", timeout=30)
    try:
        with db:
            yield db
    finally:
        db.close()


def init():
    DATA.mkdir(exist_ok=True, parents=True)
    with connection() as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, updated REAL, value TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS documents(id TEXT PRIMARY KEY, value TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS summaries(id TEXT PRIMARY KEY, value TEXT)")
        for (key,) in db.execute("SELECT id FROM jobs").fetchall():
            info = status(key, db)
            if info and info["state"] not in ("running", "queued", "stopping"):
                continue
            task = json.loads(db.execute("SELECT value FROM jobs WHERE id=?", (key,)).fetchone()[0])
            if task["state"] in ("running", "queued", "stopping"):
                task.update(state="paused", stage="服务重启，已保留完成的段落")
            _write(db, task)


def dump(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def public(job):
    return {
        k: v
        for k, v in job.items()
        if k
        not in (
            "consent_url",
            "consent_model",
            "run_id",
            "docs",
            "original",
            "history",
            "transcript",
            "input",
            "asr_done",
        )
    } | {"canUndo": bool(job.get("history"))}


def _write(db, job):
    data = job.copy()
    key = data["id"]
    if "docs" in data:
        docs = data.pop("docs")
        if not db.execute("SELECT 1 FROM documents WHERE id=?", (key,)).fetchone():
            db.execute("INSERT INTO documents VALUES(?,?)", (key, dump(docs)))
    summary = {
        k: data.get(k)
        for k in ("id", "title", "state", "stage", "updated", "mode")
        + ("demo", "real", "version", "run_id")
    }
    summary.update(
        count=len(data["items"]),
        handled=sum(bool(r.get("decision")) for r in data["items"]),
        done=sum("label" in r for r in data["items"]),
    )
    db.execute("INSERT OR REPLACE INTO jobs VALUES(?,?,?)", (key, data["updated"], dump(data)))
    db.execute("INSERT OR REPLACE INTO summaries VALUES(?,?)", (key, dump(summary)))


def save(job):
    job["updated"] = time.time()
    with connection() as db:
        _write(db, job)


def status(key, db=None):
    if db is None:
        with connection() as db:
            return status(key, db)
    row = db.execute("SELECT value FROM summaries WHERE id=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def get(key, *, documents=True):
    with connection() as db:
        row = db.execute("SELECT value FROM jobs WHERE id=?", (key,)).fetchone()
        if row is None:
            raise HTTPException(404, "找不到这份审校")
        job = json.loads(row[0])
        if documents:
            docs = db.execute("SELECT value FROM documents WHERE id=?", (key,)).fetchone()
            if docs:
                job["docs"] = json.loads(docs[0])
    return job


def history():
    with connection() as db:
        entries = db.execute(
            "SELECT summaries.value FROM jobs JOIN summaries USING(id) ORDER BY updated DESC"
        ).fetchall()
    result = []
    for (raw,) in entries:
        entry = json.loads(raw)
        entry.pop("run_id", None)
        result.append(entry)
    return result


def delete(key):
    with connection() as db:
        for table in ("jobs", "documents", "summaries"):
            db.execute(f"DELETE FROM {table} WHERE id=?", (key,))
