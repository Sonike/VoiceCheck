import json

import pytest

from bench.run import cases, metrics
from voicecheck.agent import NA, NO, YES, Auditor, validate
from voicecheck.checks import number_notes
from voicecheck.config import ROOT
from voicecheck.inputs import check_video, extract, parse_script, revised, srt
from voicecheck.media import align, quantities
from voicecheck.retrieval import Index


def idx(*lines):
    return Index(
        [{"doc": 0, "source": "test", "page": i // 2 + 1, "quote": t} for i, t in enumerate(lines)],
        dense=False,
    )


def test_scope():
    docs = idx(
        "平日 A 组室内送达率为 40%。",
        "平日 B 组室内送达率为 60%。",
        "平日 B 组室外送达率为 90%。",
    )
    a = Auditor(docs, "rules")
    pred = a.run("室内 B 组送达率比 A 组高 20%。")
    assert pred["label"] == NO and "50%" in pred["reason"]
    assert [e["key"] for e in pred["evidence"]] == [1, 2]
    for q in [
        "室内 B 组送达率比 A 组高 20 个百分点。",
        "室内 B 组送达率比 A 组提升了 50%。",
    ]:
        assert a.run(q)["label"] == YES
    assert a.run("室内 B 组送达率比 A 组低 20 个百分点。")["label"] == NO


def test_denominator():
    docs = idx("A 组送达率 0%。", "B 组送达率 60%。")
    assert Auditor(docs, "rules").run("B 组送达率比 A 组提高了 60%。")["label"] == NA


def test_calculation():
    d = idx("操作耗时 260 毫秒。")
    assert "0.26 秒" in number_notes("0.26秒", [1], d.docs)[0]


@pytest.mark.parametrize("ids", [[], ["1"], [True], [2], [-1], None])
def test_forbid_unknown_quote(ids):
    with pytest.raises(ValueError):
        validate(dict(label=NO, ids=ids, reason="复核"), [1])


def test_graph_tools():
    docs = idx("小林收到明信片。", *[f"书架共 {i} 层。" for i in range(10)], "暗号是清晨。")
    # A controlled model exercises policy decisions; no model calls in ordinary unit tests.
    script = [
        {"action": "search", "query": "清晨 暗号"},
        {"action": "page", "id": 12},
        {"action": "finish", "ids": [12], "reason": "识别暗号", "label": YES},
    ]

    def call(messages, mode):
        return json.dumps(script.pop(0)), 1, 2

    out = Auditor(docs, "qwen", call=call).run("谁寄了明信片？")
    assert [t["tool"] for t in out["trace"]][1:3] == ["补充检索", "回读原页"]
    assert (
        out["calls"] == 3
        and out["tokens_out"] == 6
        and out["evidence"][0]["quote"] == "暗号是清晨。"
    )


def test_retry_stops():
    a = Auditor(
        idx("太阳从东边升起。"),
        "qwen",
        call=lambda m, mode: ('{"label":"支持","ids":[999],"reason":"x"}', 1, 1),
    )
    out = a.run("几点日出？")
    assert out["calls"] == 3 and out["label"] == NA and out["invalid"] and not out["evidence"]


def test_parsing():
    raw = "WEBVTT\n\n00:03.050 --> 00:07.200\n<em>早上好。</em>\n欢迎。\n"
    orig, r = parse_script(raw)
    assert r[0]["text"] == "早上好。 欢迎。" and r[0]["start"] == 3.05
    assert revised(orig, r) == orig
    r[0].update(decision="accepted", revision="下午好。")
    assert revised(orig, r) == raw.split("<em>")[0] + "下午好。\n"
    assert "00:00:03,050" in srt(r)


def test_script_formats():
    raw = '# 标题\n\n- **[VO_010]** "第一句。"\n- **[VO_011]** "第二句？"\n'
    orig, r = parse_script(raw)
    assert r[1]["id"] == "VO_011"
    for x in r:
        x.update(decision="accepted", revision="新的句子。")
    assert revised(orig, r) == raw.replace("第一句。", "新的句子。").replace(
        "第二句？", "新的句子。"
    )
    assert len(parse_script("夏天。秋天！\n冬天？")[1]) == 3
    with pytest.raises(ValueError):
        parse_script(raw.replace("011", "010"))
    with pytest.raises(ValueError):
        parse_script("00:04.100 --> 00:03.000\nabc")


def test_pdf_lab():
    base = ROOT / "examples/lab"
    docs = extract(base / "source.pdf", "lab")
    assert any(d["page"] == 2 and "92%" in d["quote"] for d in docs)
    assert len(extract(base / "raws/data.json", "data")) == 30


def test_align():
    rows = parse_script("白云朵朵。\n毫无交集。")[1]
    align(rows, [dict(start=1, end=2, text="白云朵朵")])
    assert rows[0]["start"] == 1 and rows[1]["start"] is None
    assert quantities("延迟 60 ms，送达率 65％") == {"60毫秒", "65%"}


def test_metrics_and_manifest():
    for split, total in [("dev", 15), ("transfer", 18), ("holdout", 18)]:
        assert sum(len(questions) for _, _, questions in cases(split)) == total
    for file in (ROOT / "bench/results").glob("*.json"):
        r = json.loads(file.read_text())
        assert metrics(r["rows"]) == r["metrics"]


def test_media_and_originals():
    import shutil

    b = ROOT / "examples/lab"
    if shutil.which("ffprobe"):
        seconds, audio = check_video(b / "sample.mp4")
        assert seconds > 26 and audio
    if (b / "review.json").exists():
        cache = json.loads((b / "review.json").read_text())
        assert len(cache["items"]) == 6 and cache["original"] == (b / "sample.srt").read_text()
        for row in cache["items"]:
            for e in row["evidence"]:
                assert cache["docs"][e["key"] - 1]["quote"] == e["quote"]


def test_release_rows_and_citations():
    import hashlib

    for name in ["dev", "transfer", "holdout"]:
        data = list(cases(name))
        expected = hashlib.sha256(json.dumps(data, ensure_ascii=False).encode()).hexdigest()
        prompts = [(t, s, y, g, d) for t, d, qs in data for s, y, g in qs]
        for method in ["literal", "direct", "agent"]:
            record = json.loads((ROOT / f"bench/results/{name}-{method}.json").read_text())
            assert record["sha256"] == expected
            assert (record["method"], record["dataset"]) == (method, name)
            for (title, question, truth, gold, docs), r in zip(
                prompts, record["rows"], strict=True
            ):
                assert (r["report"], r["text"], r["truth"], r["gold"]) == (
                    title,
                    question,
                    truth,
                    gold,
                )
                for e in r["evidence"]:
                    k = e["key"]
                    assert 1 <= k <= len(docs)
                    assert dict(docs[k - 1], key=k) == e


def test_context_hints():
    from voicecheck.agent import cross_reference

    docs = idx("规格详见附件。", "型号为 ZT-300。", "ZT-300 重5千克。", "其他说明。").docs
    assert "page" in cross_reference([1], docs, 2)
    assert "ZT-300" in cross_reference([1, 2], docs, 1)
    assert not cross_reference([1, 2], docs, 0)
    assert not cross_reference([1, 2, 3], docs, 1)


def test_identifier_disambiguation():
    d = idx("系统型号 AB-003。", "工作站 AB-0030 采用外接电源。", "Ab-003 的额定功率是 5W。")
    assert d.lookup_codes("AB-003 额定功率") == [1, 3]
    assert d.lookup_codes("AB-0030") == [2]
    assert not d.lookup_codes("新设备功耗")
