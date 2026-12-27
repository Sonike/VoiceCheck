"""Summarise saved results as Markdown: python -m bench.report [--dir bench/results]

只读取已保存的逐题结果，不调用模型。文档里的表格都由这里生成，方便任何人复算。
"""

import argparse
import json
from math import comb
from pathlib import Path

from voicecheck.config import ROOT

from .run import METHODS, SETS, metrics, proved

TITLES = {
    "cfever-test": "CFEVER 第三方标注",
    "bulletin-test": "国家统计局公报",
    "lookup-test": "两跳查找",
    "lookup-calib": "两跳查找校准",
    "holdout": "内部短文 · 原留出",
    "transfer": "内部短文 · 迭代",
    "dev": "内部短文 · 开发",
    "cfever-calib": "CFEVER 校准",
    "bulletin-calib": "公报校准",
}
NAMES = {
    "literal": "逐字匹配",
    "direct": "全文单次判断",
    "rag": "单次 RAG",
    "rag-recheck": "RAG + 复核",
    "agent": "**完整方案**",
    "agent-rules": "去掉程序核算",
    "agent-recheck": "去掉独立复核",
    "agent-tools": "去掉补查工具",
    "agent-dense": "去掉向量检索",
}


def load(folder):
    found = {}
    for path in Path(folder).glob("*.json"):
        data = json.loads(path.read_text())
        if isinstance(data, dict) and "metrics" in data:  # skip the claims stored alongside
            found[data["dataset"], data["method"]] = data
    return found


def paired(a, b, good=lambda r: r["truth"] == r["label"]):
    """Exact two-sided McNemar test on the same claims: (only a right, only b right, p)."""
    assert [r["text"] for r in a["rows"]] == [r["text"] for r in b["rows"]]
    wins = sum(good(x) and not good(y) for x, y in zip(a["rows"], b["rows"]))
    losses = sum(good(y) and not good(x) for x, y in zip(a["rows"], b["rows"]))
    n = wins + losses
    tail = sum(comb(n, k) for k in range(min(wins, losses) + 1)) / 2**n if n else 1
    return wins, losses, min(1.0, 2 * tail)


def stages(data):
    """Accuracy if the system had stopped after each stage, and what each stage changed."""
    names = ["程序核算", "模型判定", "独立核算", "引证否决"]
    state = [None] * len(data["rows"])
    lines = []
    for name in names:
        fixed = broken = seen = 0
        for i, row in enumerate(data["rows"]):
            step = next((s for s in reversed(row["stages"]) if s["name"] == name), None)
            if not step:
                continue
            seen += 1
            before, after = state[i], step["label"]
            if before is not None:
                fixed += before != row["truth"] == after
                broken += before == row["truth"] != after
            state[i] = after
        right = sum(s == r["truth"] for s, r in zip(state, data["rows"]))
        lines.append((name, seen, fixed, broken, right))
    return lines


def cell(m):
    low, high = m["ci95"]
    return f"{m['correct']}/{m['total']}（{m['correct'] / m['total']:.1%}，{low:.0%}–{high:.0%}）"


def main(folder):
    found = load(folder)
    for name in SETS[::-1]:
        group = {m: found[name, m] for m in METHODS if (name, m) in found}
        if not group:
            continue
        print(f"\n### {TITLES[name]}（{next(iter(group.values()))['metrics']['total']} 句）\n")
        print(
            "| 方案 | 判对（95% 区间） | Macro-F1 | 判对且引文完整 | 错句判为有依据 | 模型调用 | 每句中位 / P95 |"
        )
        print("|---|---:|---:|---:|---:|---:|---:|")
        for method, data in group.items():
            m = metrics(data["rows"])
            assert m == data["metrics"], (name, method)
            slow = (
                f"{m['median_ms'] / 1000:.1f} / {m['p95_ms'] / 1000:.1f} s" if m["calls"] else "—"
            )
            print(
                f"| {NAMES[method]} | {cell(m)} | {m['macro_f1']:.3f} | {m['proved']}/{m['total']} "
                f"| {m['false_support']} | {m['calls']} | {slow} |"
            )
        full = group.get("agent")
        if not full:
            continue
        print("\n配对比较（同一批句子，McNemar 精确检验）：\n")
        for method, data in group.items():
            if method in ("agent", "literal"):
                continue
            wins, losses, p = paired(full, data)
            w2, l2, p2 = paired(full, data, proved)
            print(
                f"- 完整方案对{NAMES[method]}：判对 +{wins} / −{losses}，p = {p:.3g}；"
                f"含引文 +{w2} / −{l2}，p = {p2:.3g}"
            )
        print("\n| 阶段 | 经过句数 | 改对 | 改错 | 到此为止判对 |\n|---|---:|---:|---:|---:|")
        for stage, seen, fixed, broken, right in stages(full):
            print(f"| {stage} | {seen} | {fixed} | {broken} | {right} |")
        if "recall" in full["metrics"]:
            hit, total = full["metrics"]["recall"]
            print(f"\n首轮检索召回完整证据 {hit}/{total}。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, default=ROOT / "bench/results")
    main(parser.parse_args().dir)
