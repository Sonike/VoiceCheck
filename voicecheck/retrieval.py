"""BM25 + BGE Chinese embeddings with weighted reciprocal-rank fusion."""

import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache

import numpy as np

from .config import MODELS, ready


def normalize(t):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", t).lower())


def identifiers(text):
    """Catalogue codes such as KX-203, independent of case and full-width forms."""
    pattern = r"(?<![a-z0-9])[a-z]{1,10}-\d{2,8}(?![a-z0-9])"
    return re.findall(pattern, unicodedata.normalize("NFKC", text).lower())


def tokens(text):
    chunks = re.findall(
        r"[\u3400-\u9fff]+|[a-z]+|\d+(?:\.\d+)?%?", unicodedata.normalize("NFKC", text).lower()
    )
    return [
        term
        for x in chunks
        for term in (
            [x] if len(x) < 3 or x.isascii() else [x[k : k + 2] for k in range(len(x) - 1)]
        )
    ]


@lru_cache(maxsize=1)
def encoder():
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tok = Tokenizer.from_file(str(MODELS / "bge/tokenizer.json"))
    tok.enable_truncation(max_length=384)
    tok.enable_padding(pad_id=0, pad_token="[PAD]")
    options = ort.SessionOptions()
    options.intra_op_num_threads = 3
    model = ort.InferenceSession(
        str(MODELS / "bge/model_quantized.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )
    return tok, model


def encode(strings):
    tok, model = encoder()

    def batch(texts):
        items = tok.encode_batch(texts)
        ids = np.array([i.ids for i in items], dtype=np.int64)
        feed = {
            "input_ids": ids,
            "attention_mask": np.array([i.attention_mask for i in items], dtype=np.int64),
            "token_type_ids": np.zeros_like(ids),
        }
        out = model.run(None, {arg.name: feed[arg.name] for arg in model.get_inputs()})[0]
        if out.ndim == 3:
            out = out[:, 0, :]
        return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)

    return np.vstack([batch(strings[i : i + 16]) for i in range(0, len(strings), 16)])


class Index:
    def __init__(self, docs, dense=True):
        self.docs = [dict(d, key=i + 1) for i, d in enumerate(docs)]
        self.bags = [Counter(tokens(d["quote"])) for d in docs]
        df = Counter(t for bag in self.bags for t in bag)
        self.idf = {t: math.log((len(docs) + 1) / (n + 0.5)) for t, n in df.items()}
        avg = max(1, sum(b.total() for b in self.bags) / len(docs))
        self.k = [1.2 * (0.25 + 0.75 * bag.total() / avg) for bag in self.bags]
        self.vec = encode([d["quote"] for d in docs]) if dense and ready("bge") else None

    def _bm25(self, q):
        query = set(tokens(q))
        return np.array(
            [
                sum(
                    self.idf[t] * bag[t] * 2.2 / (bag[t] + k)
                    for t in sorted(query.intersection(bag))
                )
                for bag, k in zip(self.bags, self.k)
            ]
        )

    def search(self, q, limit=6, lexical=True):
        def rr(scores):
            return 1 / (8 + np.argsort(np.argsort(-scores, kind="stable"), kind="stable"))

        score = np.zeros(len(self.docs))
        if lexical:
            bm = self._bm25(q)
            score = rr(bm) * (bm > 0)
        if self.vec is not None:
            score = score + 0.95 * rr(self.vec @ encode([q])[0])
        return [int(i + 1) for i in np.argsort(-score, kind="stable")[:limit] if score[i] > 0]

    def page(self, ref, q):
        doc = self.docs[ref - 1]
        candidates = [
            d["key"] for d in self.docs if (d["doc"], d["page"]) == (doc["doc"], doc["page"])
        ]
        near = sorted(candidates, key=lambda n: abs(n - ref))
        if len(near) <= 10:
            return near
        scores = self._bm25(q)
        return near[:5] + sorted(near[5:], key=lambda n: -scores[n - 1])[:5]

    def lookup_codes(self, q, limit=10):
        """An exact identifier takes priority over similar catalog entries."""
        codes = set(identifiers(q))
        if not codes:
            return []
        return [d["key"] for d in self.docs if codes.intersection(identifiers(d["quote"]))][:limit]
