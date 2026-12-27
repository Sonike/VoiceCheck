import html
import json
import os
import shutil
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import storage as store
from .config import DATA, ROOT, capabilities
from .inputs import revised, srt, stamp
from .jobs import authorized, demo, enqueue, initial, lock


@asynccontextmanager
async def lifespan(app):
    store.init()
    if not store.history() and os.getenv("VC_NO_DEMO") != "1":
        demo()
    yield


MAX_UPLOAD = 565_000_000


class UploadLimit:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        total = 0

        async def limited():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > MAX_UPLOAD:
                raise HTTPException(413, "文件总量超过限制")
            return message

        await self.app(scope, limited if scope["type"] == "http" else receive, send)


app = FastAPI(title="VoiceCheck", version="1.0", lifespan=lifespan)
app.add_middleware(UploadLimit)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["127.0.0.1", "localhost", "[::1]", "testserver"],
)


@app.middleware("http")
async def local_ui(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and (
        not origin.startswith(("http://", "https://"))
        or urlsplit(origin).netloc != request.headers.get("host")
    ):
        return JSONResponse({"detail": "请在本机页面操作"}, 403)
    if request.method not in ("GET", "HEAD") and request.headers.get("X-VoiceCheck") != "studio":
        return JSONResponse({"detail": "请求缺少本地工作台标识"}, 403)
    if not request.headers.get("content-length", "0").isdigit():
        return JSONResponse({"detail": "文件长度无效"}, 400)
    if int(request.headers.get("content-length", "0")) > MAX_UPLOAD:
        return JSONResponse({"detail": "文件总量超过限制"}, 413)
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'self'; base-uri 'none'"
    )
    if request.url.path.startswith("/api"):
        r.headers["Cache-Control"] = "no-store"
    return r


@app.get("/api/health")
def health():
    return {"voicecheck": "1.0"}


@app.get("/api/config")
def config():
    return capabilities()


@lru_cache(maxsize=64)
def bench_summary(path, modified):
    data = json.loads(path.read_text())
    return {k: data[k] for k in ("dataset", "method", "metrics", "model")}


def reports():
    from bench.run import METHODS, SETS

    for path in sorted((ROOT / "bench/results").glob("*.json")):
        summary = bench_summary(path, path.stat().st_mtime_ns)
        if summary["dataset"] in SETS and summary["method"] in METHODS:
            yield path, summary


@app.get("/api/bench")
def bench():
    return [summary for _, summary in reports()]


@app.get("/api/bench/{dataset}/{method}")
def bench_detail(dataset: str, method: str):
    from bench.run import cases, options

    for path, summary in reports():
        if (dataset, method) != (summary["dataset"], summary["method"]):
            continue
        sources = {title: docs for title, docs, _ in cases(dataset)}
        rows = json.loads(path.read_text())["rows"]
        for row in rows:
            docs = sources[row["report"]]
            groups = options(row["gold"])
            keys = dict.fromkeys(k for group in groups for k in group)
            cited = {e["key"] for e in row["evidence"]}
            row["reference"] = [dict(docs[k - 1], key=k) for k in keys]
            row["pass"] = row["label"] == row["truth"]
            row["citationPass"] = not groups or any(set(group) <= cited for group in groups)
        return dict(summary, rows=rows)
    raise HTTPException(404, "未找到该评测记录")


@app.get("/api/jobs")
def list_jobs():
    return store.history()


@app.post("/api/demo")
def new_demo(sample: Literal["lab", "bulletin"] = "lab"):
    return store.public(demo(sample))


def copy_file(f, path, stem, exts, limit):
    ext = Path(f.filename or "").suffix.lower()
    if ext not in exts:
        raise HTTPException(422, "不支持的文件格式，请检查文件扩展名")
    name = stem + ext
    n = 0
    with (path / name).open("wb") as output:
        while chunk := f.file.read(1024 * 1024):
            n += len(chunk)
            if n > limit:
                raise HTTPException(413, "文件过大，请压缩或分段")
            output.write(chunk)
    if not n:
        raise HTTPException(422, "上传的文件内容为空")
    return name


@app.post("/api/jobs")
def new_job(
    sources: list[UploadFile] = File(...),
    script: UploadFile | None = File(None),
    video: UploadFile | None = File(None),
    text: str = Form(""),
    title: str = Form(""),
    mode: str = Form("rules"),
    transcribe: bool = Form(False),
    consent: bool = Form(False),
):
    if not 1 <= len(sources) <= 5:
        raise HTTPException(422, "需要 1 到 5 份资料")
    if not (script or text.strip() or video):
        raise HTTPException(422, "请添加文稿、字幕或有声视频")
    if text.strip() and script:
        raise HTTPException(422, "只能选择一种稿件输入")
    if len(text) > 100000:
        raise HTTPException(422, "文稿过长")
    if mode not in ("qwen", "rules", "remote") or (mode != "rules" and not capabilities()[mode]):
        raise HTTPException(422, "所选引擎未就绪")
    if mode == "remote" and (not consent or not os.getenv("VC_MODEL")):
        raise HTTPException(422, "需配置远程模型并确认传输口播与证据片段")
    if video and (transcribe or not (script or text.strip())) and not capabilities()["whisper"]:
        raise HTTPException(422, "缺少本地转写模型，请同时提供口播稿并关闭转写")
    base = Path((video or script or sources[0]).filename or "新审校").stem
    job = initial((title.strip() or base or "新审校")[:80], mode)
    if mode == "remote":
        job.update(consent_url=os.environ["VC_API_BASE"], consent_model=os.environ["VC_MODEL"])
    folder = DATA / job["id"]
    folder.mkdir()
    try:
        for k, f in enumerate(sources):
            name = copy_file(
                f, folder, "ref" + str(k), (".pdf", ".txt", ".md", ".json"), 32_000_000
            )
            job["sources"].append(dict(path=name, name=Path(f.filename).name[:120]))
        if script:
            job["input"] = copy_file(
                script, folder, "script", (".srt", ".vtt", ".txt", ".md"), 1000000
            )
        job["format"] = job["input"].rsplit(".", 1)[1] if script else "txt"
        if text.strip():
            job["original"] = text
        if video:
            job["video"] = copy_file(
                video, folder, "video", (".mp4", ".mov", ".webm", ".m4v"), 400_000_000
            )
            job["transcribe"] = transcribe
        enqueue(job)
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return store.public(job)


@app.get("/api/jobs/{key}")
def get_job(key: str):
    return store.public(store.get(key, documents=False))


@app.get("/api/jobs/{key}/source/{doc}")
def source(key: str, doc: int, page: int):
    job = store.get(key)
    return [
        dict(d, key=i)
        for i, d in enumerate(job.get("docs", []), 1)
        if d["page"] == page and d["doc"] == doc
    ]


@app.get("/api/jobs/{key}/file/{name}")
def asset(key: str, name: str):
    j = store.get(key)
    allowed = (
        [j["video"]]
        + [s["path"] for s in j["sources"]]
        + [r.get("visual", {}).get("frame") for r in j["items"]]
    )
    if name not in allowed or not (DATA / key / name).is_file():
        raise HTTPException(404, "文件不存在")
    return FileResponse(DATA / key / name)


@app.post("/api/jobs/{key}/control/{action}")
def control(key: str, action: str):
    with lock:
        j = store.get(key)
        if action == "pause" and j["state"] in ("queued", "running"):
            if j["state"] == "queued":
                j.update(state="paused", stage="已暂停")
            else:
                j.update(state="stopping", stage="正在保存当前段落")
            store.save(j)
        elif action == "resume" and j["state"] in ("paused", "error"):
            if not authorized(j):
                raise HTTPException(409, "模型接口或名称已变更，请新建项目重新确认传输。")
            enqueue(j)
        elif action == "delete" and j["state"] in ("ready", "error", "paused"):
            store.delete(key)
            shutil.rmtree(DATA / key, ignore_errors=True)
            return {}
        else:
            raise HTTPException(409, "当前状态无法执行该操作，请刷新后再试")
        return store.public(j)


class Action(BaseModel):
    version: int
    decision: str
    row: str = ""
    revision: str = Field(default="", max_length=640)


@app.post("/api/jobs/{key}/review")
def review(key: str, a: Action):
    with lock:
        j = store.get(key)
        if j["version"] != a.version or j["state"] != "ready":
            raise HTTPException(409, "内容已变化，请刷新项目再操作")
        if a.decision == "undo" and j["history"]:
            old = j["history"].pop()
            r = j["items"][old["index"]]
            r.update(decision=old["decision"], revision=old["revision"])
        elif a.decision in ("accepted", "kept", "pending"):
            i = next((i for i, r in enumerate(j["items"]) if r["id"] == a.row), None)
            if i is None:
                raise HTTPException(404, "未找到口播段")
            r = j["items"][i]
            if a.decision == "accepted" and (
                not a.revision.strip()
                or "\n" in a.revision
                or "\r" in a.revision
                or "-->" in a.revision
            ):
                raise HTTPException(422, "修改稿须为非空单行文本")
            j["history"].append(
                dict(index=i, decision=r.get("decision"), revision=r.get("revision", ""))
            )
            r.update(
                decision=None if a.decision == "pending" else a.decision,
                revision=a.revision.strip() if a.decision == "accepted" else "",
            )
        else:
            raise HTTPException(400, "没有可撤销的操作")
        j["version"] += 1
        store.save(j)
        return store.public(j)


def html_report(j):
    def esc(t):
        return html.escape(str(t))

    out = [
        '<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>VoiceCheck · 审校报告</title><style>body{margin:50px auto;max-width:860px;padding:0 5%;color:#1a2841;font:16px/1.75 system-ui}article{border-top:1px solid #d7ddea;break-inside:avoid;padding:20px 0}b{color:#4f52d5}blockquote{background:#f2f5fa;padding:14px;margin:12px 0}small{color:#526380}h2{font-size:19px}</style>'
    ]
    out += [
        "<b>VOICECHECK　/　口播审校报告</b><h1>" + esc(j["title"]) + "</h1>",
        f"<p>{len(j['items'])} 段 · 已处理 {sum(bool(r.get('decision')) for r in j['items'])} 段 · {esc(j['mode'])} · 仅核对给定材料</p>",
    ]
    if j["demo"]:
        source = "国家统计局公报" if j.get("real") else "模拟试验数据"
        out.append(f"<p>{source} · 保存的本地推理结果</p>")
    for r in j["items"]:
        status = {"kept": "保留原句", "accepted": "已采纳"}.get(r.get("decision"), "待确认")
        tm = "" if r["start"] is None else stamp(r["start"])
        out.append(
            f"<article><b>{esc(r['id'])}　{tm}　{esc(r['label'])}　{status}</b><h2>{esc(r['text'])}</h2><p>{esc(r['reason'])}</p>"
        )
        if r.get("suggestion"):
            out.append("<p>建议　" + esc(r["suggestion"]) + "</p>")
        if r.get("decision") == "accepted":
            out.append("<p>定稿　" + esc(r["revision"]) + "</p>")
        for e in r["evidence"]:
            out.append(
                f"<blockquote>{esc(e['quote'])}<br><small>{esc(e['source'])} · 第 {e['page']} 页</small></blockquote>"
            )
        for alert in r.get("visual", {}).get("alerts", []):
            out.append("<small>" + esc(alert) + "</small><br>")
        out.append("</article>")
    return "".join(out) + "</html>"


@app.get("/api/jobs/{key}/export/{kind}")
def export(key: str, kind: str):
    j = store.get(key)
    if j["state"] != "ready":
        raise HTTPException(409, "请等待审校完成")
    if kind == "json":
        data = json.dumps(store.public(j), ensure_ascii=False, indent=2)
        ext = "json"
    elif kind == "report":
        data = html_report(j)
        ext = "html"
    elif kind == "script":
        data = revised(j["original"], j["items"])
        ext = j["format"]
    elif kind == "srt" and all(r["start"] is not None for r in j["items"]):
        data = srt(
            [
                {
                    **r,
                    "text": r["revision"] if r.get("decision") == "accepted" else r["text"],
                }
                for r in j["items"]
            ]
        )
        ext = "srt"
    else:
        raise HTTPException(400, "该任务无法生成此格式")
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="VoiceCheck-{key[:6]}-{kind}.{ext}"'
        },
    )


if (ROOT / "web").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web", html=True), name="studio")
