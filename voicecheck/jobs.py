"""Run one local inference task at a time and checkpoint at claim boundaries."""

import json
import os
import shutil
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from urllib.parse import urlsplit

from . import storage as store
from .agent import Auditor
from .config import DATA, ROOT, ready
from .inference import invoke, transcribe
from .inputs import check_video, extract, parse_with_warnings, read_text, srt
from .media import align, channel_check
from .retrieval import Index
from .vision import associate

lock = threading.RLock()
pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="voicecheck")


def initial(title, mode):
    return dict(
        id=uuid.uuid4().hex,
        title=title,
        mode=mode,
        state="queued",
        stage="等待审校",
        version=0,
        history=[],
        sources=[],
        items=[],
        created=time.time(),
        duration=0,
        video="",
        demo=False,
        with_audio=False,
        transcribe=False,
    )


def enqueue(job):
    job.update(state="queued", stage="已排队", error="", run_id=uuid.uuid4().hex)
    store.save(job)
    pool.submit(process, job["id"], job["run_id"])


class Paused(Exception):
    pass


def authorized(job):
    return job["mode"] != "remote" or (
        bool(job.get("consent_model") and job.get("consent_url"))
        and job["consent_model"] == os.getenv("VC_MODEL")
        and job["consent_url"] == os.getenv("VC_API_BASE")
    )


def active(current, run_id):
    return (
        current
        and current.get("run_id") == run_id
        and current["state"] in ("queued", "running", "stopping")
    )


def checkpoint(job, stage, state="running"):
    with lock:
        current = store.status(job["id"])
        if not active(current, job.get("run_id")):
            raise Paused()
        if current["state"] == "stopping":
            job.update(state="paused", stage="已暂停，已保留进度")
            store.save(job)
            raise Paused()
        job.update(stage=stage, state=state)
        store.save(job)


def process(key, run_id):
    with lock:
        current = store.status(key)
        if not active(current, run_id) or current["state"] != "queued":
            return
        job = store.get(key)
    try:
        folder = DATA / key
        checkpoint(job, "拆分参考资料")
        if not job.get("docs"):
            docs = []
            for k, d in enumerate(job["sources"]):
                docs.extend(extract(folder / d["path"], d["name"], k))
            if len(docs) > 8000:
                raise ValueError("总计超过 8000 个片段，请分批处理")
            job["docs"] = docs
        if job["video"]:
            video = folder / job["video"]
            job["duration"], job["with_audio"] = check_video(video)
        if not job.get("original") and job.get("input"):
            job["original"] = read_text(folder / job["input"])
        if job.get("original") and job["transcribe"] and not job["with_audio"]:
            job["transcribe"] = False
            job["notice"] = "视频没有音轨，已改用提交的口播或字幕。"
        if (not job.get("original") or job["transcribe"]) and not job.get("asr_done"):
            if not job["video"] or not job["with_audio"]:
                raise ValueError("未检测到音轨，请提供文稿或有声视频。")
            if not ready("whisper"):
                raise ValueError("请先安装 Whisper 离线模型或提供 SRT 字幕")
            checkpoint(job, "本地语音识别")
            job["transcript"] = transcribe(
                video, lambda p: checkpoint(job, f"语音识别 {min(100, int(p * 100))}%")
            )
            job["asr_done"] = True
            if not job.get("original"):
                job["original"] = srt(job["transcript"])
                job["format"] = "srt"
        if not job["items"]:
            job["original"], job["items"], job["warnings"] = parse_with_warnings(
                job.get("original", ""), job.get("format")
            )
            if job.get("transcript"):
                align(job["items"], job["transcript"])
        checkpoint(job, "建立检索索引")
        idx = Index(job["docs"])
        call = None
        if job["mode"] == "remote":
            if not authorized(job):
                raise ValueError("模型接口或名称已变更，请新建项目重新确认传输")
            call = partial(invoke, endpoint=job["consent_url"], model=job["consent_model"])
        auditor = Auditor(idx, job["mode"], call=call)
        for i, row in enumerate(job["items"]):
            if row.get("label"):
                continue
            checkpoint(job, f"正在核查 {i + 1} / {len(job['items'])}")
            result = auditor.run(row["text"])
            if job["video"]:
                result["visual"] = channel_check(
                    row, video, folder / f"frame_{i}.jpg", job["duration"]
                )
            result["model"] = result["mode"] if result["calls"] else "rules"
            if result["model"] == "remote":
                result["provider"] = urlsplit(job["consent_url"]).hostname
                result["model"] = job["consent_model"]
            row.update(**result)
            checkpoint(job, f"已完成 {i + 1} / {len(job['items'])}")
        if job["video"]:
            associate(job["items"], folder, lambda stage: checkpoint(job, stage))
        checkpoint(job, "审校完成", "ready")
    except Paused:
        return
    except Exception as e:
        traceback.print_exc()
        msg = (
            str(e)[:240]
            if isinstance(e, (ValueError, RuntimeError))
            else f"{type(e).__name__}，请确认文件格式、模型服务与可用内存。"
        )
        with lock:
            if not active(store.status(key), run_id):
                return
            job = store.get(key)
            job.update(state="error", error=msg, stage="审校中断，可继续重试")
            store.save(job)


REPORT = "{}年国民经济和社会发展统计公报.txt"
SAMPLES = {
    "lab": dict(
        folder="examples/lab",
        title="无线传感器传输实验",
        sources={"source.pdf": "传感器试验简报.pdf"},
        input="sample.srt",
        video="sample.mp4",
        real=False,
    ),
    "bulletin": dict(
        folder="examples/bulletin",
        title="2024 年经济数据速览",
        sources={"2023.txt": REPORT.format(2023), "2024.txt": REPORT.format(2024)},
        input="口播.txt",
        video="",
        real=True,
    ),
}


def sample(name):
    """A new job from a bundled example. Bulletin texts are shared with the benchmark."""
    spec = SAMPLES[name]
    base = ROOT / spec["folder"]
    job = initial(spec["title"], "qwen")
    folder = DATA / job["id"]
    folder.mkdir()
    for path, title in spec["sources"].items():
        source = base / path if (base / path).is_file() else ROOT / "bench/sources" / title
        shutil.copyfile(source, folder / path)
    for path in filter(None, (spec["input"], spec["video"])):
        shutil.copyfile(base / path, folder / path)
    job.update(
        demo=True,
        real=spec["real"],
        sources=[dict(name=title, path=path) for path, title in spec["sources"].items()],
        input=spec["input"],
        format=spec["input"].rsplit(".", 1)[1],
        video=spec["video"],
        transcribe=bool(spec["video"]) and ready("whisper"),
    )
    return job, base


def demo(name="lab"):
    """Show saved results of an earlier real run, so the first launch needs no model."""
    job, base = sample(name)
    if (base / "review.json").is_file():
        cache = json.loads((base / "review.json").read_text())
        job.update(**cache, state="ready", stage="演示审校完成")
        for frame in base.glob("frame_*.jpg"):
            shutil.copyfile(frame, DATA / job["id"] / frame.name)
        store.save(job)
    else:
        if not ready("qwen"):
            job["mode"] = "rules"
        enqueue(job)
    return job
