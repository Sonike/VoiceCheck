import numpy as np

from voicecheck import retrieval


def docs(*quotes):
    return [dict(doc=0, page=1, quote=q) for q in quotes]


def test_codes_and_miss():
    idx = retrieval.Index(docs("AB-003 rated", "AB-0039 rated", "AB-003x"), dense=False)
    assert idx.lookup_codes("find AB-003 rated") == [1]
    assert idx.search("无关内容") == []


def test_page_relevance():
    idx = retrieval.Index(docs(*(["常规"] * 14 + ["罕见指标"])), dense=False)
    assert {1, 2, 15} <= set(idx.page(1, "罕见指标")) and len(idx.page(1, "罕见指标")) == 10


def test_dense_only(monkeypatch):
    monkeypatch.setattr(retrieval, "ready", lambda _: True)
    monkeypatch.setattr(retrieval, "encode", lambda x: np.array([[1], [2]])[: len(x)])
    idx = retrieval.Index(docs("苹果", "香蕉"))
    assert idx.search("苹果", lexical=False) == [2, 1]
