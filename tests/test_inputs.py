import pytest

from voicecheck.inputs import parse_script


def test_math_and_tags():
    sentence = "当 x < 5 且 y > 3 时报警"
    assert parse_script(sentence)[1][0]["text"] == sentence
    raw = f"00:01.000 --> 00:03.000\n<v 张><c.red><i>{sentence}</i></c><00:02.000></v>"
    assert parse_script(raw)[1][0]["text"] == sentence


@pytest.mark.parametrize(
    "bad",
    [
        "bad --> 00:03.000",
        "00:61.000 --> 02:00.000",
        "00:01.000 --> 00:00.000",
        "00:02.000 -> 00:03.000",
        "00:01.000 --> 00:02.000x",
    ],
)
def test_partial_cue(bad):
    with pytest.raises(ValueError, match="第 6 行"):
        parse_script(f"1\n00:00.000 --> 00:01.000\n甲\n\n2\n{bad}\n乙")


def test_empty_cue():
    from voicecheck.inputs import parse_with_warnings

    raw = "00:00.000 --> 00:01.000\n甲\n\n00:02.000 --> 00:03.000\n\n00:04.000 --> 00:05.000\n乙\n"
    _, rows, warnings = parse_with_warnings(raw)
    assert [r["text"] for r in rows] == ["甲", "乙"]
    assert len(warnings) == 1 and "第 4 行" in warnings[0]


def test_empty_vo_warning():
    from voicecheck.inputs import parse_with_warnings

    _, rows, warnings = parse_with_warnings("[VO_001] 正文\n[VO_002]   \n[VO_003] <i></i>")
    assert len(rows) == 1 and len(warnings) == 2


def test_timing_as_identifier():
    with pytest.raises(ValueError, match="第 1 行"):
        parse_script("00:01.000 -> 00:02.000\n00:02.000 --> 00:03.000\n乙")
