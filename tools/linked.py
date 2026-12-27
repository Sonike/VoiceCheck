"""Reproduce the separate development example of a cross-page asset lookup."""

import json

from voicecheck.agent import Auditor
from voicecheck.config import ROOT as root
from voicecheck.inputs import extract, parse_script
from voicecheck.retrieval import Index

base = root / "examples/linked"
path = base / "水文监测设备交接表.json"
idx = Index(extract(path, path.name))
agent = Auditor(idx)
_, rows = parse_script((base / "口播.txt").read_text())
for row in rows:
    row.update(agent.run(row["text"]))
    print(
        row["text"],
        row["label"],
        row["reason"][:100],
        [e["key"] for e in row["evidence"]],
        [t["tool"] for t in row["trace"]],
        flush=True,
    )
out = root / ".runs/linked.json"
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")
