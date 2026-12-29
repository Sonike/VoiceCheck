import json

import pytest

from bench.bulletin import documents
from bench.report import paired, stages
from bench.run import cases, interval, metrics, options, proved
from voicecheck.config import ROOT
from voicecheck.quantity import parse


def row(truth, label, gold=(), cited=(), **extra):
    evidence = [dict(key=k) for k in cited]
    return dict(
        text=str(gold), truth=truth, label=label, gold=gold, evidence=evidence, ms=1, **extra
    )


def test_any_complete_evidence_set_counts():
    gold = [[1, 2], [5]]
    assert proved(row("支持", "支持", gold, [5]))
    assert proved(row("支持", "支持", gold, [1, 2, 3]))
    assert not proved(row("支持", "支持", gold, [1]))
    assert not proved(row("支持", "矛盾", gold, [5]))
    assert proved(row("证据不足", "证据不足", []))
    assert options([1, 2]) == [[1, 2]] and options([]) == []


def test_metrics_count_the_costly_mistake():
    m = metrics(
        [row("矛盾", "支持", [1], [1]), row("证据不足", "支持"), row("支持", "支持", [1], [1])]
    )
    assert (m["correct"], m["false_support"], m["proved"]) == (1, 2, 1)
    assert m["ci95"][0] < 1 / 3 < m["ci95"][1]


def test_interval_stays_inside_bounds():
    assert interval(18, 18)[1] == 1.0 and interval(18, 18)[0] < 0.85
    assert interval(0, 18)[0] == 0.0


def test_mcnemar():
    good, bad = row("支持", "支持"), row("支持", "矛盾")
    a = dict(rows=[good] * 8 + [bad] + [good] * 5)
    b = dict(rows=[bad] * 8 + [good] + [good] * 5)
    wins, losses, p = paired(a, b)
    assert (wins, losses) == (8, 1) and p == pytest.approx(0.0390625)
    assert paired(a, a)[2] == 1


def test_stage_breakdown():
    steps = [dict(name="模型判定", label="矛盾"), dict(name="独立核算", label="支持")]
    data = dict(rows=[row("支持", "支持", stages=steps), row("矛盾", "支持", stages=steps)])
    assert [line[2:] for line in stages(data)][1:3] == [(0, 0, 1), (1, 1, 1)]


@pytest.mark.parametrize("name, size", [("cfever-calib", 20), ("cfever-test", 60)])
def test_external_set_is_balanced_and_grounded(name, size):
    labels = []
    for _, docs, items in cases(name):
        assert len({d["doc"] for d in docs}) <= 5
        for _, label, gold in items:
            labels.append(label)
            assert bool(gold) == (label != "证据不足")
            assert all(1 <= k <= len(docs) for option in gold for k in option)
    assert {labels.count(x) for x in set(labels)} == {size} and len(set(labels)) == 3


def test_external_splits_do_not_share_claims():
    ids = [{t for t, *_ in cases(n)} for n in ("cfever-calib", "cfever-test")]
    assert not ids[0] & ids[1]


def test_bulletin_gold_passages_contain_the_fact():
    docs = documents()
    names = {}
    for split in ("calib", "test"):
        items = json.loads((ROOT / f"bench/bulletin-{split}.json").read_text())
        for case in items:
            for k in case["gold"]:
                assert docs[k - 1]["source"][:4] == case["text"][:4]
                assert any(q.kind not in ("年份", "日期") for q in parse(docs[k - 1]["quote"]))
        names[split] = {k for case in items for k in case["gold"]}
    assert not names["calib"] & names["test"]


def test_clock_cases_cite_existing_passages():
    for item in json.loads((ROOT / "bench/clock.json").read_text()):
        size = sum(map(len, item["pages"]))
        for text, label, gold in item["cases"]:
            assert label in ("支持", "矛盾", "证据不足"), text
            assert bool(gold) == (label != "证据不足") and all(1 <= g <= size for g in gold), text
