"""Read spoken and written Chinese quantities as exact, comparable values.

口播稿常写“百分之十二”“一个半小时”“两万三”，资料里则是“12%”“90 分钟”“23000”。
本模块把两边都解析成同一量纲下的有理数，后续比较与换算不经过浮点，也不交给模型心算。
解析不了或带有模糊词的数量会明确标出，由上层弃权。
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace
from fractions import Fraction

DIGITS = dict(zip("零〇一二两三四五六七八九", (0, 0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9)))
SMALL = {"十": 10, "百": 100, "千": 1000}
LARGE = {"万": 10**4, "亿": 10**8}

# surface unit -> (dimension, factor to the base unit of that dimension)
UNITS: dict[str, tuple[str, Fraction]] = {}


def _units(dimension, **factors):
    for name, factor in factors.items():
        UNITS[name] = (dimension, Fraction(factor))


_units("时长", 微秒="1/1000000", 毫秒="1/1000", ms="1/1000", 秒钟=1, 秒=1, 分钟=60, 小时=3600)
_units("时长", 个小时=3600, 钟头=3600, 个钟头=3600, h=3600, 天=86400, 周=604800, 个星期=604800)
_units("月数", 个月=1, 个季度=3, 年=12)
_units("质量", 毫克="1/1000", mg="1/1000", 克=1, g=1, 斤=500, 公斤=1000, 千克=1000, kg=1000)
_units("质量", 吨=1000000)
_units("长度", 毫米="1/1000", mm="1/1000", 厘米="1/100", cm="1/100", 米=1, m=1)
_units("长度", 公里=1000, 千米=1000, km=1000)
_units("能量", 瓦时="1/1000", wh="1/1000", 千瓦时=1, kwh=1, 度电=1, 兆瓦时=1000, mwh=1000)
_units("功率", 瓦=1, w=1, 千瓦=1000, kw=1000, 兆瓦=1000000, mw=1000000)
_units("容量", 毫升="1/1000", ml="1/1000", 升=1, l=1)
_units("温度", 摄氏度=1, **{"°c": 1})
_units("度", 度=1)  # temperature, angle or electricity, decided by context
_units("噪声", 分贝=1, db=1)
_units("人民币", 元=1, 块钱=1, 块=1, 角="1/10", 毛="1/10")
_units("美元", 美元=1)
_units("倍数", 倍=1)
# Binary and decimal prefixes disagree, so storage units are never converted to each other.
for _name in ("kb", "mb", "gb", "tb"):
    _units("存储" + _name, **{_name: 1})
_units("计数人次", 人次=1)
for _group in ("人名位", "台", "个", "册本", "包", "份", "件", "辆", "次", "轮", "条", "张"):
    for _name in _group:
        _units("计数" + _group[0], **{_name: 1})
for _group in ("座", "家", "所", "篇", "段", "页", "场", "层", "项", "款", "盏", "户", "只", "套"):
    _units("计数" + _group, **{_group: 1})
for _group in ("组", "间", "棵", "头", "幅", "集", "句", "字", "票", "分", "步", "部", "枚", "支"):
    _units("计数" + _group, **{_group: 1})

# Lower-casing would make 1 mW equal 1 MW, so ASCII units are read again in their own case.
CASED = {
    "mW": ("功率", Fraction(1, 1000)),
    "mWh": ("能量", Fraction(1, 10**6)),
}
SPELLED = set(
    "ms h mg g kg KG mm cm m km KM Wh wh kWh KWh kwh KWH MWh W w kW KW kw MW "
    "ml mL L l dB db DB KB kB MB GB TB".split()
)

_ARABIC = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
# 3千克 is a unit, 3千 is a scale. 八千万千瓦 ends in 千瓦, not in 万千.
_CHINESE = (
    r"(?:[零〇一二两三四五六七八九十百万亿]|千(?![克米瓦]))+(?:点[零〇一二三四五六七八九]+)?[万亿]*"
)
_SCALE = r"(?:\s*(?:[十百千]?(?:万亿|[万亿])|[十百]|千(?![克米瓦])))?"
_NUMBER = rf"(?:(?:{_ARABIC}){_SCALE}|{_CHINESE})"
_UNIT = "|".join(sorted(map(re.escape, UNITS), key=len, reverse=True))
_DURATION = "小时|钟头|天|年|月|个月|星期|周|分钟"

_PATTERN = re.compile(
    rf"""
    (?P<percent>百分之\s*(?P<pct_a>{_NUMBER})|(?P<pct_b>{_NUMBER})\s*%)(?!\s*点)
  | 千分之\s*(?P<permille_a>{_NUMBER})|(?P<permille_b>{_NUMBER})\s*‰
  | (?P<point>{_NUMBER})\s*个?\s*(?:百分点|%点)
  | (?P<denominator>{_NUMBER})\s*分之\s*(?P<numerator>{_NUMBER})
  | (?P<tenths>[一二两三四五六七八九1-9])成(?P<tenths_more>[一二三四五六七八九半])?
        (?![一-鿿]*?(?:不变|立即))(?![立功为员绩本品交长果])
  | (?P<half>一半|半数)
  | 每\s*(?P<period>{_NUMBER})?\s*(?:个)?(?P<period_unit>毫秒|秒钟?|分钟?|小时|天|周|日)
        (?![贝钟])
  | (?P<and_half>{_NUMBER})\s*个半\s*(?P<and_half_unit>小时|钟头|月|星期)
  | 半\s*(?P<half_unit>个?(?:小时|钟头|月|星期)|天|年)
  | (?P<year>(?:19|20)\d\d|[一二][九零〇][零〇一二三四五六七八九]{{2}})\s*年
  | (?P<month>1[0-2]|[1-9]|十[一二]?|[一二三四五六七八九])\s*月(?:份)?
        (?:\s*(?P<day>[1-3]?\d|[一二三]?十?[一二三四五六七八九十])\s*[日号])?
  | (?P<number>{_NUMBER})\s*(?P<more>[多余])?\s*(?P<unit>{_UNIT})(?![a-z])
        (?P<unit_half>半(?![{"".join(SMALL)}个小天年数]))?
  | (?P<bare>{_ARABIC})(?P<bare_scale>{_SCALE})
    """,
    re.X,
)

_ABOUT = re.compile(r"(?:大约|约为|约|大概|差不多|将近|接近|近|左右浮动|几乎)[是有为达]?\s*$")
_FLOOR = re.compile(r"(?:不少于|不低于|至少|起码|超过了?|超|逾|突破|高于|大于|多于)[是有为达]?\s*$")
_CEILING = re.compile(
    r"(?:不超过|不多于|不高于|至多|最多|不到|不足|低于|小于|少于|未达到?)[是有为达]?\s*$"
)
_COMPOUND = ("天", "小时", "个小时", "钟头", "个钟头", "分钟", "分", "秒", "秒钟")


@dataclass(frozen=True)
class Quantity:
    value: Fraction
    """Value in the base unit of ``kind``. Percentages are stored as 0-100."""
    kind: str
    unit: str
    factor: Fraction
    start: int
    end: int
    text: str
    bound: str = ""
    """'' exact, '约' approximate, '≥' lower bound, '≤' upper bound, '区间' part of a range."""
    decimals: int = 0

    def same_kind(self, other: Quantity) -> bool:
        if self.kind == other.kind:
            return True
        # “12 个传感器”与“12 台传感器”可比；其他量词之间不互换。
        counts = self.kind.startswith("计数") and other.kind.startswith("计数")
        return counts and "计数个" in (self.kind, other.kind)

    def render(self, value: Fraction) -> str:
        """Write a value of the same dimension the way this quantity was written."""
        amount = value / self.factor
        for word, scale in (("亿", 10**8), ("万", 10**4)):
            if word in self.text and abs(amount) >= scale:
                return f"{show(amount / scale)} {word}{self.unit}"
        return f"{show(amount)} {self.unit}".rstrip()


def show(value: Fraction, digits=4) -> str:
    """Plain decimal text without scientific notation or trailing zeros."""
    if value.denominator == 1:
        return str(value.numerator)
    text = f"{float(value):.{digits}f}".rstrip("0").rstrip(".")
    if text in ("0", "-0"):
        return f"{float(value):.3g}"
    return text


def chinese(text: str) -> Fraction | None:
    """Parse one Chinese numeral. Returns None for sequences such as 三四 (three or four)."""
    if "点" in text:
        whole, _, rest = text.partition("点")
        digits = re.match("[零〇一二三四五六七八九]*", rest)[0]
        base = chinese(whole)
        if base is None or not digits:
            return None
        value = base + Fraction(int("".join(str(DIGITS[c]) for c in digits)), 10 ** len(digits))
        for unit in rest[len(digits) :]:
            value *= LARGE[unit]
        return value
    if all(c in DIGITS for c in text):
        if len(text) == 1:
            return Fraction(DIGITS[text])
        # 二零二四 reads digit by digit. 三四 and 三四五 are estimates, not numbers.
        if len(text) >= 4 and "两" not in text:
            return Fraction(int("".join(str(DIGITS[c]) for c in text)))
        return None
    total = section = 0
    digit: int | None = None
    last = 1
    for i, c in enumerate(text):
        if c in DIGITS:
            if digit:
                return None
            digit = DIGITS[c]
            if c in "零〇":
                last = 1
                digit = None
        elif c in SMALL:
            if digit is None and c != "十":
                return None
            section += (1 if digit is None else digit) * SMALL[c]
            digit, last = None, SMALL[c]
        else:
            section += digit or 0
            if not section and not total:
                return None
            if total < LARGE[c]:
                # 二万一千亿：the larger scale covers everything before it.
                total = (total + section) * LARGE[c]
            else:
                total += section * LARGE[c]
            section, digit, last = 0, None, LARGE[c]
    if digit:
        # 三千五 = 3500 and 一万二 = 12000, but 三千零五 = 3005 and 二十五 = 25.
        section += digit * (last // 10 if last >= 100 else 1)
    return Fraction(total + section)


def number(text: str) -> Fraction | None:
    text = re.sub(r"[\s,]", "", text)
    match = re.match(r"\d+(?:\.\d+)?", text)
    if not match:
        return chinese(text)
    value = Fraction(match[0])
    for unit in text[match.end() :]:
        value *= SMALL.get(unit) or LARGE[unit]
    return value


def _fold(text: str) -> tuple[str, list[int]]:
    """NFKC + lower case with a map back to offsets in the caller's string."""
    out, where = [], []
    for i, char in enumerate(text):
        for c in unicodedata.normalize("NFKC", char).lower().replace("−", "-"):
            out.append(c)
            where.append(i)
    where.append(len(text))
    return "".join(out), where


def _decimals(text: str) -> int:
    match = re.search(r"\.(\d+)|点([零〇一二三四五六七八九]+)", text)
    return len(match[1] or match[2]) if match else 0


def _read(m: re.Match) -> tuple[Fraction | None, str, str, Fraction, str] | None:
    """(value, kind, unit, factor, numeral text) of one regex match."""
    g = m.groupdict()
    one = Fraction(1)
    if g["percent"]:
        raw = g["pct_a"] or g["pct_b"]
        return number(raw), "百分比", "%", one, raw
    if raw := g["permille_a"] or g["permille_b"]:
        value = number(raw)
        return value and value / 10, "百分比", "%", one, raw
    if raw := g["point"]:
        return number(raw), "百分点", "个百分点", one, raw
    if g["denominator"]:
        a, b = number(g["denominator"]), number(g["numerator"])
        return (b * 100 / a if a and b is not None else None), "百分比", "%", one, ""
    if g["tenths"]:
        value = number(g["tenths"]) * 10
        more = g["tenths_more"]
        value += 5 if more == "半" else DIGITS[more] if more else 0
        return value, "百分比", "%", one, ""
    if g["half"]:
        return Fraction(50), "百分比", "%", one, ""
    if g["period_unit"]:
        unit = {"分": "分钟", "日": "天"}.get(g["period_unit"], g["period_unit"])
        value = number(g["period"]) if g["period"] else one
        factor = UNITS[unit][1]
        return value and value * factor, "周期", unit, factor, g["period"] or ""
    if g["and_half"]:
        unit = "个" + g["and_half_unit"]
        kind, factor = UNITS[unit]
        value = number(g["and_half"])
        return value and (value + Fraction(1, 2)) * factor, kind, unit, factor, ""
    if g["half_unit"]:
        unit = g["half_unit"]
        unit = unit if unit in UNITS else "个" + unit
        kind, factor = UNITS[unit]
        return factor / 2, kind, unit, factor, ""
    if g["year"]:
        return number(g["year"]), "年份", "年", one, ""
    if g["month"]:
        value = number(g["month"]) * 100 + (number(g["day"]) if g["day"] else 0)
        return value, "日期", "", one, ""
    if g["number"]:
        kind, factor = UNITS[g["unit"]]
        value = number(g["number"])
        if value is not None and g["unit_half"]:
            value += Fraction(1, 2)
        return value and value * factor, kind, g["unit"], factor, g["number"]
    raw = g["bare"] + (g["bare_scale"] or "")
    return number(raw), "数值", "", one, raw


def parse(text: str) -> list[Quantity]:
    """All quantities in reading order. Identifiers such as KX-203 and ordinals are skipped."""
    folded, where = _fold(text)
    found: list[Quantity] = []
    cursor = 0
    while m := _PATTERN.search(folded, cursor):
        cursor = max(m.end(), m.start() + 1)
        before, after = folded[: m.start()], folded[m.end() :]
        if re.search(r"(?:第|[a-z][-_]?|[a-z]\d*[-_.]|\d[.:])$", before) or (
            m["bare"] and re.match(r"[-_]?[a-z]|[.:]\d|\s*[号期代版班级楼栋]", after)
        ):
            # Skip the whole identifier, otherwise KX-203 would later yield 03.
            cursor = m.end()
            continue
        if re.search("几$", before) or re.match("几", after):
            continue
        if before.endswith("数") and m[0][0] in "十百千万亿":
            continue  # 数十人 is an estimate, 人数100人 is not.
        read = _read(m)
        if not read or read[0] is None:
            continue
        value, kind, unit, factor, raw = read
        end = m.end()
        if m["unit"]:
            surface = unicodedata.normalize(
                "NFKC", text[where[m.start("unit")] : where[m.end("unit") - 1] + 1]
            )
            if surface.isascii() and surface.isalpha():
                unit = surface
                if surface in CASED or surface not in SPELLED:
                    # 1 Mm, 1 Tb: never fall back to a unit that merely looks similar.
                    value /= factor
                    kind, factor = CASED.get(surface, ("单位" + surface, Fraction(1)))
                    value *= factor
            if kind == "度" and re.search("零下$|(?:气温|温度|体温|水温)[^，。；]{0,8}$", before):
                kind = "温度"
            if per := re.match(r"\s*(?:/|每)\s*([a-z]+|[一-鿿]{1,3})", after):
                # 元/公斤 and 元/斤 are different measures, so the whole unit names the kind.
                raw_per = text[where[m.end() + per.start(1)] : where[m.end() + per.end(1) - 1] + 1]
                unit = f"{unit}/{unicodedata.normalize('NFKC', raw_per)}"
                kind = "复合" + unit
                end += per.end()
                cursor = end
        start = m.start()
        if sign := re.search("(?:-|负|零下)$", before):
            # A hyphen right after another quantity is a range, not a minus sign.
            joined = found and found[-1].end >= where[sign.start()]
            if sign[0] != "-" or not (joined or re.search(r"[a-z\d%]\s*-$", before)):
                value, start = -value, sign.start()
        bound = ""
        if m["more"] or _ABOUT.search(before) or re.match(r"\s*(?:左右|上下|多|余)", after):
            bound = "约"
        elif _CEILING.search(before) or re.match(r"\s*(?:以内|以下|之内)", after):
            bound = "≤"
        elif _FLOOR.search(before) or re.match(r"\s*(?:以上|之上)", after):
            bound = "≥"
        a, b = where[start], where[end - 1] + 1
        found.append(
            Quantity(
                value,
                kind,
                unit,
                factor,
                a,
                b,
                text[a:b],
                bound,
                _decimals(raw or "") + bool(m["permille_a"] or m["permille_b"]),
            )
        )
    return _ranges(_compound(found, text), text)


def _compound(items: list[Quantity], text: str) -> list[Quantity]:
    """1 小时 30 分 is one duration, not two."""
    merged: list[Quantity] = []
    for item in items:
        last = merged[-1] if merged else None
        gap = text[last.end : item.start] if last else ""
        if last and last.kind == "时长" and not gap.strip(" 零又") and last.unit in _COMPOUND:
            minutes = item.unit == "分" and "小时" in last.unit
            if minutes or (item.kind == "时长" and item.factor < last.factor):
                value = item.value * 60 if minutes else item.value
                merged[-1] = replace(
                    last,
                    value=last.value + value,
                    end=item.end,
                    text=text[last.start : item.end],
                    decimals=0,
                )
                continue
        merged.append(item)
    return merged


def _ranges(items: list[Quantity], text: str) -> list[Quantity]:
    """3 到 5 天 states a range. Neither end may be treated as an exact value."""
    result = list(items)
    for i in range(1, len(result)):
        a, b = result[i - 1], result[i]
        gap = text[a.end : b.start].strip()
        lead = text[: a.start].rstrip()[-1:]
        if gap in ("到", "至", "-", "~", "—", "–", "～") and lead not in ("从", "由"):
            if a.kind in ("数值", b.kind):
                result[i - 1] = replace(a, bound="区间")
                result[i] = replace(b, bound="区间")
    return result


@dataclass(frozen=True)
class Clock:
    """A time of day. ``certain`` is False when 七点半 could be morning or evening."""

    minutes: int
    certain: bool
    start: int
    end: int
    text: str
    loose: bool = False
    """七点半左右、七点半之前：不是一个确切的时刻。"""

    def same(self, other: Clock) -> bool:
        gap = self.minutes - other.minutes
        return not gap or (not (self.certain and other.certain) and gap % 720 == 0)

    def render(self) -> str:
        hour = f"{self.minutes // 60:02d}" if self.certain else str(self.minutes // 60)
        return f"{hour}:{self.minutes % 60:02d}"


_TENS = r"[二三四五]?十[一二三四五六七八九]?"
# 今明昨每 stay outside the match: 昨早 and 明早 are different facts even at the same hour.
_CLOCK = re.compile(
    rf"""
    (?P<period>凌晨|清晨|清早|早晨|早上|上午|(?<=[今明昨每当])早|中午|正午|午后|下午|傍晚
        |晚上|晚间|(?<=[今明昨每当])晚|深夜|夜里|夜间|半夜)?\s*
    (?<![\d:.零〇一二两三四五六七八九十百千万亿第])
    (?:
      (?P<h24>[01]?\d|2[0-4])\s*:\s*(?P<m24>[0-5]\d)(?![\d:]|\.\d)
    | (?P<hour>2[0-4]|[01]?\d|二十[一二三四]?|十[一二三四五六七八九]?|[零〇一二两三四五六七八九])\s*
      (?:点|时(?![间长候代期速段刻区差]))
      (?: (?P<word>半(?![个小天年])|整|钟|一刻|三刻)
        | (?P<minute>[0-5]?\d|{_TENS}|[零〇][一二三四五六七八九]|[一二三四五六七八九])\s*(?P<unit>分(?![之钟]))?
      )?
      (?![\d零〇一二两三四五六七八九十百千万亿%])
    )
    """,
    re.X,
)
_WHEN = re.compile(r"(?:[于在从自至到]|时间[为是:]?|时刻[为是:]?|定[在为]|\d\s*[-~—–])\s*$")
_THEN = re.compile(
    r"\s*(?:$|[，。,;；、!！]|准时|正式|左右|[前后]|[之以][前后]|[-~—–至到]|[开出发起抵结集截关闭播])"
)
_SCORE = re.compile(r"(?:比分|比例|比率|画幅|经文|以|》)[是为:]?\s*$")
_NEAR = re.compile(r"(?:不到|不足|没到|未到|超过|过了?|[早晚]于|最[早晚])\s*$")
_LOOSE = re.compile(r"\s*(?:左右|上下|许|多|[前后]|[之以过][前后])")


def _hour(hour: int, period: str) -> tuple[int, bool]:
    """24-hour value and whether the half of the day is known."""
    if hour > 12 or not hour:
        return hour % 24, True
    if not period:
        return hour, False
    if period in ("下午", "午后", "傍晚"):
        return hour % 12 + 12, True
    if period in ("中午", "正午"):
        return (hour if hour > 9 else hour + 12), True
    if "晚" in period or "夜" in period:
        return (hour % 12 if hour in (12, 1, 2, 3, 4) else hour + 12), True
    return (0 if hour == 12 and period == "凌晨" else hour), True


def clocks(text: str) -> list[Clock]:
    """Times of day. 比分 21:15、经文 18:20、三点建议、八点五分 without a cue are left alone."""
    folded, where = _fold(text)
    found = []
    for m in _CLOCK.finditer(folded):
        period, before, after = m["period"] or "", folded[: m.start()], folded[m.end() :]
        if m["h24"]:
            hour, minute = int(m["h24"]), int(m["m24"])
            padded = m["h24"].startswith("0")
            if _SCORE.search(before) or re.match(
                r"\s*(?:获?胜|击败|战胜|领先|落后|比|经文)", after
            ):
                continue
            clear = period or padded or hour > 12
            if not (clear or _WHEN.search(before) or _THEN.match(after)):
                continue
        else:
            hour, raw = int(number(m["hour"])), m["minute"]
            minute = {"半": 30, "一刻": 15, "三刻": 45}.get(m["word"], 0)
            if raw:
                minute = int(number(raw.lstrip("零〇") or "零"))
                # 评分八点五分 is 8.5 points, so a lone digit needs 早上 or 晚上 in front.
                if not period and (len(raw) == 1 or not (m["unit"] or _THEN.match(after))):
                    continue
                if not m["unit"] and len(raw) == 1:
                    continue
            elif not (period or m["word"] or (hour > 12 and "时" in m[0])):
                continue  # 有三点建议、下跌 20 点；但“20 时”只能是时刻
            padded = m["hour"].startswith("0")
        if hour == 24 and minute:
            continue
        # 下午02:30 仍是 14:30：写明了早晚就以它为准，前导零只在没写时说明是 24 小时制。
        value, certain = (hour, True) if padded and not period else _hour(hour, period)
        start, end = where[m.start()], where[m.end() - 1] + 1
        while text[start].isspace():
            start += 1
        loose = bool(_LOOSE.match(after) or _ABOUT.search(before) or _NEAR.search(before))
        found.append(Clock(value * 60 + minute, certain, start, end, text[start:end], loose))
    return found


def mask_clocks(text: str) -> str:
    """Hide times of day behind a private character, keeping every offset."""
    for c in clocks(text):
        text = text[: c.start] + "\ue000" * (c.end - c.start) + text[c.end :]
    return text


def plain(text: str) -> str:
    """Width and spacing folded, case kept. 1 MW and 1 mW must stay different."""
    text = unicodedata.normalize("NFKC", text).strip()
    text = re.sub(r"(?<=[A-Za-z0-9])\s+(?=[A-Za-z0-9])", "\0", text)
    return re.sub(r"\s+", "", text).replace("\0", " ").rstrip("。.!！")


RISE = "提升|提高|增加|上升|上涨|增长"
FALL = "下降|降低|减少|下跌|下滑"


def signed(text: str) -> list[Quantity]:
    """Quantities with the direction folded into the sign: 下降 3% becomes -3%."""
    result = []
    for q in parse(text):
        way = re.search(rf"({RISE}|{FALL})了?\s*$", text[: q.start])
        falling = way and way[1] in FALL.split("|")
        result.append(replace(q, value=-q.value) if falling else q)
    return result


SCOPE_WORDS = re.compile("[比较]上年(?:末|底)|同比|[比较]上年|环比|年末|年底|全年")


def scope_order(text: str) -> list[str]:
    """Scope words in reading order, needed when one sentence mixes several of them."""
    same = {"较上年末": "比上年末", "比上年底": "比上年末", "较上年底": "比上年末"}
    same |= {"同比": "比上年", "较上年": "比上年", "年底": "年末"}
    return [same.get(w, w) for w in SCOPE_WORDS.findall(text)]


def scope(text: str) -> tuple[str, str]:
    """(observation period, comparison base) named by a sentence, '' when it does not say."""
    base = ""
    for name, words in (
        ("上年末", "[比较]上年(?:末|底)"),
        ("上年", "同比|[比较]上年(?:同期)?"),
        ("环比", "环比|[比较]上(?:月|季度|周)"),
    ):
        if re.search(words, text):
            base = name
            text = re.sub(words, "", text)
            break
    return "年末" if re.search("年末|年底", text) else "全年" if "全年" in text else "", base


def skeleton(text: str) -> tuple[str, list[Quantity]]:
    """Text with every measured value masked, plus those values.

    Dates stay in the frame because they say which fact is meant, not what was measured.
    “增长 3%”与“下降 3%”共用一个框架，方向记在数值的正负号里。
    全年、年末和比较基期也被移出框架，由 ``scope`` 单独比较。
    """
    out, kept, last = [], [], 0
    for q in signed(text):
        lead = text[last : q.start]
        if q.kind in ("年份", "日期"):
            out += [lead, f"⟨{q.kind}{show(q.value)}⟩"]
        else:
            mark = "计数" if "计数" in q.kind else q.kind
            if way := re.search(rf"({RISE}|{FALL})了?\s*$", lead):
                lead, mark = lead[: way.start()], "变动" + mark
            kept.append(q)
            out += [lead, f"⟨{mark}⟩"]
        last = q.end
    out.append(text[last:])
    frame = re.sub(r"[，。,!；;、“”\"'‘’《》()（）]", "", plain("".join(out)))
    frame = re.sub("[比较]上年(?:末|底|同期)?|同比|环比", "", frame)
    frame = re.sub(r"(⟨年份\d+⟩)[年末底]?", r"\1", frame)
    frame = re.sub(r"(?<![不非未并])(?:达到|达|为|是)(?=⟨)", "", frame)
    frame = re.sub("\ue000+", "⟨时刻⟩", frame)
    return re.sub("了|一共|总共|共|初步核算|其中|全年|年末|年底", "", frame), kept


def canonical(text: str) -> set[str]:
    """Dimension-aware keys for matching numbers across script, speech and screen."""
    return {
        ("计数" if q.kind.startswith("计数") else q.kind) + ":" + show(q.value, 6)
        for q in parse(text)
        if q.kind not in ("年份", "日期", "数值")
    }
