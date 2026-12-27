from types import SimpleNamespace

from voicecheck import inference, media
from voicecheck.inputs import parse_script


def test_word_times():
    words = [dict(start=1, end=2, word="白云"), dict(start=3, end=5, word="蓝天")]
    rows = parse_script("白云。蓝天。")[1]
    media.align(rows, [dict(start=1, end=5, text="白云蓝天", words=words)])
    assert [(r["start"], r["end"], r["speech"]) for r in rows] == [(1, 2, "白云"), (3, 5, "蓝天")]


def test_legacy_timing():
    rows = parse_script("白云。蓝天。")[1]
    media.align(rows, [dict(start=1, end=5, text="白云蓝天")])
    assert 1 == rows[0]["start"] < rows[0]["end"] <= rows[1]["start"] < rows[1]["end"] == 5


def test_transcribe_words(monkeypatch):
    from voicecheck.config import ROOT

    word = SimpleNamespace(start=0, end=1, word="白云")
    seg = SimpleNamespace(start=0, end=1, text="白云", words=[word])
    model = SimpleNamespace(transcribe=lambda *a, **k: ([seg], SimpleNamespace(duration=1)))
    monkeypatch.setattr(inference, "speech_model", lambda: model)
    assert inference.transcribe(ROOT / "examples/lab/sample.mp4")[0]["words"] == [vars(word)]


def test_quantity_alerts(tmp_path, monkeypatch):
    frame = tmp_path / "one.jpg"
    frame.touch()
    row = dict(start=0, end=1, text="百分之九十二，负三秒", speech="92%，-3000 ms")
    monkeypatch.setattr(media, "read_slide", lambda _: "92%，3000 ms")
    alerts = media.channel_check(row, None, frame, 2)["alerts"]
    assert len(alerts) == 1 and "负三秒" in alerts[0] and "3000 ms" in alerts[0]
    row.update(speech="百分之九十，负三秒")
    assert "百分之九十二" in media.channel_check(row, None, frame, 2)["alerts"][-1]


def test_zero_duration_word():
    words = [
        dict(start=1, end=2, word="白云"),
        dict(start=2, end=2, word="。"),
        dict(start=3, end=5, word="蓝天"),
    ]
    rows = parse_script("白云。蓝天。")[1]
    media.align(rows, [dict(start=1, end=5, text="白云。蓝天", words=words)])
    assert rows[0]["end"] == 2 and rows[1]["start"] == 3
