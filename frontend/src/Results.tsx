import React, { useEffect, useState } from "react";
import { ChevronRight } from "lucide-react";
import { api, cls, label } from "./types";
import type { Bench } from "./types";
import { Dialog } from "./Shared";

type Report = Omit<Bench, "rows">;
const sets: Record<string, string> = {
  "cfever-test": "第三方标注",
  "bulletin-test": "真实公报",
  "lookup-test": "两跳查找",
  holdout: "原留出集",
  transfer: "迭代集",
  dev: "开发集",
};
const notes: Record<string, string> = {
  "cfever-test": "CFEVER 论文作者人工标注 · 每句 5 份资料",
  "bulletin-test": "国家统计局两年公报 · 标签由数值变换决定",
  "lookup-test": "模拟台账 · 需按编号查第二处",
};
const methods: Record<string, string> = {
  agent: "完整方案",
  rag: "单次 RAG",
  "rag-recheck": "RAG + 复核",
  direct: "单次全文判断",
  literal: "逐字匹配",
  "agent-rules": "程序核算",
  "agent-recheck": "独立复核",
  "agent-tools": "补查工具",
  "agent-dense": "向量检索",
};
const accuracy = (v: Report) => (100 * v.metrics.correct) / v.metrics.total;
function gap(a?: Report, b?: Report) {
  if (!a || !b || a.model !== b.model || a.metrics.total !== b.metrics.total)
    return "—";
  const d = accuracy(a) - accuracy(b);
  return (d > 0 ? "+" : "") + d.toFixed(1) + " 个百分点";
}
const seconds = (ms: number) =>
  ms < 100 ? "不到 0.1 秒" : (ms / 1000).toFixed(1) + " 秒";
function errors(v: Report) {
  const m = v.metrics;
  return m.false_support ?? m.confusion[1][0] + m.confusion[2][0];
}
function Overview({
  name,
  data,
  select,
}: {
  name: string;
  data: Report[];
  select: (v: Report) => void;
}) {
  const get = (method: string) =>
    data.find((v) => v.dataset === name && v.method === method);
  const agent = get("agent"),
    rag = get("rag");
  return (
    <section className="paper comparison">
      <div className="flex justify-between items-center">
        <h2>{sets[name]}</h2>
        <b className="accent">{gap(agent, rag)}</b>
      </div>
      <p className="small">{notes[name]}</p>
      {["agent", "rag-recheck", "rag"].map((method) => {
        const v = get(method);
        if (!v)
          return (
            <p key={method} className="small my-4">
              {methods[method]} · 暂无记录
            </p>
          );
        const m = v.metrics;
        return (
          <button className="score" onClick={() => select(v)} key={method}>
            <span>
              {methods[method]}{" "}
              <small>
                {m.correct}/{m.total}
              </small>
            </span>
            <strong>{accuracy(v).toFixed(1)}%</strong>
            <span>
              误判支持 <b>{errors(v)}</b> 条
            </span>
            <i>
              <i style={{ width: accuracy(v) + "%" }} />
            </i>
            <small>
              {m.ci95
                ? m.ci95.map((n) => (n * 100).toFixed(1) + "%").join(" – ")
                : "区间未记录"}
            </small>
          </button>
        );
      })}
    </section>
  );
}

export default function Results() {
  const [reports, set] = useState<Report[]>([]),
    [source, choose] = useState(""),
    [method, switchTo] = useState("agent");
  const [message, notify] = useState("正在读取评测记录…");
  useEffect(() => {
    api<Report[]>("bench")
      .then((list) => {
        const visible = list.filter((v) => Object.hasOwn(sets, v.dataset));
        set(visible);
        choose(
          Object.keys(sets).find((k) => visible.some((v) => v.dataset === k)) ||
            "",
        );
        notify("暂无评测记录");
      })
      .catch((e) => notify(e.message));
  }, []);
  const values = Object.keys(methods).flatMap((k) =>
    reports.filter((v) => v.dataset === source && v.method === k),
  );
  const current = values.find((v) => v.method === method) ?? values[0];
  const agent = values.find((v) => v.method === "agent");
  const external = Object.keys(sets).filter(
    (k) => k.endsWith("-test") && reports.some((v) => v.dataset === k),
  );
  const internal = Object.keys(sets).filter(
    (k) => !k.endsWith("-test") && reports.some((v) => v.dataset === k),
  );
  function select(v: Report) {
    choose(v.dataset);
    switchTo(v.method);
  }
  const ablations = values.filter((v) => v.method.startsWith("agent-"));
  return (
    <main className="wide">
      <div className="pagehead">
        <h1>离线评测</h1>
        <span className="small">固定样本 · 与当前审校项目独立</span>
      </div>
      {external.length > 0 && (
        <>
          <div className="comparisons">
            {external.map((k) => (
              <Overview key={k} name={k} data={reports} select={select} />
            ))}
          </div>
          <p className="small my-3">
            右上角为完整方案减去单次 RAG
            的准确率之差，三种做法使用同一个模型。区间为各自的 Wilson 95%
            置信区间。误判支持指把矛盾或证据不足的口播判为有依据。
          </p>
        </>
      )}
      {!current ? (
        <div className="blank">{message}</div>
      ) : (
        <section className="paper bench">
          <div className="datasetPicker">
            {external.map((k) => (
              <button
                key={k}
                aria-pressed={source === k}
                onClick={() => {
                  choose(k);
                  switchTo("agent");
                }}
              >
                {sets[k]}
              </button>
            ))}
            {internal.length > 0 && <span>内部短文</span>}
            {internal.map((k) => (
              <button
                key={k}
                aria-pressed={source === k}
                onClick={() => {
                  choose(k);
                  switchTo("agent");
                }}
              >
                {sets[k]}
              </button>
            ))}
          </div>
          {ablations.length > 0 && (
            <>
              <h2 className="mt-5">每个部件贡献多少</h2>
              <p className="small mt-1">
                逐个关掉部件重跑，看准确率掉多少。负值表示关掉反而更好。
              </p>
              <div className="ablate">
                {ablations.map((v) => (
                  <button
                    key={v.method}
                    aria-pressed={v === current}
                    onClick={() => select(v)}
                  >
                    {methods[v.method]}
                    <strong>{gap(agent, v)}</strong>
                    <small>
                      关闭后 {accuracy(v).toFixed(1)}% · 误判支持 {errors(v)} 条
                      <br />
                      模型调用 {agent?.metrics.calls ?? "—"} → {v.metrics.calls}{" "}
                      次
                    </small>
                  </button>
                ))}
              </div>
            </>
          )}
          <div className="flex flex-wrap gap-3 justify-between items-center mt-5">
            <h2>逐题结果 · {sets[source]}</h2>
            <select
              aria-label="评测方案"
              value={current.method}
              onChange={(e) => switchTo(e.target.value)}
            >
              {values.map((v) => (
                <option key={v.method} value={v.method}>
                  {v.method.startsWith("agent-") ? "关闭" : ""}
                  {methods[v.method]}
                </option>
              ))}
            </select>
          </div>
          <Rows key={source + current.method} report={current} />
        </section>
      )}
    </main>
  );
}

function Rows({ report }: { report: Report }) {
  const [detail, inspect] = useState<Bench["rows"][number] | null>(null);
  const [rows, load] = useState<Bench["rows"]>([]),
    [message, set] = useState("正在读取逐题记录…");
  const { dataset, method, metrics: m } = report;
  useEffect(() => {
    const controller = new AbortController();
    api<Bench>("bench/" + dataset + "/" + method, { signal: controller.signal })
      .then((v) => {
        load(v.rows);
        set("暂无逐题记录");
      })
      .catch((e) => {
        if (!controller.signal.aborted) set(e.message);
      });
    return () => controller.abort();
  }, [dataset, method]);
  const groups =
    detail?.gold.filter((g): g is number[] => Array.isArray(g)) || [];
  return (
    <>
      <div className="statline">
        <span>
          正确{" "}
          <b>
            {m.correct}/{m.total}
          </b>
        </span>
        <span>
          误判支持 <b>{errors(report)} 条</b>
        </span>
        <span>
          Macro-F1 <b>{m.macro_f1.toFixed(3)}</b>
        </span>
        {m.proved != null && (
          <span>
            判定与证据通过{" "}
            <b>
              {m.proved}/{m.total}
            </b>
          </span>
        )}
        <span>
          调用 <b>{m.calls} 次</b>
        </span>
        {method !== "literal" && (
          <span>
            耗时中位数 <b>{seconds(m.median_ms)}</b>
          </span>
        )}
      </div>
      {method !== "literal" && (
        <details className="small mb-3">
          <summary className="cursor-pointer">模型与耗时</summary>
          <div className="statline">
            <span>
              模型 <b>{report.model === "qwen" ? "Qwen3 4B" : report.model}</b>
            </span>
            {m.tokens != null && (
              <span>
                Token <b>{m.tokens.toLocaleString()}</b>
              </span>
            )}
            {m.p95_ms != null && (
              <span>
                P95 <b>{seconds(m.p95_ms)}</b>
              </span>
            )}
            {m.settled != null && (
              <span>
                程序核算 <b>{m.settled} 条</b>
              </span>
            )}
            {m.recall && (
              <span>
                检索覆盖 <b>{m.recall.join("/")}</b>
              </span>
            )}
          </div>
        </details>
      )}
      <p className="small mb-3">
        点击口播对照引文。判定正确且覆盖任一组完整证据即通过，证据不足只看判定。
      </p>
      {!rows.length ? (
        <p>{message}</p>
      ) : (
        <>
          <div className="benchrow">
            <strong>口播</strong>
            <span>参考</span>
            <span>预测</span>
          </div>
          {rows.map((r, i) => (
            <button
              key={i}
              className={
                "benchrow w-full text-left " +
                (!r.pass || !r.citationPass ? "miss" : "")
              }
              onClick={() => inspect(r)}
            >
              <span>
                <span className="flex items-center gap-1">
                  {r.text}
                  <ChevronRight size={14} className="shrink-0 text-slate-400" />
                </span>
                {!r.pass ? (
                  <span className="text-rose-700 text-xs">
                    {r.label === "支持" ? "误判支持" : "判定不符"}
                  </span>
                ) : !r.citationPass ? (
                  <span className="text-amber-700 text-xs">引文不全</span>
                ) : null}
              </span>
              <span>{label(r.truth)}</span>
              <span className={"pill " + cls(r.label)}>{label(r.label)}</span>
            </button>
          ))}
        </>
      )}
      {detail && (
        <Dialog title="逐句评测明细" close={() => inspect(null)}>
          <p className="small">
            {detail.report} ·{" "}
            {detail.calls
              ? detail.calls +
                " 次调用 · " +
                (detail.ms / 1000).toFixed(2) +
                " s"
              : "未调用模型"}
          </p>
          <h2 className="mt-2 mb-4">{detail.text}</h2>
          {detail.stages?.length ? (
            <ol className="steps">
              {detail.stages.map((s, i) => (
                <li key={i}>
                  {i + 1} · {s.name}{" "}
                  <span className={"pill " + cls(s.label)}>
                    {label(s.label)}
                  </span>{" "}
                  {s.ids.map((k) => "[" + k + "]").join(" ")}
                </li>
              ))}
            </ol>
          ) : null}
          {groups.length > 1 && (
            <p className="small mb-3">
              任一组完整引文均可　
              {groups
                .map((g) => g.map((k) => "[" + k + "]").join(" + "))
                .join(" 或 ")}
            </p>
          )}
          {[detail.reference, detail.evidence].map((refs, i) => (
            <div key={i} className="mb-4">
              <strong>{i ? "实际预测" : "参考答案"}　</strong>
              <span className={"pill " + cls(i ? detail.label : detail.truth)}>
                {label(i ? detail.label : detail.truth)}
              </span>
              {refs.length === 0 && <p className="small mt-2">无引文</p>}
              {refs.map((e) => (
                <p key={e.key} className="bg-slate-50 rounded-lg p-3 mt-2">
                  <span className="accent text-xs mr-2">
                    {e.source} · 第 {e.page} 页 · [{e.key}]
                  </span>
                  {e.quote}
                </p>
              ))}
            </div>
          ))}
          {detail.reason && <p className="small mb-4">{detail.reason}</p>}
          {detail.trace && (
            <details>
              <summary className="cursor-pointer font-semibold">
                执行轨迹
              </summary>
              <div className="trace">
                {detail.trace.map((t, i) => (
                  <div key={i}>
                    <strong>{t.tool}</strong>
                    <p>{t.detail}</p>
                    {t.ids.length > 0 && (
                      <small>段落编号　{t.ids.join(" / ")}</small>
                    )}
                  </div>
                ))}
              </div>
            </details>
          )}
        </Dialog>
      )}
    </>
  );
}
