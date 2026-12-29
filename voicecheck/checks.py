"""Deterministic checks for quantities and evidence scope. Every rule may abstain.

一条错句被程序说成“有依据”，比交给模型判断糟糕得多。凡是对象、口径、时间或语气有一处拿不准，这里都返回 None。
"""

import re
from fractions import Fraction

from .quantity import (
    FALL,
    RISE,
    Clock,
    Quantity,
    clocks,
    mask_clocks,
    parse,
    plain,
    scope,
    scope_order,
    show,
    signed,
    skeleton,
)
from .retrieval import identifiers, normalize

SCOPES = [
    ("室内", "室外"),
    ("线上", "线下"),
    ("工作日", "周末"),
    ("改版前", "改版后"),
    ("实验组", "对照组"),
    ("城市", "农村"),
]
UP = "提升|提高|增加|上升|增长|高|多|长|重"
DOWN = "下降|降低|减少|低|少|短|轻"
CHANGE = re.compile(rf"({UP}|{DOWN})(?:了|出)?\s*$")
VERSUS = re.compile(
    r"相较于|相较|相比于|相比|(?<![占环同百分对])比(?![例重分率较])|(?<!比)较(?!为|大|小)"
)
WITH = re.compile(r"(?:与|和|跟|同|相较于|相比于)(.{2,12}?)(?:相比|比较|对比)?[，,](.+)")
CONTEXT = re.compile(
    r"去年|今年|明年|上年|[上下]半年|[一二三四1-4]季度|[上下]午|(?:周|星期)[一二三四五六日天]|"
    r"第[一二三四五六七八九十\d]+[轮次批期天周阶]|[初复]测|首轮|末轮|平日|假日|[白夜]间|"
    r"(?<!\d)\d{1,2}[日号]|年末|年底|全年|累计|当期"
)
# Sentences that do not state a plain fact: negated, planned, conditional, corrected or asked.
HEDGED = re.compile(
    "不是|并非|不再|不会|尚未|未能|未达|未必|没有|没能|预计|预测|预估|计划|目标|拟|有望|可能|或许|"
    "若|如果|假如|倘|假设|示例|样例|举例|虚构|更正|修正|订正|修订|勘误|误报|有误|作废|失效|核实|复核|核定|(?:实际|实|应|现|改|调整|更新)[为是]|而非|传闻|据传|[?？]|(?<!扣)除.{1,12}?(?:外|之外)"
)
# Leaving one of these out, or adding one, changes what a figure means.
QUALIFIER = re.compile(
    "平均|人均|户均|累计|当期|名义|实际|总|净|最|中位|增|减|升|降|涨|跌|负|同比|环比"
)
SHARED = re.compile("分别|合计|共计|各|(?<![平人户])均|以及|[、和与及]")
OPENING = re.compile(
    "(?:经?初步(?:核算|测算)|其中|据统计|数据显示|分.{1,8}看|按.{1,12}(?:分|看|统计))$"
)
# A trailing clause that narrows the first one: “参与者 100 人，仅统计完成随访者”.
LIMITING = re.compile("仅|只[统计包含]|限于|不含|不包括|不计|剔除|口径|(?<!平)均为|以上|以下为")
CLAUSE = re.compile(r"[，；。;]|,(?!\d{3})")
IGNORED = ("年份", "日期", "数值")
FILLER = "[的了在为是有共达到其则，,。；;（）()]"
OPPOSITE = dict(
    [("增长", "下降"), ("增加", "减少"), ("提高", "降低"), ("提升", "下降"), ("上涨", "下跌")]
    + [("下降", "增长"), ("减少", "增加"), ("降低", "提高"), ("下跌", "上涨")]
)


def scoped(claim, hits, docs):
    result = []
    c = normalize(claim)
    for k in hits:
        text = normalize(docs[k - 1]["quote"])
        discard = False
        for x, y in SCOPES:
            if (x in c) ^ (y in c):
                right, wrong = (x, y) if x in c else (y, x)
                if (
                    wrong in text
                    and right not in text
                    and any(right in normalize(docs[n - 1]["quote"]) for n in hits)
                ):
                    if not re.search("相较|比|提升|降低|变化|增加|下降|减少|增长|改版|从.+到", c):
                        discard = True
        groups = set(re.findall(r"[a-z]组", c))
        found = set(re.findall(r"[a-z]组", text))
        if (
            len(groups) == 1
            and found
            and groups.isdisjoint(found)
            and any(next(iter(groups)) in normalize(docs[n - 1]["quote"]) for n in hits)
            and not re.search("[a-z][、和与]", c + text)
        ):
            discard = True
        if not discard:
            result.append(k)
    return result


def arms(claim_side: str, reference_side: str) -> tuple[str, str] | None:
    """Find the two things being compared by aligning both sides of 比.

    “乙方案的转化率比甲方案”中，与“甲方案”只差一处的片段是“乙方案”。
    不依赖预先列出的分组名，对不齐就返回 None。
    """
    best = None
    for size in range(2, min(7, len(reference_side)) + 1):
        reference = reference_side[:size]
        if reference in claim_side:
            continue
        for at in range(len(claim_side) - size + 1):
            window = claim_side[at : at + size]
            same = [a == b for a, b in zip(window, reference)]
            if not (same[0] or same[-1]) or "的" in window + reference:
                continue
            score = (sum(same) / size, size)
            if sum(same) * 3 >= size and (best is None or score > best[0]):
                best = (score, window, reference)
    return best and best[1:]


def context(text):
    """Time, place and round that a value belongs to."""
    found = {f"{q.kind}{show(q.value)}" for q in parse(text) if q.kind in ("年份", "日期")}
    found |= set(CONTEXT.findall(text))
    return found | {word for pair in SCOPES for word in pair if word in text}


def origin(doc):
    """Years named by the file itself. 年报正文常只写“全年”，年份只出现在标题里。"""
    return {q.value for q in parse(doc["source"]) if q.kind == "年份"}


def annual(doc):
    """2024 年报 covers the whole year, 2024 年一季度报告 does not."""
    return bool(origin(doc)) and not re.search(r"季|月|半年|[Qq]\d|[Hh][12]|周|日", doc["source"])


def _covers(words, text):
    """Every content character of the claim has to be backed by the quote."""
    return all(c in text for c in re.sub(FILLER, "", words))


def _rest(text, *words):
    """What a clause says besides the arm, the metric and filler."""
    for word in words[:1]:
        text = text.replace(word, "", 1)
    letters = "".join(words[1:])
    return "".join(c for c in re.sub(FILLER, "", text) if c not in letters)


def _operand(arm, other, metric, wanted, year, asked, ids, docs):
    """The only value in the evidence that belongs to this arm and metric, or None.

    Returns (quantity, passage, context, how the clause words it, whether it names the metric).
    """
    rows = []
    for i in ids:
        doc = docs[i - 1]
        quote = re.sub(r"\s", "", doc["quote"])
        folded = quote.lower()
        if arm not in folded or not _covers(metric, folded):
            continue
        if HEDGED.search(quote) or LIMITING.search(quote):
            continue
        if year and origin(doc) and year != origin(doc):
            continue
        named = [k for k in (folded.find(arm), folded.find(other)) if k >= 0]
        shared = context(folded[: min(named)])
        for q in parse(quote):
            if q.bound or not wanted(q):
                continue
            mine, theirs = folded.rfind(arm, 0, q.start), folded.rfind(other, 0, q.start)
            if mine < 0 or theirs > mine:
                continue
            cuts = [0] + [m.end() for m in CLAUSE.finditer(folded)] + [len(folded)]
            opening = max(c for c in cuts if c <= mine)
            local = max(c for c in cuts if c <= q.start)
            closing = min(c for c in cuts if c >= q.end)
            between = folded[mine + len(arm) : q.start]
            if SHARED.search(folded[opening:mine]) or SHARED.search(between):
                continue  # B 组和 C 组分别为 120、150：说不清哪个数属于谁
            clause = folded[local : q.start] + folded[q.end : closing]
            if metric:
                # 室内 B 组发出 1000 包，……，送达率 92%：对象在句首，指标紧挨着数值。
                start = folded[opening : min(c for c in cuts if c > mine)]
                stated = _covers(metric[-2:], clause) and _covers(metric, start + clause)
                rest = _rest(clause, arm, metric)
            else:
                # The arm is the full indicator name and must sit right next to its value.
                stated, rest = True, folded[mine + len(arm) : q.start] + folded[q.end : closing]
                rest = re.sub(FILLER, "", rest)
                if rest:
                    continue
            where = context(folded[opening:closing]) or shared
            if not any(tag.startswith("年份") for tag in where):
                where |= {f"年份{show(y)}" for y in origin(doc)}
            lead = re.sub(FILLER, "", folded[opening:mine])
            if annual(doc):  # 年报里“全年”是默认口径，写不写意思相同
                where, lead = where - {"全年"}, lead.replace("全年", "")
            if not asked <= where:
                continue
            rows.append((q, i, where - context(arm) - context(other), (lead, rest), stated))
    if metric and any(r[4] for r in rows):
        rows = [r for r in rows if r[4]]
    if len({(r[0].value, r[0].kind) for r in rows}) != 1:
        return None
    return rows[0]


def _parallel(one, two):
    """Both values must be worded alike, or the later one must inherit its wording."""
    (_, i, here, (lead1, rest1), stated1), (_, j, there, (lead2, rest2), stated2) = one, two
    if here != there or not (stated1 or stated2):
        return False
    if QUALIFIER.search(rest1 + rest2):
        return False  # 平均收入与收入、环比与同比，不能直接相减
    if i == j and not (stated1 and stated2):
        return not (rest2 if stated1 else rest1)
    return rest1 == rest2 and (i == j or lead1 == lead2)


def comparison(claim):
    """(arm, reference arm) named by the claim, used to notice a missing operand."""
    sides = _sides(re.sub(r"[\s。.!！]", "", claim).lower())
    return sides and sides[:2]


def _sides(subject: str) -> tuple[str, str, str] | None:
    """(arm, reference arm, metric) of a comparative clause."""
    if m := WITH.match(subject):
        left, right = m[2], m[1]
    elif m := VERSUS.search(subject):
        left, right = subject[: m.start()], subject[m.end() :]
    elif m := re.search(r"([一-鿿]{2})(?:之|以)?后", subject):
        # 改造后能耗降低 20%：对照隐含为“改造前”。
        rest = subject.replace(m[0], "")
        return m[0], m[1] + "前", rest.strip("的，,")
    else:
        return None
    left, right = left.strip("，,的"), right.strip("，,的")
    named = re.sub(r"^(?:\d{4}年)?(?:全年|年末)?", "", left)
    if len(right) > 3 and named != right and named[-2:] == right[-2:]:
        # “甲产量比乙产量多”：两边都是完整的指标名。
        return named, right, left[: len(left) - len(named)]
    found = arms(left, right)
    if not found:
        return None
    arm, reference = found
    metric = (left.replace(arm, "", 1) + right.replace(reference, "", 1)).replace("的", "")
    return arm, reference, metric.strip("，,")


def compare_change(claim, ids, docs):
    """Recompute a stated difference from two uniquely identified operands, else None."""
    stated = [q for q in parse(claim) if q.kind not in ("年份", "日期")]
    if len(stated) != 1 or stated[0].bound or HEDGED.search(claim):
        return None
    q = stated[0]
    # Anything left after the number would be endorsed without having been checked.
    if re.sub(r"[\s，。,.!！]", "", claim[q.end :]):
        return None
    before = claim[: q.start]
    change = None
    if q.kind == "倍数":
        m = re.match(r"(.+?)(?:是|为|达到)(.+?)的?$", re.sub(r"\s", "", before).lower())
        # “X 是 Y 的两倍” reads like “X 比 Y”.
        sides = m and _sides(m[1] + "比" + m[2])
    elif change := CHANGE.search(before):
        sides = _sides(re.sub(r"\s", "", before[: change.start()]).lower())
    else:
        return None
    if not sides:
        return None
    arm, reference, metric = sides
    asked = context(metric + arm + reference) - context(arm) - context(reference) - {"全年"}
    years = {e.value for e in parse(claim) if e.kind == "年份"}
    year = years if len(years) == 1 else None
    metric = re.sub(r"\d{4}年", "", metric)
    for tag in asked:
        metric = metric.replace(tag, "")

    rate = bool(re.search("率|占比|比例|比重", arm + metric))
    if q.kind == "百分点" or (q.kind in ("百分比", "倍数") and rate):
        attempts = [lambda e: e.kind == "百分比"]
    elif q.kind in ("百分比", "倍数"):
        # 20℃ is not twice as hot as 10℃.
        banned = IGNORED + ("百分比", "百分点", "倍数", "周期", "温度", "度")
        attempts = [lambda e: e.kind not in banned, lambda e: e.kind == "百分比"]
    else:
        attempts = [q.same_kind]
    for wanted in attempts:
        one = _operand(arm, reference, metric, wanted, year, asked, ids, docs)
        two = _operand(reference, arm, metric, wanted, year, asked, ids, docs)
        if one and two:
            break
    else:
        return None
    (a, i, *_), (b, j, *_) = one, two
    if docs[i - 1]["doc"] != docs[j - 1]["doc"] or not a.same_kind(b):
        return None
    if not _parallel(one, two):
        return None
    evidence = list(dict.fromkeys([j, i]))
    if q.kind == "倍数":
        return _judge_multiple(claim, q, a, b, evidence)
    return _judge_change(claim, q, change, a, b, evidence)


def _close(stated: Quantity, actual: Fraction) -> bool:
    """Equal at the precision the narrator chose to say, but never off by more than 3%."""
    gap = abs(stated.value - actual)
    step = stated.factor * Fraction(1, 2 * 10**stated.decimals)
    return gap <= step and gap <= abs(actual) * Fraction(3, 100)


def _verdict(okay, ids, reason, suggestion):
    return dict(
        label="支持" if okay else "矛盾",
        ids=ids,
        reason=reason,
        suggestion="" if okay else suggestion,
    )


def _judge_multiple(claim, q, a, b, ids):
    if b.value <= 0 or a.value <= 0:
        return None
    ratio = a.value / b.value
    reason = f"{a.text} ÷ {b.text} = {show(ratio, 2)} 倍。"
    fixed = claim[: q.start] + f"{show(ratio, 2)} 倍" + claim[q.end :]
    # “两倍” said without 约 should really be two, not 2.06.
    okay = _close(q, ratio) and (q.decimals or abs(ratio - q.value) <= Fraction(1, 100))
    return _verdict(okay, ids, reason, fixed)


def _judge_change(claim, q: Quantity, change, a: Quantity, b: Quantity, ids):
    delta = a.value - b.value
    percent = a.kind == "百分比"
    if q.kind == "百分比":
        if b.value <= 0:
            return None
        actual = 100 * delta / b.value
    else:
        actual = delta
    rising = change[1] in UP.split("|")
    okay = _close(q, actual if rising else -actual) and delta != 0

    gap = f"{show(abs(delta))} 个百分点" if percent else a.render(abs(delta))
    reason = f"从 {b.text} 到 {a.text}，相差 {gap}"
    if b.value > 0:
        relative = show(100 * abs(delta) / b.value, 2)
        reason += f"，相对{'增长' if delta >= 0 else '下降'} {relative}%"
    if okay and abs(actual) != q.value:
        reason += "，口播已取整"
    if not delta:
        return _verdict(False, ids, f"两者均为 {a.text}，没有差异。", "")
    word = "高" if delta > 0 else "低"
    if not percent:
        plain_word = change[1] if rising == (delta > 0) else ("多" if delta > 0 else "少")
        word = plain_word + ("了" if len(plain_word) > 1 else "")
        gap = f"{show(abs(actual), 1)}%" if q.kind == "百分比" else q.render(abs(delta))
    fixed = claim[: change.start()] + f"{word} {gap}" + claim[q.end :]
    return _verdict(okay, ids, reason + "。", fixed.replace("相较", "比").replace("相比", "比"))


def statements(quote):
    """Self-contained statements inside one passage.

    “甲产量 5 万吨，增长 3%”说了两件事，第二件省略了主语，需要补回来再比较。
    """
    clauses = [c for c in CLAUSE.split(quote.strip("。 ")) if c.strip()]
    while len(clauses) > 1 and OPENING.match(clauses[0]):
        clauses.pop(0)
    first, *rest = clauses or [quote]
    opening = parse(first)
    if not opening or LIMITING.search("".join(rest)):
        return [quote]  # A condition, topic or restriction that must not be dropped.
    result = [quote, first]
    subject = re.sub("(?:达到|达|为|是)$", "", first[: opening[-1].start])
    for clause in rest:
        if re.match(rf"\s*(?:同比|环比|[比较]上年末?)?(?:{RISE}|{FALL})", clause) and subject:
            result.append(subject + clause)
        else:
            break
    return list(dict.fromkeys(result))


def _same_scope(claim, text, yearly):
    """Annual figures, year-end figures and comparison bases must not be mixed up.

    口播可以省略资料里写明的口径。口播多说出来的口径，资料必须也写了；
    年报里省略的“比上年”是唯一例外。
    """
    ours, theirs = scope_order(claim), scope_order(text)
    if max(len(set(ours)), len(set(theirs))) > 2 or len(set(ours) & {"比上年", "环比"}) > 1:
        return ours == theirs
    if len(set(ours) & {"全年", "年末"}) > 1:
        return ours == theirs
    (when, base), (period, against) = scope(claim), scope(text)
    if when != period and when and (period or when == "年末" or not yearly):
        return False
    return not base or base == against or (base == "上年" and not against and yearly)


OWNED = re.compile(
    r"(.{2,30}?)\s*(?:的?(?:编号|型号|代号)(?:为|是|：|:)?|配用|采用|使用|选用|配备|安装了?|装有)\s*"
)
GIVEN = re.compile(r"\s*(?:已?分配给|配给|用于|安装在|装在|归)(.{2,30})")


def linked(hits, docs):
    """Join “X 的设备编号为 KX-203” with the entries filed under KX-203.

    Yields (definition passage, entry passage, X, code). 只认唯一归属，一个编号被两处认领就不接。
    """
    owners, entries = {}, {}
    for k in hits:
        quote = docs[k - 1]["quote"].strip("。；; ")
        codes = identifiers(quote)
        at = quote.lower().find(codes[0]) if len(codes) == 1 else -1
        if at < 0 or HEDGED.search(quote):
            continue
        before, after = quote[:at], quote[at + len(codes[0]) :]
        named = not after and OWNED.fullmatch(before)
        given = not before.strip() and GIVEN.fullmatch(after)
        if named or given:
            owners.setdefault(codes[0], []).append((k, (named or given)[1].strip()))
        else:
            entries.setdefault(codes[0], []).append(k)
    for code, found in owners.items():
        if len(found) == 1:
            for j in entries.get(code, []):
                yield found[0][0], j, found[0][1], code


def _joined(hits, docs):
    """Passages with the code replaced by its owner, so they can be compared directly."""
    for k, j, subject, code in linked(hits, docs):
        doc = docs[j - 1]
        at = doc["quote"].lower().find(code)
        if doc["doc"] == docs[k - 1]["doc"] and not doc["quote"][:at].strip():
            rest = doc["quote"][at + len(code) :].strip()
            yield [k, j], dict(doc, quote=subject + ("" if rest.startswith("的") else "的") + rest)


def _points(a, b):
    """提高 0.84% 与提高 0.84 个百分点不是一回事，尽管句子其余部分完全相同。"""
    return {a.kind, b.kind} == {"百分比", "百分点"}


def _unify(frame):
    return frame.replace("变动百分点", "变动百分比")


def restated(claim, hits, docs):
    """Same statement, possibly with another unit, numeral system or direction.

    Returns False when passages with the same wording disagree with each other.
    """
    frame, said = skeleton(mask_clocks(claim))
    times = clocks(claim)
    if not (said or times) or HEDGED.search(claim) or len(re.sub("⟨.*?⟩", "", frame)) < 2:
        return None
    asked = {q.value for q in parse(claim) if q.kind == "年份"}
    verdicts = []
    passages = [([k], docs[k - 1]) for k in hits] + list(_joined(hits, docs))
    for ids, doc in passages:
        if HEDGED.search(doc["quote"]):
            continue
        years = origin(doc)
        for text in statements(doc["quote"]):
            other, found = skeleton(mask_clocks(text))
            expected = frame
            if years and "⟨年份" not in other:
                if asked and asked != years:
                    continue
                expected = re.sub(r"⟨年份\d+⟩", "", frame)
            if _unify(expected) != _unify(other) or len(said) != len(found):
                continue
            given = clocks(text)
            if len(times) != len(given) or not all(map(Clock.same, times, given)):
                continue  # 早上八点和下午两点可以各有一班，时刻不同不等于说错
            pairs = list(zip(said, found))
            if not _same_scope(claim, text, annual(doc)):
                continue
            if any(not (a.same_kind(b) or _points(a, b)) for a, b in pairs):
                continue
            wrong = [(a, b) for a, b in pairs if a.value != b.value or _points(a, b)]
            if any(a.bound != b.bound for a, b in pairs) or (
                wrong and any(a.bound for a, _ in pairs)
            ):
                continue  # “超过 100”与“超过 90”可以同时成立
            if not wrong:
                same = all(a.text == b.text for a, b in [*pairs, *zip(times, given)])
                reason = "与资料原文相符。" if same else "换算后与资料数值一致。"
                verdicts.append(_verdict(True, ids, reason, ""))
                break
            if len(wrong) == 1 and wrong[0][0].kind != "数值":
                verdicts.append(_correction(claim, ids, *wrong[0]))
                break
    # Passages with the same wording but different values: the claim is underspecified.
    if len({(v["label"], v["suggestion"]) for v in verdicts}) > 1:
        return False
    return verdicts[0] if verdicts else None


def _correction(claim, ids, a, b):
    start, text = a.start, b.text
    said, found = a.text, b.text
    if a.value * b.value < 0 and (way := re.search(rf"({RISE}|{FALL})(了?)\s*$", claim[: a.start])):
        start = way.start()
        word = OPPOSITE.get(way[1], "下降" if b.value < 0 else "增长")
        amount = re.sub("^(?:[-−]|负|零下)", "", b.text)  # 方向词已经表达了负号
        said, found = way[1] + said, word + amount
        text = word + way[2] + amount
    fixed = claim[:start] + text + claim[a.end :]
    return _verdict(False, ids, f"同一陈述在资料中为{found}，口播为{said}。", fixed)


def settle(claim, hits, docs):
    """A verdict that needs no model: the same sentence, a unit conversion or a recomputation."""
    same = restated(claim, hits, docs)
    if same is False:
        return None  # 两年的报告都有这句话，数值却不同
    exact = next((k for k in hits if plain(claim) == plain(docs[k - 1]["quote"])), None)
    if exact:
        return _verdict(True, [exact], "口播与原文逐字相符。", "")
    return same or compare_change(claim, hits, docs)


def _topic(text):
    words = re.sub(r"[^一-鿿]", " ", text)
    return {words[i : i + 2] for i in range(len(words) - 1) if " " not in words[i : i + 2]}


def related(claim, quote):
    """A citation that shares no wording and no number with the claim cannot support it."""
    numbers = {q.value for q in parse(claim)} & {q.value for q in parse(quote)}
    return bool(numbers or _topic(claim) & _topic(quote) or not _topic(claim))


def link_notes(claim, hits, docs):
    """Tell the model which coded entry belongs to the thing the claim talks about."""
    notes = []
    for k, j, subject, code in linked(hits, docs):
        words = _topic(subject)
        if words and len(words & _topic(claim)) * 2 >= len(words):
            notes.append(f"[{k}] 写明{subject}就是 {code.upper()}，所以 [{j}] 是它自己的参数")
    return notes[:4]


def number_notes(claim, hits, docs):
    """Calculator notes for the model, with provenance for each operand."""
    said = [q for q in parse(claim) if q.kind not in ("年份", "日期")]
    notes = [f"口播“{c.text}” = {c.render()}" for c in clocks(claim) if ":" not in plain(c.text)]
    if not said and not re.search("翻倍|翻一番|多数|少数|过半", claim):
        return notes
    for q in said:
        if q.kind not in ("数值", "周期") and not re.search(r"\d", q.text):
            notes.append(f"口播“{q.text}” = {q.render(q.value)}")
    facts = [
        (i, q) for i in hits[:10] for q in signed(docs[i - 1]["quote"]) if q.kind not in IGNORED
    ]
    for i, e in facts:
        for q in said:
            if e.same_kind(q) and e.factor != q.factor:
                notes.append(f"[{i}] {e.text} = {q.render(abs(e.value))}")
                break
    kinds = {q.kind for q in said}
    rate = "百分点" in kinds or re.search("率|占比|比例|比重", claim)
    if re.search(r"百分点|增|降|高|低|少|多|升|变化|差|相比|减|倍|翻|比(?![例重率])", claim):
        relative = kinds & {"百分点", "百分比", "倍数"}
        pool = [
            (i, e)
            for i, e in facts
            if e.kind not in ("周期", "百分点", "温度", "度")
            and not e.bound
            and (abs(e.value) > 2 or re.search(r"\d", e.text))  # 扫描一个标签
            and (relative or any(e.same_kind(q) for q in said))
        ]
        if rate and any(e.kind == "百分比" for _, e in pool):
            pool = [(i, e) for i, e in pool if e.kind == "百分比"]
        pairs = [
            (i, a, j, b)
            for n, (i, a) in enumerate(pool)
            for j, b in pool[n + 1 :]
            if a.value != b.value and a.same_kind(b)
        ]
        for i, a, j, b in pairs[:4]:
            percent = a.kind == "百分比"
            gap = abs(a.value - b.value)
            one, two = (("下降 " if e.value < 0 else "") + e.text for e in (a, b))
            line = f"[{i}] {one} 与 [{j}] {two} 相差 "
            line += f"{show(gap)} 个百分点" if percent else b.render(gap)
            if a.value > 0 and b.value > 0:
                there, back = 100 * (b.value / a.value - 1), 100 * (a.value / b.value - 1)
                line += f"，从 {a.text} 到 {b.text} 相对变化 {'+' * (there > 0)}{show(there, 2)}%"
                line += f"，反向 {'+' * (back > 0)}{show(back, 2)}%"
            notes.append(line)
    shares = {i for i, e in facts if e.kind == "百分比"}
    if re.search("占|率|比例|成|半|%|百分之|多数|少数", claim):
        for i in dict.fromkeys(i for i, _ in facts if i not in shares):
            # 男生 12 人、女生 8 人 are two parts, so a share needs wording that names the whole.
            if not re.search("其中|共|总|全部|有效|占", docs[i - 1]["quote"]):
                continue
            counts = [e for k, e in facts if k == i and e.kind.startswith("计数") and e.value > 0]
            pair = next(
                ((x, y) for x in counts for y in counts if x.value < y.value and x.same_kind(y)),
                None,
            )
            if pair:
                part, whole = pair
                notes.append(
                    f"[{i}] {part.text} ÷ {whole.text} = {show(100 * part.value / whole.value)}%"
                )
    products = [
        f"[{i}] {whole.text} × [{j}] {share.text} = {q.render(whole.value * share.value / 100)}"
        for q in said
        if q.kind.startswith("计数")
        for i, whole in facts
        if q.same_kind(whole) and i not in shares
        for j, share in facts
        if share.kind == "百分比"
        and share.value > 0
        and _topic(docs[i - 1]["quote"]) & _topic(docs[j - 1]["quote"])
    ]
    return list(dict.fromkeys(notes + products[:2]))[:8]


STATISTICS = [
    ("最大", "最高", "峰值"),
    ("最小", "最低"),
    ("平均", "均值"),
    ("中位",),
    ("方差", "标准差"),
    ("样本量",),
]
UNREAD = re.compile("[\\d一二两三四五六七八九十]\\s*[点时:：]")
CAUSAL = re.compile("造成|导致|必然|引起|完全是|归因|全靠|得益于|因为")
UNPROVEN = re.compile(
    "(?:无法|不能|未|尚不).{0,8}(?:确定|说明|证明|推断|明确|控制|排除).{0,12}(?:原因|因素|因果|影响|导致|变量)|"
    "(?:原因|因素|影响|变量).{0,10}(?:未控制|未排除|尚不明确|无法确定|未证明)"
)


ENDPOINT = re.compile(
    r"\s*[才就准时正式]*(?:开[门馆场业放始幕播]|营业|关[门闭]|闭[馆幕]|结束|打烊|停止|截止|收[工场])"
)


def _open(clock, given, claim, text):
    """08:20 至 22:00 开放，说中午十二点还开着并没有错，说八点半才开门就错了。"""
    if ENDPOINT.match(claim[clock.end :]):
        return False
    for a, b in zip(given, given[1:]):
        if re.fullmatch(r"\s*[-~—–至到]+\s*", text[a.end : b.start]):
            length = (b.minutes - a.minutes) % 1440
            options = [clock.minutes] + [clock.minutes + 720] * (not clock.certain)
            if any((m - a.minutes) % 1440 <= length for m in options):
                return True
    return False


def review(claim, action, hits, docs):
    """Veto a model verdict whose own citations do not carry it. Never upgrades a verdict."""

    def missing(message):
        return dict(label="证据不足", ids=[], reason=message, suggestion="")

    if action["label"] == "证据不足":
        return action
    cited = " ".join(docs[k - 1]["quote"] for k in action["ids"])
    named = {word for group in STATISTICS for word in group if word in cited}
    for group in STATISTICS:
        if any(w in claim for w in group) and named and not named & set(group):
            return missing("引用的资料给出的是另一种统计量，不能以它代替口播所说的统计量。")
    if CAUSAL.search(claim):
        topic = _topic(claim)
        for k in hits:
            quote = docs[k - 1]["quote"]
            if UNPROVEN.search(quote) and (k in action["ids"] or len(topic & _topic(quote)) >= 2):
                return missing("资料说明存在未排除的影响因素，无法据此确定单一原因。")
    years = {q.value for q in parse(claim) if q.kind == "年份"}
    known = {q.value for q in parse(cited) if q.kind == "年份"}
    for k in action["ids"]:
        known |= origin(docs[k - 1])
    if years and known and not years & known:
        return missing("引用的资料没有覆盖口播所说的年份，不能据此判断对错。")
    given = clocks(cited)
    # 资料给了时长时，口播的时刻可能是推算出来的；还有没认出的时刻时，也不能断定对不上。
    derived = any(q.kind == "时长" for q in parse(cited)) or UNREAD.search(mask_clocks(cited))
    if action["label"] == "支持" and given and not derived:
        for c in clocks(claim):
            if (
                not c.loose
                and not any(c.same(g) for g in given)
                and not _open(c, given, claim, cited)
            ):
                written = "、".join(dict.fromkeys(g.text for g in given[:3]))
                return missing(f"资料写的是 {written}，口播说的是{c.text}，时刻对不上，请核对。")
    return action
