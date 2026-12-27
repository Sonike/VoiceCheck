import random
from fractions import Fraction

import pytest

from bench.bulletin import spoken
from voicecheck.quantity import canonical, chinese, parse, plain, show


def read(text):
    return [(show(q.value / q.factor), q.unit, q.bound) for q in parse(text)]


@pytest.mark.parametrize(
    "text, value, unit",
    [
        ("一千二百份", "1200", "份"),
        ("两百四十辆", "240", "辆"),
        ("百分之八点五", "8.5", "%"),
        ("九成六", "96", "%"),
        ("三分之二", "66.6667", "%"),
        ("十二个百分点", "12", "个百分点"),
        ("一个半小时", "1.5", "个小时"),
        ("两天半", "2.5", "天"),
        ("1.2 亿元", "120000000", "元"),
        ("二万一千三百九十七亿元", "2139700000000", "元"),
        ("八千四百七十三万千瓦", "84730000", "千瓦"),
        ("零下五度", "-5", "度"),
        ("-250 毫秒", "-250", "毫秒"),
        ("1,234 人", "1234", "人"),
    ],
)
def test_reads(text, value, unit):
    assert read(text) == [(value, unit, "")]


def test_numerals_round_trip():
    # `spoken` was written separately for the benchmark, so the two check each other.
    rng = random.Random(7)
    for _ in range(4000):
        text = str(rng.randrange(10 ** rng.randint(1, 12)))
        if rng.random() < 0.3:
            text += "." + "".join(rng.choice("0123456789") for _ in range(rng.randint(1, 3)))
        assert chinese(spoken(text)) == Fraction(text), text


def test_equal_across_notation():
    assert parse("一个半小时")[0].value == parse("90 分钟")[0].value
    assert parse("12000 万元")[0].value == parse("1.2 亿元")[0].value
    assert parse("1小时30分")[0].value == parse("5400 秒")[0].value
    assert canonical("送达率百分之九十二") == canonical("送达率 92%")


def test_case_changes_magnitude():
    mega, milli = parse("1MW")[0], parse("1mW")[0]
    assert mega.value == milli.value * 10**9
    assert not parse("5 Mb")[0].same_kind(parse("5 MB")[0])
    assert plain("功率为1MW。") != plain("功率为1mW。")
    assert plain("第 1 2 组") != plain("第 12 组")


@pytest.mark.parametrize(
    "text, bound",
    [
        ("约 30 人", "约"),
        ("三百多人", "约"),
        ("超过三百人", "≥"),
        ("不到 5 天", "≤"),
        ("一半以上", "≥"),
    ],
)
def test_bounds(text, bound):
    assert parse(text)[0].bound == bound


def test_ranges_are_not_exact():
    assert {q.bound for q in parse("3 到 5 天")} == {"区间"}
    assert {q.bound for q in parse("20-30%")} == {"区间"}
    assert [q.bound for q in parse("从 80% 到 92%")] == ["", ""]


@pytest.mark.parametrize(
    "text",
    ["型号 KX-203", "4K 视频", "第三次", "三四", "一成不变", "统一", "万一", "3号楼", "几十台"],
)
def test_not_quantities(text):
    assert parse(text) == []


def test_offsets_point_into_the_original():
    text = "　室内 Ｂ 组送达率为 ９２％，延迟 95ms。"
    assert [text[q.start : q.end] for q in parse(text)] == ["９２％", "95ms"]
