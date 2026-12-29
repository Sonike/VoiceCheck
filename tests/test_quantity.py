import random
from fractions import Fraction

import pytest

from bench.bulletin import spoken
from voicecheck.quantity import canonical, chinese, clocks, mask_clocks, parse, plain, show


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


@pytest.mark.parametrize(
    "text, expected",
    [
        ("第一班是早上七点半发船。", ["07:30"]),
        ("开船时间定在上午07:50。", ["07:50"]),
        ("晚上7点25分起直播，每晚九点一刻重播", ["19:25", "21:15"]),
        ("上午9时30分开幕，20时闭幕", ["09:30", "20:00"]),
        ("夜里两点收工，晚上十二点关门，中午一点开饭", ["02:00", "00:00", "13:00"]),
        ("七点二十出发", ["7:20"]),  # 没说早晚，保留不确定
        ("18:58-20:00 播映", ["18:58", "20:00"]),
        ("于04时49分结束", ["04:49"]),
    ],
)
def test_clock_times(text, expected):
    assert [c.render() for c in clocks(text)] == expected
    assert len(mask_clocks(text)) == len(text)


@pytest.mark.parametrize(
    "text",
    ["有三点建议", "评分八点五分", "平均八点五", "比分21:15", "《以西结书》18:20经文"]
    + [
        "成绩是 2:19:50",
        "比例 1:50",
        "以 21:15 获胜",
        "七点五十万",
        "三点二十四亿",
        "下跌20点",
        "小时候",
        "第三点半",
    ],
)
def test_text_that_only_looks_like_a_clock(text):
    assert clocks(text) == []


def test_unmarked_hours_match_either_half_of_the_day():
    (plain_half,), (morning,), (evening,) = map(clocks, ("七点半开始", "早上七点半", "19:30 开始"))
    assert plain_half.same(morning) and plain_half.same(evening)
    assert not morning.same(evening)


def test_every_minute_of_the_day_reads_the_same_in_every_style():
    def period(hour):
        for limit, name in ((5, "凌晨"), (11, "上午"), (13, "中午"), (18, "下午"), (24, "晚上")):
            if hour < limit:
                return name

    for now in range(1440):
        hour, minute = divmod(now, 60)
        half = hour if hour < 13 else hour - 12
        tail = f"零{'零一二三四五六七八九'[minute]}分" if 0 < minute < 10 else ""
        tail = tail or (f"{spoken(str(minute))}分" if minute else "整")
        styles = [
            f"{hour:02d}:{minute:02d}",
            f"{period(hour)}{half}:{minute:02d}",
            f"{period(hour)}{half:02d}:{minute:02d}",
            f"{period(hour)}{half}时{minute}分",
            f"{period(hour)}{spoken(str(half))}点{tail}",
        ]
        for text in styles:
            (clock,) = clocks(text + "开始")
            # 单写 10:00 可能是上午也可能是晚上，07:00 和 19:00 不会有歧义。
            sure = text[0] not in "0123456789" or not 10 <= hour <= 12
            assert (clock.minutes, clock.certain) == (now, sure), text


@pytest.mark.parametrize(
    "text", ["不到七点半就开了", "过了七点半才开", "早于七点半开", "最晚七点半到"]
)
def test_bounded_clock_times_are_not_exact(text):
    assert [c.loose for c in clocks(text)] == [True]
