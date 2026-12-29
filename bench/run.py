"""Run the benchmarks: python -m bench.run --set cfever-calib --methods rag agent

内部集（dev / transfer / holdout）是自编短文，外部集（cfever-*）由第三方标注，公报集（bulletin-*）由真实公报变换而来。
同一提示词在贪心解码下输出固定，因此模型回复按内容缓存在 .cache/bench，消融方案之间只补算不同的部分。
耗时使用首次推理时记录的时间，命中缓存不会让结果看起来更快。
"""

import argparse
import hashlib
import json
import math
import platform
import time
from collections import Counter
from functools import partial
from pathlib import Path
from statistics import median

from voicecheck import inference
from voicecheck.agent import NA, NO, YES, Auditor
from voicecheck.config import MODELS, ROOT, ready
from voicecheck.inputs import extract, parse_script
from voicecheck.retrieval import Index

HERE = ROOT / "bench"
CACHE = ROOT / ".cache/bench"
SETS = [
    "dev",
    "transfer",
    "holdout",
    "clock",
    "cfever-calib",
    "cfever-test",
    "bulletin-calib",
    "bulletin-test",
    "lookup-calib",
    "lookup-test",
]
# name -> (Auditor options, use dense retrieval)
METHODS = {
    "literal": None,
    "direct": (dict(direct=True), False),
    "rag": (dict(rules=False, tools=False, recheck=False), True),
    # Same number of model calls as a typical claim in the full pipeline, without rules or tools.
    "rag-recheck": (dict(rules=False, tools=False), True),
    "agent": (dict(), True),
    "agent-rules": (dict(rules=False), True),
    "agent-recheck": (dict(recheck=False), True),
    "agent-tools": (dict(tools=False), True),
    "agent-dense": (dict(), False),
}


def cases(name):
    """Yield (report title, passages, [(claim, label, gold passage numbers), ...])."""
    if name == "dev":
        lab = ROOT / "examples/lab"
        docs = extract(lab / "raws/data.json", "data.json")
        _, rows = parse_script((lab / "manifests/script.md").read_text())
        lookup = {(e["page"], e["quote"]): i for i, e in enumerate(docs, 1)}
        gold = json.loads((HERE / "development.json").read_text())
        assert [r["id"] for r in rows] == [g["id"] for g in gold]
        yield (
            "无线传感器",
            docs,
            [
                (
                    row["text"],
                    ref["label"],
                    [lookup[e["page"], e["quote"]] for e in ref["evidence"]],
                )
                for row, ref in zip(rows, gold)
            ],
        )
    elif name.startswith("cfever"):
        for item in json.loads((HERE / f"{name}.json").read_text()):
            yield (
                f"CFEVER {item['id']}",
                item["docs"],
                [(item["text"], item["label"], item["gold"])],
            )
    elif name.startswith("lookup"):
        data = json.loads((HERE / f"{name}.json").read_text())
        for i, docs in enumerate(data["docs"]):
            group = [(c["text"], c["label"], c["gold"]) for c in data["cases"] if c["doc"] == i]
            if group:
                yield docs[0]["source"], docs, group
    elif name.startswith("bulletin"):
        from .bulletin import documents

        items = json.loads((HERE / f"{name}.json").read_text())
        yield (
            "国民经济和社会发展统计公报",
            documents(),
            [(c["text"], c["label"], c["gold"]) for c in items],
        )
    else:
        files = dict(transfer="scenarios.json", holdout="holdout.json", clock="clock.json")
        for item in json.loads((HERE / files[name]).read_text()):
            yield (
                item["title"],
                [
                    dict(source=item["title"], page=i, quote=s, doc=0)
                    for i, page in enumerate(item["pages"], 1)
                    for s in page
                ],
                item["cases"],
            )


def options(gold):
    """Alternative complete evidence sets. In-house sets have exactly one."""
    return gold if gold and isinstance(gold[0], list) else [gold] if gold else []


def proved(row):
    """FEVER 口径：标签正确，且引文覆盖任意一组完整证据；证据不足只看标签。"""
    cited = {e["key"] for e in row["evidence"]}
    sets = options(row["gold"])
    return row["truth"] == row["label"] and (not sets or any(set(g) <= cited for g in sets))


def interval(hits, total, z=1.96):
    """Wilson 95% interval, usable at small sample sizes."""
    if not total:
        return [0, 0]
    p = hits / total
    centre = p + z * z / (2 * total)
    spread = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return [round((centre - spread) / scale, 4), round((centre + spread) / scale, 4)]


def metrics(data):
    m = Counter((r["truth"], r["label"]) for r in data)
    labels = [YES, NO, NA]
    f1 = [2 * m[c, c] / max(1, sum(m[c, v] + m[v, c] for v in labels)) for c in labels]
    with_proof = [r for r in data if r["gold"]]
    correct = sum(m[c, c] for c in labels)
    times = sorted(r["ms"] for r in data)
    result = dict(
        total=len(data),
        correct=correct,
        ci95=interval(correct, len(data)),
        macro_f1=round(sum(f1) / 3, 4),
        proved=sum(map(proved, data)),
        joint=sum(
            r["truth"] == r["label"]
            and {e["key"] for e in r["evidence"]} in [set(g) for g in options(r["gold"])]
            for r in with_proof
        ),
        grounded=len(with_proof),
        # Telling an author that a wrong sentence is fine is the costliest mistake.
        false_support=sum(m[c, YES] for c in (NO, NA)),
        invalid=sum(r.get("invalid", False) for r in data),
        median_ms=median(times),
        p95_ms=times[min(len(times) - 1, math.ceil(0.95 * len(times)) - 1)],
        tokens=sum(r.get("tokens_in", 0) + r.get("tokens_out", 0) for r in data),
        calls=sum(r.get("calls", 0) for r in data),
        settled=sum(any(s["name"] == "程序核算" for s in r.get("stages", [])) for r in data),
        confusion=[[m[a, b] for b in labels] for a in labels],
    )
    found = [r for r in with_proof if r.get("retrieved") is not None]
    if found:
        result["recall"] = [
            sum(any(set(g) <= set(r["retrieved"]) for g in options(r["gold"])) for r in found),
            len(found),
        ]
    return result


def fingerprint():
    """Hash of the code that decides verdicts, so a result can be tied to one version."""
    names = ("agent", "checks", "quantity", "retrieval", "inference")
    body = b"".join((ROOT / f"voicecheck/{n}.py").read_bytes() for n in names)
    return hashlib.sha256(body).hexdigest()[:16]


class Recorder:
    """Call the model once per distinct prompt and remember how long it really took."""

    def __init__(self, mode):
        self.mode = mode
        self.recorded = self.spent = 0.0
        name = (MODELS / "qwen/READY").read_text().strip()[:12] if mode == "qwen" else mode
        self.folder = CACHE / name

    def __call__(self, messages, mode):
        key = hashlib.sha256(json.dumps(messages, ensure_ascii=False).encode()).hexdigest()
        path = self.folder / f"{key}.json"
        begin = time.perf_counter()
        if path.is_file():
            entry = json.loads(path.read_text())
        else:
            raw, inp, out = inference.invoke(messages, mode)
            entry = dict(raw=raw, inp=inp, out=out, seconds=time.perf_counter() - begin)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(entry, ensure_ascii=False))
        self.spent += time.perf_counter() - begin
        self.recorded += entry["seconds"]
        return entry["raw"], entry["inp"], entry["out"]


def predict(method, docs, items, mode, recorder):
    if method == "literal":
        idx = Index(docs, dense=False)
        for text, *_ in items:
            ev = [e for e in idx.docs if e["quote"] == text]
            yield idx, dict(label=YES if ev else NA, evidence=ev, ms=0)
        return
    switches, dense = METHODS[method]
    idx = Index(docs, dense=dense)
    auditor = Auditor(idx, mode, call=recorder, **switches)
    for text, *_ in items:
        recorder.recorded = recorder.spent = 0.0
        pred = auditor.run(text)
        pred["ms"] = round(pred["ms"] + 1000 * (recorder.recorded - recorder.spent))
        if not switches.get("direct"):
            pred["retrieved"] = pred["trace"][0]["ids"]
        yield idx, pred


def run(name, method, mode, destination, quiet=False):
    rows = []
    ds = list(cases(name))
    recorder = Recorder(mode)
    for title, docs, items in ds:
        for (text, truth, refs), (idx, pred) in zip(
            items, predict(method, docs, items, mode, recorder)
        ):
            assert all(idx.docs[e["key"] - 1] == e for e in pred["evidence"])
            rows.append(dict(report=title, text=text, truth=truth, gold=refs, **pred))
            if not quiet:
                mark = "✓" if truth == pred["label"] else "✗"
                print(mark, method, len(rows), truth, pred["label"], text, flush=True)
    result = dict(
        dataset=name,
        method=method,
        model=mode if method != "literal" else "none",
        bge=bool(METHODS[method] and METHODS[method][1]) and ready("bge"),
        arch=platform.machine(),
        python=platform.python_version(),
        code=fingerprint(),
        sha256=hashlib.sha256(json.dumps(ds, ensure_ascii=False).encode()).hexdigest(),
        metrics=metrics(rows),
        rows=rows,
    )
    print(name, method, json.dumps(result["metrics"], ensure_ascii=False), flush=True)
    destination.mkdir(exist_ok=True, parents=True)
    (destination / f"{name}-{method}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    )
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["rules", "qwen", "remote"], default="qwen")
    p.add_argument("--methods", nargs="+", choices=METHODS, default=["literal", "rag", "agent"])
    p.add_argument("--set", nargs="+", choices=SETS, default=["dev", "transfer", "holdout"])
    p.add_argument("--out", type=Path, default=ROOT / ".runs")
    p.add_argument("--quiet", action="store_true")
    a = p.parse_args()
    execute = partial(run, mode=a.mode, destination=a.out, quiet=a.quiet)
    for name in a.set:
        for method in a.methods:
            execute(name, method)
