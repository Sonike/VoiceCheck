"""First-round retrieval recall without any model call: python -m bench.recall

一句口播的任意一组完整证据全部出现在前 6 段，才算召回。
"""

from voicecheck.config import ready
from voicecheck.retrieval import Index

from .report import TITLES
from .run import cases, options


def main(names=("cfever-test", "bulletin-test", "lookup-test"), limit=6):
    if not ready("bge"):
        raise SystemExit("缺少向量模型，请先运行 python tools/models.py bge")
    print("| 数据集 | 可判定句数 | 仅 BM25 | 仅向量 | 融合 |\n|---|---:|---:|---:|---:|")
    for name in names:
        total, found = 0, [0, 0, 0]
        for _, docs, items in cases(name):
            idx = Index(docs)
            lexical = Index(docs, dense=False)
            for text, _, gold in items:
                if not gold:
                    continue
                total += 1
                rounds = (
                    lexical.search(text, limit),
                    idx.search(text, limit, lexical=False),
                    idx.search(text, limit),
                )
                for n, hits in enumerate(rounds):
                    found[n] += any(set(g) <= set(hits) for g in options(gold))
        print(f"| {TITLES[name]} | {total} | {found[0]} | {found[1]} | {found[2]} |", flush=True)


if __name__ == "__main__":
    main()
