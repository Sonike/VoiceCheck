"""Rerun a bundled example for real and save the result: python tools/run_demo.py lab bulletin"""

import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
KEPT = ("original", "items", "duration", "docs", "with_audio", "asr_done")

with tempfile.TemporaryDirectory() as data:
    os.environ["VC_DATA"] = data
    from voicecheck import jobs, storage
    from voicecheck.config import ready

    if not all(ready(k) for k in ["qwen", "whisper", "bge"]):
        raise SystemExit("需要先安装本地模型：bash start.sh --models")
    storage.init()
    for name in sys.argv[1:] or jobs.SAMPLES:
        job, base = jobs.sample(name)
        jobs.enqueue(job)
        stage = None
        while (job := storage.get(job["id"]))["state"] not in ("ready", "error"):
            if job["stage"] != stage:
                stage = job["stage"]
                print(stage, flush=True)
            time.sleep(0.3)
        if job["state"] == "error":
            raise SystemExit(job["error"])
        for row in job["items"]:
            print(row["label"], row["calls"], row["text"], "|", row["reason"], row["suggestion"])
        for frame in (Path(data) / job["id"]).glob("frame_*.jpg"):
            (base / frame.name).write_bytes(frame.read_bytes())
        saved = {k: job[k] for k in KEPT if k in job}
        (base / "review.json").write_text(json.dumps(saved, ensure_ascii=False, indent=1) + "\n")
