"""Stress the rules with edited sentences from the two real bulletins: python -m bench.mutations

把公报原句改年份、改数、写反方向、换对象、换口径，正确处理方式由改法决定，不需要人工标注。
规则可以弃权，但只要作答就必须正确。改法由另一个模型在审查时设计，第一版规则在这里误判 245 条。
"""

import re
from collections import Counter
from decimal import Decimal

from voicecheck.checks import OPPOSITE, settle

from .bulletin import URLS, path

UNIT = (
    "亿元|万吨|亿吨|亿立方米|亿千瓦时|万辆|万台|亿台|万套|亿块|万千瓦|亿千瓦|万人|万公顷|亿件|亿人次|"
    "万户|亿米|%|‰|个百分点|亿美元|万家|万件|万头|万公里|万平方米|万亿元"
)
VALUE = re.compile(rf"(?<![\d.])\d+(?:\.\d+)?(?={UNIT})")
TURN = re.compile(
    r"(增长|下降|上涨|下跌|提高|降低|增加|减少)(?=[1-9]\d*(?:\.\d+)?(?:%|个百分点|万吨|亿元|万人))"
)
LOOSE = re.compile(r"\d{4}年|预计|以上为|左右|约\d|超过\d|近\d|不足\d|多万|余万")
SWAPS = """第二产业 第三产业,第三产业 第二产业,城镇 农村,农村 城镇,城镇 乡村,乡村 城镇,东部地区 西部地区,
西部地区 东部地区,进口 出口,出口 进口,猪肉 牛肉,小麦 玉米,水电 火电,上半年 下半年,一季度 二季度,国内 国外,
实际增长 名义增长,同比 环比,人均 户均"""
PAIRS = """第二产业 第三产业,城镇 农村,城镇 乡村,东部地区 西部地区,中部地区 西部地区,猪肉 牛肉,羊肉 禽肉,
小麦 玉米,稻谷 小麦,水电 火电,核电 水电,夏粮 秋粮,养殖 捕捞,外出 本地,进口 出口,城镇居民 农村居民"""


def words(text):
    return [pair.split() for pair in text.replace("\n", "").split(",")]


def edits(sentence, year):
    """(kind of edit, claim, expected label). None means the rules have to stay silent."""
    yield "补上正确年份", f"{year}年{sentence}", "支持"
    yield "换成没有覆盖的年份", "2016年" + sentence, None
    for m in VALUE.finditer(sentence):
        changed = str(Decimal(m[0]) + 3)
        yield "改动一个数", sentence[: m.start()] + changed + sentence[m.end() :], "矛盾"
    for m in TURN.finditer(sentence):
        yield "写反增减", sentence[: m.start()] + OPPOSITE[m[0]] + sentence[m.end() :], "矛盾"
    for a, b in words(SWAPS):
        trade = "进出口" in sentence and "口" in a
        if a in sentence and b not in sentence and not trade:
            yield "换对象或口径", sentence.replace(a, b, 1), None
    if sentence.startswith("全年") and not re.search("；|年末|季度|月|年初", sentence):
        yield "全年改成年末", "年末" + sentence[2:], None
        if "比上年" in sentence:
            yield "比上年改成比上年末", sentence.replace("比上年", "比上年末", 1), None
    if sentence.startswith("年末") and not re.search("；|全年|季度|月|年初", sentence):
        yield "年末改成全年", "全年" + sentence[2:], None
    for a, b in words(PAIRS):
        yield from _two_sided(sentence, a, b)


def _two_sided(sentence, a, b):
    """Edits that need two comparable figures in one sentence."""

    def figure(name):
        unit = "亿元|元|万吨|万人|万千瓦|万公顷|亿人次|亿美元"
        return re.search(rf"(?<!进){name}([一-鿿]{{0,14}}?)(\d+(?:\.\d+)?)({unit})", sentence)

    x, y = figure(a), figure(b)
    if not x or not y or (x[1], x[3]) != (y[1], y[3]) or x[2] == y[2] or not x[1]:
        return
    if a == "城镇" and x[1].startswith("居民"):
        return
    if x[1] == "人均消费支出":
        gap = int(x[2]) - int(y[2])
        yield "人均差额", f"城镇居民人均消费支出比农村居民多{gap}元", "支持"
        yield "人均说成总额", f"城镇居民消费总支出比农村居民多{gap}元", None
    for u, v in ((x, y), (y, x)):
        yield "安上另一方的数", v[0][: v.start(2) - v.start()] + u[2] + u[3], "矛盾"
    swapped = sentence.replace(x[0], a + x[1] + y[2] + x[3])
    yield "两个数对调", swapped.replace(y[0], b + y[1] + x[2] + y[3]), "矛盾"
    if Decimal(x[2]) < Decimal(y[2]):
        a, b, x, y = b, a, y, x
    ratio = Decimal(x[2]) / Decimal(y[2])
    if abs(round(ratio) - ratio) > Decimal("0.05"):
        yield "说成整数倍", f"{a}{x[1]}是{b}{x[1]}的{round(ratio)}倍", "矛盾"


def main():
    total, answered, wrong = Counter(), Counter(), []
    for year in URLS:
        source = path(year)
        for sentence in re.split("[。\n\f]", source.read_text(encoding="utf-8")):
            if not VALUE.search(sentence) or LOOSE.search(sentence):
                continue
            docs = [dict(key=1, doc=0, source=source.name, page=1, quote=sentence + "。")]
            for kind, claim, expected in edits(sentence, year):
                found = settle(claim, [1], docs)
                total[kind] += 1
                if found:
                    answered[kind] += 1
                    if found["label"] != expected:
                        wrong.append((kind, found["label"], claim))
    print("| 改法 | 条数 | 作答 | 误判 |\n|---|---:|---:|---:|")
    for kind in total:
        print(f"| {kind} | {total[kind]} | {answered[kind]} | {sum(w[0] == kind for w in wrong)} |")
    print(f"| **合计** | {total.total()} | {answered.total()} | {len(wrong)} |")
    for item in wrong[:20]:
        print(*item, sep=" | ")
    return total.total(), answered.total(), len(wrong)


if __name__ == "__main__":
    main()
