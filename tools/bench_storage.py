"""Run from repository root with python -m tools.bench_storage."""

import statistics
import tempfile
from pathlib import Path
from time import perf_counter

from voicecheck import jobs, storage


def measure(fn, repeats=20):
    times = []
    for _ in range(repeats):
        start = perf_counter()
        fn()
        times.append((perf_counter() - start) * 1000)
    return round(statistics.median(times), 2)


def main():
    with tempfile.TemporaryDirectory() as folder:
        storage.DATA = Path(folder)
        storage.init()
        job = jobs.initial("存储基准", "rules")
        docs = [
            dict(
                doc=i // 4000,
                page=i // 20,
                source="资料.pdf",
                quote=f"记录 {i}。" + "传感器在不同环境下的采样结果。" * 8,
            )
            for i in range(8000)
        ]
        job.update(
            docs=docs,
            items=[
                dict(
                    id=f"VO_{i:03}",
                    text="传感器读数正常。",
                    label="支持",
                    evidence=[docs[i]],
                    trace=[dict(detail="原文核查完成。")],
                )
                for i in range(500)
            ],
        )
        storage.save(job)

        def tick():
            jobs.checkpoint(job, "正在核查")

        tick()
        print("checkpoint median ms", measure(tick))
        print("history median ms", measure(storage.history))
        print("sqlite bytes", (storage.DATA / "projects.sqlite").stat().st_size)


if __name__ == "__main__":
    main()
