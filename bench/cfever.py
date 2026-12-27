"""Build the external benchmark from CFEVER (AAAI-24), a human-annotated Chinese dataset.

口播、标签和证据句都来自第三方标注，本项目只做抽样、繁转简和格式转换：

    uv run --with opencc-python-reimplemented python -m bench.cfever --cache /path/to/cache

需要下载约 1 GB 的维基句库。生成的 calib / test 子集随仓库提供，平时无需重跑。

每条样句配 5 个维基页面，对应产品最多 5 份资料的设定。可判定的样句放入一组完整证据所在页面，
其余位置和“证据不足”样句都用官方基线的 BM25 候选页补齐，因此页数不会泄露标签。
"""

import argparse
import hashlib
import json
import random
import re
import subprocess
from pathlib import Path

from voicecheck.config import ROOT

DATA = "https://raw.githubusercontent.com/IKMLab/CFEVER-data/main/data/dev.jsonl"
PAGES = (
    "https://raw.githubusercontent.com/IKMLab/CFEVER-baselines/main"
    "/simple_baseline/data/bm25_test/dev_doc10.jsonl"
)
REVISION = "1f8fa4bd290832d7ad3109f49e347eb5dc77b7ad"
WIKI = f"https://huggingface.co/datasets/IKMLab-team/cfever/resolve/{REVISION}/wiki-%03d.jsonl"
LABELS = {"supports": "支持", "refutes": "矛盾", "NOT ENOUGH INFO": "证据不足"}
# claims per label. 第一轮测试集看过结果之后又改过代码，因此退役并换成新的抽样。
SPLITS = {"calib": 20, "round-1/cfever-test": 60, "test": 60}
SOURCES = 5
SEED = 20261226


def fetch(url, path):
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(".part")
        subprocess.run(["curl", "-fsSL", "--retry", "5", "-o", part, url], check=True)
        part.rename(path)
    return path


def rows(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def smallest(claim):
    """The annotated evidence set that needs the fewest sentences."""
    return min(claim["evidence"], key=len)


def main(cache: Path, out: Path):
    from opencc import OpenCC

    simplify = OpenCC("t2s").convert
    candidates = {r["id"]: r["predicted_pages"] for r in rows(fetch(PAGES, cache / "pages.jsonl"))}
    claims = rows(fetch(DATA, cache / "dev.jsonl"))

    rng = random.Random(SEED)
    chosen = {name: [] for name in SPLITS}
    for label in LABELS:
        pool = [c for c in claims if c["label"] == label and len(candidates[c["id"]]) >= SOURCES]
        if label != "NOT ENOUGH INFO":
            pool = [c for c in pool if len(smallest(c)) <= 3]
        pool.sort(key=lambda c: c["id"])
        rng.shuffle(pool)
        for name, size in SPLITS.items():
            chosen[name] += [pool.pop() for _ in range(size)]

    def pages(claim):
        gold = [] if claim["label"] == "NOT ENOUGH INFO" else [e[2] for e in smallest(claim)]
        return list(dict.fromkeys(gold + candidates[claim["id"]]))[:SOURCES]

    wanted = {p for group in chosen.values() for c in group for p in pages(c)}
    wiki = {}
    for n in range(1, 25):
        with fetch(WIKI % n, cache / f"wiki/wiki-{n:03d}.jsonl").open(encoding="utf-8") as f:
            for line in f:
                page = json.loads(line)
                if page["id"] in wanted:
                    wiki[page["id"]] = page["lines"]

    def clean(text):
        text = re.sub(r"\s+", " ", simplify(text)).strip()
        return re.sub(r"(?<![A-Za-z0-9]) | (?![A-Za-z0-9])", "", text)

    for name, group in chosen.items():
        rng.shuffle(group)
        cases = []
        for claim in group:
            names = [p for p in pages(claim) if p in wiki]
            rng.shuffle(names)
            docs, key = [], {}
            for doc, page in enumerate(names):
                for line in wiki[page].split("\n"):
                    number, _, rest = line.partition("\t")
                    quote = clean(rest.split("\t")[0])
                    if number.isdigit() and quote:
                        title = clean(page.replace("_", " "))
                        docs.append(dict(source=title, doc=doc, page=1, quote=quote))
                        key[page, int(number)] = len(docs)
            sets = [
                sorted({key[e[2], e[3]] for e in option})
                for option in (claim["evidence"] if claim["label"] != "NOT ENOUGH INFO" else [])
                if all((e[2], e[3]) in key for e in option)
            ]
            if claim["label"] != "NOT ENOUGH INFO" and not sets:
                raise SystemExit(f"evidence missing for claim {claim['id']}")
            cases.append(
                dict(
                    id=claim["id"],
                    text=clean(claim["claim"]),
                    label=LABELS[claim["label"]],
                    gold=sorted(sets, key=len),
                    docs=docs,
                )
            )
        path = out / (f"archive/{name}.json" if "/" in name else f"cfever-{name}.json")
        body = json.dumps(cases, ensure_ascii=False, separators=(",", ":"))
        path.write_text(body + "\n", encoding="utf-8")
        size = sorted(len(c["docs"]) for c in cases)
        print(
            path.name,
            len(cases),
            "claims, passages per claim",
            size[0],
            size[len(size) // 2],
            size[-1],
        )
        print("sha256", hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / ".cache/cfever")
    parser.add_argument("--out", type=Path, default=ROOT / "bench")
    options = parser.parse_args()
    main(options.cache, options.out)
