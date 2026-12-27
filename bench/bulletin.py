"""Build the numeric benchmark from two real annual bulletins of the National Bureau of Statistics.

    python -m bench.bulletin            # 用随仓库的公报正文重建样句
    python -m bench.bulletin --fetch    # 从国家统计局网站重新取正文

2023 与 2024 年公报逐项写法几乎相同，只是数值不同，适合检验“换了说法还认不认得”和“拿错年份能不能发现”。
每条样句由一条原文事实经过一种已知变换得到，标签由变换决定，不需要主观标注：

- 支持    改写成口语数字、换单位、口语化增幅、同一年两项相减
- 矛盾    改动数值、单位差一万倍、增减方向写反、误用另一年的数值
- 证据不足  资料没有覆盖的年份、没有覆盖的地区、资料没有说明的原因

calib 与 test 使用的事实不重叠。官方文件依《著作权法》第五条不受著作权保护，正文只去掉了注释编号、表格和注释。
"""

import argparse
import html
import json
import random
import re
import subprocess
from decimal import Decimal

from voicecheck.config import ROOT
from voicecheck.inputs import extract

URLS = {
    2023: "https://www.stats.gov.cn/sj/zxfb/202402/t20240228_1947915.html",
    2024: "https://www.stats.gov.cn/sj/zxfb/202502/t20250228_1958817.html",
}
SOURCES = ROOT / "bench/sources"
SEED = 20261226
UNIT = "亿元|万吨|亿吨|亿立方米|亿千瓦时|万辆|万台|亿台|万套|亿块|万千瓦|亿千瓦|万人|万公顷|亿件|亿人次|万户|亿米"
FACT = re.compile(
    rf"(?:^|[，；。])(?:其中，|全年|全国|年末)*(?P<name>[一-鿿（）]{{4,18}}?)(?P<value>\d+(?:\.\d+)?)"
    rf"(?P<unit>{UNIT})，(?:比上年(?:末)?)?(?P<way>增长|下降)(?P<rate>\d+\.\d)%"
)
# “私营企业 23462 亿元”离开上下文就不知道说的是利润，只保留自身完整的指标名。
NAMED = re.compile(
    "(?:产量|增加值|总值|总额|零售额|交易额|投资|装机容量|花费|收入|总量|利润|吞吐量|周转量|面积|余额)$"
)
DOMESTIC = re.compile("地区|国内|全国|城镇|乡村|中央|国有|全社会")
PLACES = ["日本", "印度", "德国", "巴西", "欧盟"]
REASONS = [
    "是因为原材料价格走低",
    "主要得益于海外工厂投产",
    "是由企业统一上调工资造成的",
    "是因为统计口径扩大了一倍",
    "全靠人工智能技术的普及",
]


def path(year):
    return SOURCES / f"{year}年国民经济和社会发展统计公报.txt"


def fetch(year):
    raw = subprocess.run(
        ["curl", "-fsSL", "-A", "Mozilla/5.0", URLS[year]], capture_output=True, check=True
    ).stdout.decode("utf-8")
    raw = re.sub(r"<(script|style)[\s\S]*?</\1>", "", raw)
    raw = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</p>|<br[^>]*>|</tr>", "\n", raw)))
    lines = [re.sub(r"\s+", "", re.sub(r"\[\d+\]", "", line)) for line in raw.split("\n")]
    body = []
    for line in lines:
        if re.match("注释[：:]?$", line):
            break
        if re.match("[一二三四五六七八九十]{1,3}、", line) and len(line) < 24:
            body.append("\f" + line)
        elif len(line) > 40 and line.endswith("。"):
            body.append(line)
    SOURCES.mkdir(exist_ok=True)
    path(year).write_text("\n".join(body).replace("\n\f", "\f") + "\n", encoding="utf-8")


def spoken(value: str) -> str:
    """Independent of voicecheck.quantity on purpose, so the parser is not graded by itself."""
    digits = "零一二三四五六七八九"
    whole, _, fraction = value.partition(".")
    n, groups = int(whole), []
    while n:
        groups.append(n % 10000)
        n //= 10000
    text = ""
    for level in range(len(groups) - 1, -1, -1):
        four = f"{groups[level]:04d}"
        part = ""
        for digit, unit in zip(four, ("千", "百", "十", "")):
            if digit != "0":
                part += digits[int(digit)] + unit
            elif part and not part.endswith("零"):
                part += "零"
        part = part.rstrip("零")
        if part:
            if text and four[0] == "0":
                part = "零" + part
            text += part + ["", "万", "亿"][level]
    text = text or "零"
    if text.startswith("一十"):
        text = text[1:]
    return text + ("点" + "".join(digits[int(d)] for d in fraction) if fraction else "")


def facts(docs):
    """name -> year -> fact, only for indicators that appear exactly once in each bulletin."""
    table = {}
    for key, d in enumerate(docs, 1):
        year = int(d["source"][:4])
        for m in FACT.finditer(d["quote"]):
            f = dict(m.groupdict(), year=year, key=key)
            table.setdefault(m["name"], {}).setdefault(year, []).append(f)
    return {
        name: {y: v[0] for y, v in years.items()}
        for name, years in table.items()
        if set(years) == set(URLS)
        and all(len(v) == 1 for v in years.values())
        and years[2023][0]["unit"] == years[2024][0]["unit"]
        and NAMED.search(name)
        and not name.startswith("其中")
    }


def number(value: Decimal) -> str:
    return f"{value.normalize():f}"


def rescale(f):
    """The same amount in another unit."""
    value, unit = Decimal(f["value"]), f["unit"]
    if unit.startswith("亿"):
        return (
            number(value / 10000) + "万" + unit
            if value >= 10000
            else number(value * 10000) + "万" + unit[1:]
        )
    return (
        number(value / 10000) + "亿" + unit[1:]
        if value >= 1000
        else number(value * 10000) + unit[1:]
    )


def variants(f, other, sibling, rng):
    """Claims about one fact, keyed by the transformation that fixes their label."""
    year, name = f["year"], f["name"]
    head = f"{year}年{name}"
    value = Decimal(f["value"])
    shifted = number(
        (value * Decimal(rng.choice(["0.72", "0.85", "1.18", "1.31"]))).quantize(value)
    )
    slipped = "万" + f["unit"][1:] if f["unit"].startswith("亿") else "亿" + f["unit"][1:]
    opposite = "下降" if f["way"] == "增长" else "增长"
    result = {
        "口语数字": ("支持", f"{head}{spoken(f['value'])}{f['unit']}。", [f["key"]]),
        "单位换算": ("支持", f"{head}{rescale(f)}。", [f["key"]]),
        "口语增幅": ("支持", f"{head}比上年{f['way']}百分之{spoken(f['rate'])}。", [f["key"]]),
        "数值改动": ("矛盾", f"{head}{spoken(shifted)}{f['unit']}。", [f["key"]]),
        "单位滑档": ("矛盾", f"{head}{f['value']}{slipped}。", [f["key"]]),
        "方向写反": ("矛盾", f"{head}比上年{opposite}百分之{spoken(f['rate'])}。", [f["key"]]),
        "误用别年": ("矛盾", f"{head}{other['value']}{f['unit']}。", [f["key"]]),
        "未覆盖年份": ("证据不足", f"2016年{name}{spoken(shifted)}{f['unit']}。", []),
        "未覆盖地区": (
            "证据不足",
            f"{year}年{rng.choice(PLACES)}的{name}{spoken(f['value'])}{f['unit']}。",
            [],
        ),
        "未说明原因": ("证据不足", f"{year}年{name}{f['way']}{rng.choice(REASONS)}。", []),
    }
    if sibling:
        gap = value - Decimal(sibling["value"])
        if gap > 0:
            text = f"{head}比{sibling['name']}多{spoken(number(gap))}{f['unit']}。"
            result["两项相减"] = ("支持", text, sorted({f["key"], sibling["key"]}))
    return result


PLAN = {
    "支持": ["口语数字", "单位换算", "口语增幅", "两项相减"],
    "矛盾": ["数值改动", "单位滑档", "方向写反", "误用别年"],
    "证据不足": ["未覆盖年份", "未覆盖地区", "未说明原因"],
}


def documents():
    return [d for i, year in enumerate(URLS) for d in extract(path(year), path(year).stem, i)]


def build():
    rng = random.Random(SEED)
    docs = documents()
    table = facts(docs)
    names = sorted(table)
    rng.shuffle(names)
    cut = len(names) // 3
    used = set()
    # 第一轮测试句看过结果之后又改过代码，因此退役，测试集换成同一批指标上的新句子。
    for split, pool, size in (
        ("bulletin-calib", names[:cut], 12),
        ("archive/round-1/bulletin-test", names[cut:], 30),
        ("bulletin-test", names[cut:], 30),
    ):
        cases = []
        for label, kinds in PLAN.items():
            made = 0
            order = [(n, y) for n in pool for y in URLS]
            rng.shuffle(order)
            while made < size:
                name, year = order.pop()
                f = table[name][year]
                other = table[name][2023 if year == 2024 else 2024]
                siblings = [
                    table[n][year]
                    for n in pool
                    if n != name
                    and table[n][year]["unit"] == f["unit"]
                    and table[n][year]["key"] != f["key"]
                    and n[-2:] == name[-2:]
                ]
                options = variants(f, other, rng.choice(siblings) if siblings else None, rng)
                kind = kinds[made % len(kinds)]
                if (
                    kind not in options
                    or (kind == "误用别年" and other["value"] == f["value"])
                    or (kind == "未覆盖地区" and DOMESTIC.search(name))
                    or options[kind][1] in used
                ):
                    if not order:
                        raise SystemExit(f"not enough facts for {split}/{kind}")
                    continue
                truth, text, gold = options[kind]
                assert truth == label
                used.add(text)
                cases.append(dict(text=text, label=label, gold=gold, kind=kind))
                made += 1
        rng.shuffle(cases)
        out = ROOT / f"bench/{split}.json"
        out.write_text(json.dumps(cases, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(out.name, len(cases), "claims from", len(pool), "indicators,", len(docs), "passages")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        for y in URLS:
            fetch(y)
    build()
