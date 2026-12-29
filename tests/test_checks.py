import json

import pytest

from bench.bulletin import documents
from voicecheck.agent import NA, NO, YES, Auditor
from voicecheck.checks import link_notes, number_notes, review, settle
from voicecheck.config import ROOT
from voicecheck.retrieval import Index


def index(*lines, source="test"):
    return Index([dict(doc=0, source=source, page=1, quote=q) for q in lines], dense=False)


def verdict(lines, claim, source="test"):
    idx = index(*lines, source=source)
    found = settle(claim, list(range(1, len(lines) + 1)), idx.docs)
    return found and found["label"]


AB = ["A组合格率80%。", "B组合格率90%。"]
ENERGY = ["改造前能耗为 200 千瓦时。", "改造后能耗为 150 千瓦时。"]
BOOKS = ["四月共收到了 320 册捐赠图书，五月收到 400 册。"]
LAB = [
    "室内 A 组发出 1000 包，有效送达 800 包，送达率 80%。",
    "室内 B 组发出 1000 包，有效送达 920 包，送达率 92%。",
    "室外 B 组共发出 500 包，有效送达 440 包，送达率 88%。",
]
MACHINES = ["相同负载下，甲机每轮耗电量平均为 2.5 千瓦时，乙机平均为 2 千瓦时。"]


@pytest.mark.parametrize(
    "lines, claim, label",
    [
        (AB, "B组合格率比A组高十个百分点。", YES),
        (AB, "B组合格率比A组高10%。", NO),
        (AB, "与A组相比，B组合格率高 10 个百分点。", YES),
        (AB, "A组合格率比B组高10个百分点。", NO),
        (ENERGY, "改造后能耗降低了四分之一。", YES),
        (ENERGY, "改造后能耗降低了 20%。", NO),
        (ENERGY, "改造后能耗减少了 50 度电。", YES),
        (LAB, "室内 B 组的送达率相较 A 组提升了百分之十二。", NO),
        (LAB, "室外 B 组的送达率比室内低 4 个百分点。", YES),
        (LAB, "室外 B 组的送达率比 A 组高 8 个百分点。", None),
        (BOOKS, "五月收到的书比四月多 80 册。", YES),
        (BOOKS, "五月收到的书是四月的 1.5 倍。", NO),
        (MACHINES, "乙机的平均耗电量比甲机低两成。", YES),
        (MACHINES, "乙机的平均耗电量比甲机低两成五。", NO),
        (["时长为2分钟。"], "时长为120秒。", YES),
        (["本次共发放问卷 1200 份。"], "本次共发放问卷一千三百份。", NO),
        (["甲产量 5 万吨，增长 3%。"], "甲产量下降百分之三。", NO),
        (["城镇化率为67%，比上年末提高0.84个百分点。"], "城镇化率提高了百分之零点八四。", NO),
        (["城镇化率为67%，比上年末提高0.84个百分点。"], "城镇化率提高零点八四个百分点。", YES),
    ],
)
def test_settles_new_material(lines, claim, label):
    assert verdict(lines, claim) == label


@pytest.mark.parametrize(
    "lines, claim",
    [
        # Values from different months must not be combined.
        (["A组一月合格率80%。", "B组二月合格率90%。"], "二月B组合格率比A组高10个百分点。"),
        (["A组一月合格率80%。", "B组二月合格率90%。"], "B组合格率比A组高10个百分点。"),
        (["1月A组合格率80%，2月B组合格率90%。"], "B组合格率比A组高10个百分点。"),
        # Only half of the sentence is covered by the evidence.
        (AB, "B组合格率比A组高10个百分点，且全部通过复检。"),
        (AB, "高温下B组合格率比A组高10个百分点。"),
        # Numbers that look alike.
        (["配料为1、2克。"], "配料为12克。"),
        (["电压为5MV。"], "电压为5mV。"),
        # A different subject is not a contradiction.
        (["一月合格率为80%。"], "二月合格率为90%。"),
        (["3号楼合格率为80%。"], "2号楼合格率为80%。"),
        # Division by zero has no relative change.
        (["A 组送达率 0%。", "B 组送达率 60%。"], "B 组送达率比 A 组提高了 60%。"),
    ],
)
def test_abstains(lines, claim):
    assert verdict(lines, claim) is None


def test_case_of_units_matters():
    assert verdict(["功率为1MW。"], "功率为1mW。") == NO
    assert verdict(["功率为1MW。"], "功率为 1 兆瓦。") == YES


@pytest.mark.parametrize(
    "quote, claim",
    [
        ("合格率90%，实际为80%。", "合格率90%。"),
        ("甲厂产量100吨，后核实为80吨。", "甲厂产量100吨。"),
        ("甲厂产量100吨，该数据有误。", "甲厂产量100吨。"),
        ("甲厂产量100吨，现调整为80吨。", "甲厂产量一百吨。"),
    ],
)
def test_later_correction_blocks_the_first_clause(quote, claim):
    assert verdict([quote], claim) is None


@pytest.mark.parametrize(
    "quote", ["产量同比增长-5%。", "产量同比增长负百分之五。", "产量同比下降5%。"]
)
def test_correction_never_doubles_the_sign(quote):
    fixed = settle("产量同比增长5%。", [1], index(quote).docs)["suggestion"]
    assert fixed in ("产量同比下降5%。", "产量同比下降百分之五。")


def test_year_in_file_name():
    lines = ["新能源汽车产量1316.8万辆，比上年增长38.7%。"]
    source = "2024年统计公报"
    assert verdict(lines, "2024年新能源汽车产量增长百分之三十八点七。", source) == YES
    assert verdict(lines, "2023年新能源汽车产量增长百分之三十八点七。", source) is None


def test_same_words_different_reports():
    docs = [
        dict(doc=0, source="2023年报", page=1, quote="产量 5 万吨。"),
        dict(doc=1, source="2024年报", page=1, quote="产量 6 万吨。"),
    ]
    assert settle("产量 6 万吨。", [1, 2], docs) is None  # verbatim, yet the other year disagrees
    assert settle("产量六万吨。", [1, 2], docs) is None
    assert settle("2024年产量六万吨。", [1, 2], docs)["ids"] == [2]


@pytest.mark.parametrize("source", ["2024年一季度报告", "2024年半年报", "2024年Q1"])
def test_partial_year_reports_are_not_annual(source):
    assert verdict(["营收为20亿元。"], "2024年全年营收为20亿元。", source) is None
    assert verdict(["营收为20亿元。"], "2024年全年营收为20亿元。", "2024年年度报告") == YES


def test_conflicting_sources_do_not_pick_a_correction():
    docs = [
        dict(doc=0, source="2024年年报", page=1, quote="营收20亿元。"),
        dict(doc=1, source="2023年年报", page=1, quote="营收10亿元。"),
    ]
    assert settle("营收十五亿元。", [1, 2], docs) is None


def test_correction_is_ready_to_read():
    docs = index("新能源汽车产量1316.8万辆，比上年增长38.7%。").docs
    fixed = settle("新能源汽车产量下降了38.7%。", [1], docs)["suggestion"]
    assert fixed == "新能源汽车产量增长了38.7%。"


def test_no_false_verdicts_on_real_bulletins():
    """Rules may stay silent, but on real text they must not contradict the known label."""
    idx = Index(documents(), dense=False)
    answered = 0
    for case in json.loads((ROOT / "bench/bulletin-calib.json").read_text()):
        found = settle(case["text"], idx.search(case["text"]), idx.docs)
        if found:
            answered += 1
            assert found["label"] == case["label"], case
    assert answered >= 20


def test_settled_claims_skip_the_model():
    def call(messages, mode):
        raise AssertionError("model should not be called")

    out = Auditor(index(*AB), "qwen", call=call).run("B组合格率比A组高10%。")
    assert out["label"] == NO and out["calls"] == 0
    assert [s["name"] for s in out["stages"]] == ["程序核算"]
    assert out["suggestion"] == "B组合格率比A组高 10 个百分点。"


# Found by an adversarial review of the first version. "" means the program must stay silent.
ADVERSARIAL = """
A组净收益为-10元，B组净收益为20元。 | B组净收益比A组高10元。 | 矛盾
A组净收益为-10元，B组净收益为20元。 | B组净收益比A组高30元。 | 支持
A组利润增长率为-10%，B组利润增长率为-20%。 | B组利润增长率比A组高10个百分点。 | 矛盾
A组销量100台，B组销量不是120台。 | B组销量比A组多20台。 |
A组销量100台，B组销量计划120台。 | B组销量比A组多20台。 |
A组销量100台，B组销量120台，均为预测值。 | B组销量比A组多20台。 |
若获批，销量为100台。 | 销量100台。 |
除北京外，销量为100台。 | 销量100台。 |
仅在北京，销量为100台。 | 销量100台。 |
销量为100台，但后经更正为90台。 | 销量为100台。 |
销量100台？ | 销量100台。 |
A组收入100元，B组支出120元。 | B组收入比A组高20元。 |
A组合格率80%，B组淘汰率90%。 | B组合格率比A组高10个百分点。 |
A组收入100元，B组收入增长120元。 | B组收入比A组高20元。 |
A组平均收入100元，B组总收入120元。 | B组收入比A组高20元。 |
A组人均收入100元，B组人均收入120元。 | B组总收入比A组高20元。 |
A组累计销量100台，B组当期销量120台。 | B组销量比A组多20台。 |
A组名义收入100元，B组实际收入120元。 | B组收入比A组高20元。 |
A组同比增长10%，B组环比增长20%。 | B组同比增长比A组高10个百分点。 |
年末库存100台。 | 全年库存100台。 |
2024年全年产量为1万吨。 | 2024年末产量为1万吨。 |
销量比上年末增长5%。 | 销量同比增长5%。 |
销量环比增长5%。 | 销量同比增长5%。 |
A组销量100台，B组销量150台。 | B组销量是A组的1倍。 | 矛盾
A组销量100台，B组销量150台。 | B组销量是A组的2倍。 | 矛盾
A组销量100台，B组销量150台。 | B组销量是A组的1.5倍。 | 支持
A组销量100台，B组销量101台。 | B组销量比A组多6‰。 | 矛盾
A组价格100元/公斤，B组价格120元/斤。 | B组价格比A组高20%。 |
A组速度100米/秒，B组速度120米/分钟。 | B组速度比A组高20%。 |
A组客流100人，B组客流120人次。 | B组客流比A组多20人。 |
数据1TB。 | 数据1Tb。 |
长度1Mm。 | 长度1mm。 |
用电量5度。 | 用电量5℃。 |
A组销量100台，B组和C组销量共120台。 | B组销量比A组多20台。 |
A组销量100台，B组和C组销量分别为120台，150台。 | C组销量比A组多20台。 |
A组销量100台（2023年），B组销量120台（2024年）。 | B组销量比A组多20台。 |
1日A组收入100元，2日B组收入120元。 | B组收入比A组多20元。 |
销量超过100台。 | 销量超过90台。 |
销量约100台。 | 销量约101台。 |
人数为3至5人。 | 人数为3至4人。 |
销量不是100台。 | 销量不是120台。 |
A组气温10℃，B组气温20℃。 | B组气温是A组的两倍。 |
A组气温10℃，B组气温20℃。 | B组气温比A组高100%。 |
A组收益率下降10%，B组收益率下降20%。 | B组收益率比A组高10个百分点。 |
用水量1,234吨。 | 用水量1。 |
销量为三四五台。 | 销量为345台。 |
试验组有效率80%（仅限男性），对照组有效率40%（仅限女性）。 | 试验组有效率是对照组有效率的两倍。 |
A组准确率80%，B组准确率40%（训练集）。 | A组准确率是B组准确率的两倍。 |
A款售价100元（不含税），B款售价200元（含税）。 | B款售价是A款售价的两倍。 |
甲组耗时20秒（冷启动），乙组耗时10秒（热启动）。 | 甲组耗时是乙组耗时的两倍。 |
A款产量50台（每天），B款产量100台（每月）。 | B款产量比A款产量多50台。 |
A组有效率80%，B组有效率40%。 | A组有效率是B组有效率的两倍。 | 支持
甲公司营收同比增长10%，乙公司营收环比增长20%。 | 甲公司营收环比增长10%，乙公司营收同比增长20%。 |
甲公司全年营收100亿元，乙公司年末资产200亿元。 | 甲公司年末营收100亿元，乙公司全年资产200亿元。 |
产品价格1元/MB。 | 产品价格1元/Mb。 |
A款价格10元/MB，B款价格20元/Mb。 | B款价格是A款价格的2倍。 |
参与者100人，仅统计完成随访者。 | 参与者共一百人。 |
营收增长8%，仅指海外业务。 | 营收增长百分之八。 |
甲组人数120人，乙组人数80人；以上为示例数据。 | 甲组人数比乙组人数多40人。 |
"""


@pytest.mark.parametrize("line", ADVERSARIAL.strip().splitlines())
def test_adversarial(line):
    quote, claim, label = (part.strip() for part in line.split("|"))
    assert (verdict([quote], claim) or "") == label


def test_mutated_bulletin_sentences():
    from bench.mutations import main

    total, answered, wrong = main()
    assert total == 3167 and answered > 2000 and wrong == 0


@pytest.mark.parametrize(
    "lines, claim",
    [
        (["甲组100人，乙组200人。"], "平均每组150人。"),
        (["总价100元，共5件。"], "每件20元。"),
        (["男生12人，女生8人。"], "男生占60%。"),
        (["总人数100人，男生占40%。"], "男生有40人。"),
        (["实验明确证明高温导致停机，但尚不明确如何维修。"], "高温导致停机。"),
    ],
)
def test_review_keeps_correct_answers(lines, claim):
    action = dict(label=YES, ids=[1], reason="一致", suggestion="")
    assert review(claim, action, [1], index(*lines).docs) == action


def test_notes_respect_direction_and_dimension():
    docs = index("A组下降10%，B组增长20%。", "到场30人，共5组。", "男生12人，女生8人。").docs
    assert any("相差 30 个百分点" in n for n in number_notes("B组比A组高30个百分点。", [1], docs))
    assert not any("÷" in n for n in number_notes("占60%。", [2, 3], docs))


def test_unrelated_gap_does_not_veto():
    docs = index("北站的平均温度为15度。", "南站未记录平均温度。").docs
    action = dict(label=YES, ids=[1], reason="一致", suggestion="")
    assert review("北站平均温度是15度左右。", action, [1, 2], docs) == action


@pytest.mark.parametrize(
    "claim, lines, label",
    [
        ("2016年产量为 9 吨。", ["2024年产量为 8 吨。"], NA),
        ("最大延迟为 95 毫秒。", ["延迟中位数为 95 毫秒。"], NA),
    ],
)
def test_contradiction_needs_coverage(claim, lines, label):
    action = dict(label=NO, ids=[1], reason="不同", suggestion="")
    assert review(claim, action, [1], index(*lines).docs)["label"] == label


def test_unknown_action_is_rejected():
    raw = '{"action":"unknown","label":"支持","ids":[1],"reason":"好"}'
    out = Auditor(index("用电量偏低。"), "qwen", call=lambda m, mode: (raw, 1, 1)).run("用电较省。")
    assert out["label"] == NA and out["invalid"] and not out["evidence"]


def test_missing_operand_prompts_a_search():
    from voicecheck.agent import cross_reference

    docs = index(
        "乙方案转化率 60%。", *[f"背景 {i}。" for i in range(9)], "甲方案转化率 40%。"
    ).docs
    claim = "乙方案的转化率比甲方案高 20 个百分点。"
    assert "甲方案" in cross_reference([1, 2, 3], docs, 2, claim)
    assert not cross_reference([1, 2, 11], docs, 2, claim)


def test_ablation_switches():
    calls = []

    def call(messages, mode):
        calls.append(messages[0]["content"])
        return '{"label":"矛盾","ids":[1],"reason":"不同"}', 1, 1

    idx = index(*AB)
    out = Auditor(idx, call=call, rules=False, tools=False, recheck=False).run("B组比A组高10%。")
    assert out["label"] == NO and len(calls) == 1 and "补查" not in calls[0]


def answers(*replies):
    queue = [json.dumps(r, ensure_ascii=False) for r in replies]
    return lambda messages, mode: (queue.pop(0), 1, 1)


NORTH = ("北站合格率为80%。", "南湾气温为20℃。")


def test_recheck_has_the_last_word():
    first = dict(label=NO, ids=[1], reason="不同")
    second = dict(label=YES, ids=[1], reason="八成即 80%")
    out = Auditor(index(*NORTH), call=answers(first, second)).run("北站通过的比重是八成。")
    assert out["label"] == YES and [s["name"] for s in out["stages"]] == ["模型判定", "独立核算"]


@pytest.mark.parametrize(
    "second",
    [
        dict(label=YES, ids=[2], reason="引用无关段落"),
        dict(label=YES, ids=[9], reason="编号不存在"),
        dict(label="也许", ids=[1], reason="标签无效"),
        ["不是对象"],
    ],
)
def test_broken_recheck_keeps_the_first_answer(second):
    first = dict(label=YES, ids=[1], reason="80%")
    out = Auditor(index(*NORTH), call=answers(first, second)).run("北站通过的比重是八成。")
    assert out["label"] == YES and [e["key"] for e in out["evidence"]] == [1]


def test_punctuation_only_passages_and_deep_json():
    idx = index("北站指标见附表", "。", "；", "，，")
    page = dict(action="page", id=1)
    done = dict(label=NA, ids=[], reason="没有")
    assert Auditor(idx, call=answers(page, done, done)).run("北站耗时50秒")["label"] == NA
    deep = '{"ids":' + "[" * 100000 + "0" + "]" * 100000 + "}"
    out = Auditor(idx, call=lambda m, mode: (deep, 1, 1)).run("北站耗时50秒")
    assert out["label"] == NA and out["invalid"]


def test_codes_join_two_passages():
    lines = [
        "东河站在用设备的编号为 KX-203。",
        "KX-203 的采样间隔为 15 秒。",
        "KX-230 的采样间隔为 20 秒。",
    ]
    docs = index(*lines).docs
    assert settle("东河站在用设备的采样间隔为十五秒。", [1, 2, 3], docs)["ids"] == [1, 2]
    wrong = settle("东河站在用设备的采样间隔为20秒。", [1, 2, 3], docs)
    assert (wrong["label"], wrong["ids"]) == (NO, [1, 2])
    assert link_notes("东河站的设备多久采样一次？", [1, 2, 3], docs) == [
        "[1] 写明东河站在用设备就是 KX-203，所以 [2] 是它自己的参数"
    ]


@pytest.mark.parametrize("line", ["东门泵房配用 PQ-1204。", "PQ-1204 已分配给东门泵房。"])
def test_other_ways_to_assign_a_code(line):
    docs = index(line, "PQ-1204 的额定流量为 30 吨。").docs
    assert settle("东门泵房的额定流量为三十吨。", [1, 2], docs)["ids"] == [1, 2]


def test_ambiguous_codes_are_not_joined():
    lines = [
        "东河站设备编号为 KX-203。",
        "西岭站设备编号为 KX-203。",
        "KX-203 的采样间隔为 15 秒。",
    ]
    assert settle("东河站的采样间隔为 15 秒。", [1, 2, 3], index(*lines).docs) is None


@pytest.mark.parametrize(
    "raw",
    [
        "可替换为‘送达率为 88%。’",
        "建议修改为：送达率为 88%。",
        "“送达率为 88%。”",
        "送达率为 88%。",
    ],
)
def test_suggestion_can_be_read_aloud(raw):
    from voicecheck.agent import spoken_line

    assert spoken_line(raw) == "送达率为 88%。"


FERRY = ["首班船早上07:50从码头出发。", "末班船18:30从码头出发。"]


@pytest.mark.parametrize(
    "lines, claim, label",
    [
        (FERRY, "首班船早上七点五十从码头出发。", YES),
        (FERRY, "末班船晚上六点半从码头出发。", YES),
        (FERRY, "首班船早上七点半从码头出发。", None),  # 交给模型，程序不据此说它错
        (FERRY, "末班船早上六点半从码头出发。", None),
        (["上午8点的气温为20度。"], "下午两点的气温为25度。", None),
        (["昨早07:30发船。"], "明早七点半发船。", None),  # 时刻相同，日子不同
        (["昨晚19:30发船。"], "每晚七点半发船。", None),
        (["每晚19:30发船。"], "每晚七点半发船。", YES),
        (["活动下午02:30开始。"], "活动下午两点半开始。", YES),
        (["活动下午02:30开始。"], "活动凌晨两点半开始。", None),
        (["上午8点的气温为20度。"], "上午八点的气温为25度。", NO),
    ],
)
def test_clock_times_in_restatements(lines, claim, label):
    assert verdict(lines, claim) == label


@pytest.mark.parametrize(
    "cited, claim, label",
    [
        ("开船时间定在上午07:50。", "第一班是早上七点半发船。", NA),
        ("开船时间定在上午07:50。", "第一班是早上七点五十发船。", YES),
        ("晚会19:30开始。", "晚会七点半开始。", YES),
        ("晚会19:30开始。", "晚会早上七点半开始。", NA),
        ("讲座19:00开始，持续一个半小时。", "讲座晚上八点半结束。", YES),  # 可以推算出来
        ("开船时间定在上午07:50。", "第一班八点左右发船。", YES),
        ("上午9时彩排，7点开演。", "晚上八点开演。", YES),  # 有没认出的时刻，不否决
        ("船从码头出发。", "第一班是早上七点半发船。", YES),
        ("首班船07:20开。", "首班船不到七点半就开了。", YES),
        ("自习区08:20至22:00开放。", "中午十二点自习区还开着。", YES),
        ("自习区08:20至22:00开放。", "自习区晚上十一点还开着。", NA),
        ("自习区08:20至22:00开放。", "自习区早上八点半才开门。", NA),
        ("自习区08:20至22:00开放。", "自习区早上八点二十开门。", YES),
        ("酒吧20:00-02:00营业。", "酒吧凌晨一点还开着。", YES),
    ],
)
def test_a_wrong_clock_time_cannot_be_supported(cited, claim, label):
    action = dict(label=YES, ids=[1], reason="", suggestion="")
    assert review(claim, action, [1], index(cited).docs)["label"] == label


def test_spoken_clock_times_are_translated_for_the_model():
    docs = index("开船时间定在上午07:50。").docs
    assert number_notes("第一班是早上七点半发船。", [1], docs) == ["口播“早上七点半” = 07:30"]
    assert number_notes("第一班是07:30发船。", [1], docs) == []
