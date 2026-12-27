"""Build the two-hop calibration set: python -m bench.lookup

口播只说“东河站的采样间隔”，资料先给出“东河站的设备编号为 KX-203”，参数写在另一页的 KX-203 条目下，
周围有几十个相近编号。只检索一次通常拿不到参数，用来检验补查工具到底有没有用。
材料由模板生成，标签由构造决定，只说明工具机制，不代表真实文档上的准确率。

``lookup-test.json`` 不由这里生成。它由另一个模型在没有看过判定代码和本文件的情况下出题，换了主题和句式。
"""

import json
import random

from voicecheck.config import ROOT

SEED = 20261226
BATCHES = (2, 10)  # claims per label, 36 entities in all
TOPICS = [
    dict(
        title="监测设备台账",
        intro="本台账登记各监测站在用设备，设备参数见附表。",
        link="{name}监测站在用设备的编号为 {code}。",
        names="东河 西岭 南湾 北桥 青溪 白塔 石门 柳林 平川 云台 长堤 古渡".split(),
        prefix="KX",
        specs=[("采样间隔", "秒", (5, 95)), ("额定功率", "瓦", (12, 180))],
        claim="{name}监测站在用设备的{spec}为{value}{unit}。",
        absent="{name}监测站在用设备的采购价格为{value}元。",
    ),
    dict(
        title="实训课程排期",
        intro="本学期实训课程安排如下，教室情况见附录。",
        link="{name}课程使用的教室编号为 {code}。",
        names="焊接 钣金 电工 数控 测绘 陶艺 烘焙 剪辑 摄影 木工 印刷 缝纫".split(),
        prefix="RM",
        specs=[("可容纳人数", "人", (18, 96)), ("使用面积", "米", (40, 160))],
        claim="{name}课程所用教室的{spec}为{value}{unit}。",
        absent="{name}课程所用教室的空调功率为{value}瓦。",
    ),
    dict(
        title="灯具选型清单",
        intro="各展区灯具已完成选型，灯具参数见附件。",
        link="{name}展区选用的灯具型号为 {code}。",
        names="陶瓷 青铜 书画 玉器 织绣 钱币 漆器 家具 石刻 善本 民俗 兵器".split(),
        prefix="LD",
        specs=[("额定功率", "瓦", (6, 75)), ("设计寿命", "小时", (8000, 60000))],
        claim="{name}展区所用灯具的{spec}为{value}{unit}。",
        absent="{name}展区所用灯具的重量为{value}克。",
    ),
]


def document(topic, rng):
    numbers = rng.sample(range(100, 999), 60)
    codes = [f"{topic['prefix']}-{n}" for n in numbers]
    owned = dict(zip(topic["names"], codes))
    values = {c: [rng.randrange(*limits) for _, _, limits in topic["specs"]] for c in codes}
    pages = [[topic["intro"]], [], []]
    pages[0] += [topic["link"].format(name=n, code=c) for n, c in owned.items()]
    listed = codes[:]
    rng.shuffle(listed)
    for c in listed:
        for (spec, unit, _), value in zip(topic["specs"], values[c]):
            pages[1 + (listed.index(c) > 29)].append(f"{c} 的{spec}为 {value} {unit}。")
    docs = [
        dict(source=topic["title"], doc=0, page=p, quote=q)
        for p, page in enumerate(pages, 1)
        for q in page
    ]
    return docs, owned, values


def build():
    rng = random.Random(SEED)
    built = [(t, *document(t, rng)) for t in TOPICS]
    # Each entity is asked about once.
    pool = [(i, name) for i, (_, _, owned, _) in enumerate(built) for name in owned]
    rng.shuffle(pool)
    cases = []
    for size in BATCHES:
        items = []
        for label in ("支持", "矛盾", "证据不足"):
            for n in range(size):
                i, name = pool.pop()
                topic, docs, owned, values = built[i]
                code, pick = owned[name], n % 2
                spec, unit, limits = topic["specs"][pick]
                value = values[code][pick]
                keys = {d["quote"]: k for k, d in enumerate(docs, 1)}
                gold = [
                    keys[topic["link"].format(name=name, code=code)],
                    keys[f"{code} 的{spec}为 {value} {unit}。"],
                ]
                if label == "矛盾":
                    value = rng.choice([v[pick] for v in values.values() if v[pick] != value])
                form = topic["absent"] if label == "证据不足" else topic["claim"]
                text = form.format(name=name, spec=spec, unit=unit, value=value)
                items.append(
                    dict(doc=i, text=text, label=label, gold=[] if label == "证据不足" else gold)
                )
        rng.shuffle(items)
        cases += items
    path = ROOT / "bench/lookup-calib.json"
    data = dict(docs=[b[1] for b in built], cases=cases)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(path.name, len(cases), "claims,", [len(b[1]) for b in built], "passages")


if __name__ == "__main__":
    build()
