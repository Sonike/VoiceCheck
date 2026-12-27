import { useState, useEffect, useRef } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  Maximize,
  Volume2,
  VolumeX,
  Check,
  CheckCircle2,
  FileText,
  ArrowUpRight,
  Undo2,
  ListChecks,
  ScanLine,
  Route,
  OctagonAlert,
  SquarePen,
  ChevronDown,
  Download,
  ArrowRight,
  Clock3,
  FileCheck2,
  ShieldCheck,
  X,
  Activity,
  AudioLines,
  AlignLeft,
  Clock4,
  Fingerprint,
} from "lucide-react";
import { api, clock, engine, label, cls } from "./types";
import type { Task, Row, Evidence } from "./types";
import { Dialog } from "./Shared";

function change(a: string, b: string) {
  let i = 0,
    n = 0;
  if (!b || a === b) return a;
  while (i < a.length && a[i] === b[i]) i++;
  while (
    n < Math.min(a.length, b.length) - i &&
    a[a.length - 1 - n] === b[b.length - 1 - n]
  )
    n++;
  if (i + n < a.length * 0.22 || i + n === a.length) return a;
  return (
    <>
      {a.slice(0, i)}
      <mark>{a.slice(i, a.length - n)}</mark>
      {a.slice(a.length - n)}
    </>
  );
}
function Preview({
  job,
  current,
  go,
}: {
  job: Task;
  current: number;
  go: (i: number) => void;
}) {
  const [playing, setPlaying] = useState(false),
    [muted, mute] = useState(false);
  const [now, time] = useState(0),
    [speed, rate] = useState(1),
    [failed, fail] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const shell = useRef<HTMLDivElement>(null);
  const row = job.items[current];
  const sync = () => {
    const v = video.current;
    if (v && row.start != null) {
      v.currentTime = Math.min(job.duration - 0.05, row.start + 0.06);
      time(v.currentTime);
    }
  };
  const auto = useRef<number | null>(null);
  useEffect(() => {
    if (auto.current !== current) sync();
    auto.current = null;
  }, [current]);
  function play() {
    const v = video.current;
    if (!v) return;
    if (v.paused) v.play().catch(() => fail(true));
    else v.pause();
  }
  function track(t: number) {
    time(t);
    const i = job.items.findIndex(
      (x) => x.start != null && x.end != null && x.start <= t && x.end > t,
    );
    if (i >= 0 && i !== current) {
      auto.current = i;
      go(i);
    }
  }
  if (!job.video)
    return (
      <section className="paper sourcepaper">
        <div className="paperline">
          <FileText size={18} /> 参考资料{" "}
          <span className="count">{job.sources.length}</span>
        </div>
        {job.sources.map((s) => (
          <a
            className="fileLine"
            key={s.path}
            target="_blank"
            rel="noreferrer"
            href={"/api/jobs/" + job.id + "/file/" + s.path}
          >
            <FileCheck2 />
            {s.name}
            <ArrowUpRight size={16} />
          </a>
        ))}
      </section>
    );
  return (
    <div className="video" ref={shell}>
      <video
        ref={video}
        playsInline
        preload="auto"
        src={"/api/jobs/" + job.id + "/file/" + job.video}
        onLoadedMetadata={sync}
        muted={muted}
        onTimeUpdate={(e) => {
          if (!e.currentTarget.paused) track(e.currentTarget.currentTime);
        }}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onClick={play}
        onError={() => fail(true)}
      />
      {failed && (
        <div className="movieErr">当前浏览器无法播放，请使用 H.264 MP4</div>
      )}
      <div className="vp">
        <div className="track">
          {job.items.map(
            (r) =>
              r.start !== null && (
                <i
                  key={r.id}
                  style={{ left: (100 * r.start) / job.duration + "%" }}
                  className={cls(r.label)}
                />
              ),
          )}
          <input
            type="range"
            aria-label="视频时间"
            min="0"
            step=".05"
            max={job.duration}
            value={now}
            onChange={(e) => {
              if (video.current) video.current.currentTime = +e.target.value;
              track(+e.target.value);
            }}
            style={{
              background:
                "linear-gradient(to right,#a0a6ff " +
                (now / job.duration) * 100 +
                "%,#ffffff57 0%)",
            }}
          />
        </div>
        <div className="vc flex items-center gap-3">
          <button onClick={play} title={playing ? "暂停" : "播放"}>
            {playing ? (
              <Pause fill="currentColor" />
            ) : (
              <Play fill="currentColor" />
            )}
          </button>
          <span className="tn">
            {clock(now)}
            <span> / {clock(job.duration)}</span>
          </span>
          <div className="grow" />
          <button
            title="播放速度"
            onClick={() => {
              let v = speed === 2 ? 1 : speed + 0.5;
              rate(v);
              if (video.current) video.current.playbackRate = v;
            }}
          >
            {speed}×
          </button>
          <button title="静音切换" onClick={() => mute(!muted)}>
            {muted ? <VolumeX /> : <Volume2 />}
          </button>
          <button
            title="全屏切换"
            onClick={() =>
              document.fullscreenElement
                ? document.exitFullscreen()
                : shell.current?.requestFullscreen()
            }
          >
            <Maximize />
          </button>
        </div>
      </div>
    </div>
  );
}
function Citation({
  ev,
  job,
  close,
}: {
  ev: Evidence;
  job: Task;
  close: () => void;
}) {
  const [page, set] = useState<Evidence[]>([]),
    [err, error] = useState(false);
  useEffect(() => {
    api<Evidence[]>("jobs/" + job.id + "/source/" + ev.doc + "?page=" + ev.page)
      .then(set)
      .catch(() => error(true));
  }, [ev]);
  const pdf = job.sources[ev.doc].path.endsWith(".pdf");
  const url =
    "/api/jobs/" +
    job.id +
    "/file/" +
    job.sources[ev.doc].path +
    "#page=" +
    ev.page;
  return (
    <Dialog title="回看原文" close={close}>
      <div className="flex items-center justify-between gap-3 mb-4">
        <strong className="break-all">
          {ev.source} · 第 {ev.page} 页
        </strong>
        <a className="link" target="_blank" rel="noreferrer" href={url}>
          打开{pdf ? " PDF" : "原件"} <ArrowUpRight size={15} />
        </a>
      </div>
      <div className="pageText">
        {err
          ? "读取失败，请打开原件。"
          : page.map((e) => (
              <p key={e.key} className={e.key === ev.key ? "lit" : ""}>
                {e.quote}
              </p>
            ))}
      </div>
    </Dialog>
  );
}
function Match({
  job,
  match,
}: {
  job: Task;
  match: NonNullable<NonNullable<Row["visual"]>["match"]>;
}) {
  const [preview, setPreview] = useState(false);
  return (
    <div className="matchCard">
      <div className="flex items-center justify-between gap-2">
        <b>图文相似度 · Chinese CLIP</b>
        <span>
          第 {match.rank} / {match.total} 帧
        </span>
      </div>
      <p className="small">
        本段口播与中帧的余弦相似度为 {match.score.toFixed(3)}
        。排名基于本视频所有已抽取的中帧，不代表事实正确率。
      </p>
      {match.rank > 1 && (
        <button className="link" onClick={() => setPreview((v) => !v)}>
          {preview ? "收起对照" : "对照最相近的帧"} · {clock(match.at)} ·{" "}
          {match.bestScore.toFixed(3)}
        </button>
      )}
      {preview && (
        <img
          className="frame"
          src={"/api/jobs/" + job.id + "/file/" + match.frame}
          alt="最相近的关键帧"
        />
      )}
    </div>
  );
}
function Details({
  row,
  job,
  act,
  advance,
  back,
  next,
  loading,
}: {
  row: Row;
  job: Task;
  act: (type: string, text?: string) => void;
  advance: () => void;
  back: () => void;
  next: () => void;
  loading: boolean;
}) {
  const [tab, setTab] = useState(0),
    [editing, edit] = useState(false),
    [draft, set] = useState(""),
    [ev, show] = useState<Evidence | null>(null);
  useEffect(() => {
    edit(false);
    set(row.revision || row.suggestion || row.text);
  }, [row.id, job.version]);
  const pos = job.items.indexOf(row);
  const tabs = [
    { name: "核查结论", icon: FileCheck2 },
    { name: "音画对照", icon: ScanLine },
    { name: "执行轨迹", icon: Route },
  ];
  const visual = row.visual;
  return (
    <section className="paper details">
      <div className="detailHeader">
        <div className="flex items-center gap-2">
          <Fingerprint size={20} className="accent" />
          <h2>审校详情</h2>
          <span className="id">{row.id}</span>
        </div>
        <div className="flex items-center gap-2">
          <button
            className="square"
            onClick={back}
            disabled={pos === 0}
            title="上一段 · Alt + ←"
            aria-label="上一段"
          >
            <ChevronLeft />
          </button>
          <span className="tn small">
            {pos + 1} / {job.items.length}
          </span>
          <button
            className="square"
            onClick={next}
            disabled={pos === job.items.length - 1}
            title="下一段 · Alt + →"
            aria-label="下一段"
          >
            <ChevronRight />
          </button>
        </div>
      </div>
      <div className="tabs">
        {tabs.map(({ name, icon: I }, i) =>
          i === 1 && !visual ? null : (
            <button
              key={i}
              onClick={() => {
                if (editing) {
                  edit(false);
                  set(row.revision || row.suggestion || row.text);
                }
                setTab(i);
              }}
              className={i === tab ? "selected" : ""}
            >
              <I size={16} />
              {name}
              {i === 1 && !!visual?.alerts.length && <i className="notif" />}
            </button>
          ),
        )}
      </div>
      <div key={row.id + ":" + tab} className="detailBody">
        {tab === 0 ? (
          <>
            <div className="titleLine">
              <span>口播原句</span>
              <span className={"pill " + cls(row.label)}>
                <i />
                {label(row.label)}
              </span>
            </div>
            {row.calls === 0 &&
              row.stages?.some((s) => s.name === "程序核算") && (
                <p className="accent mb-3">程序核算，未调用模型</p>
              )}
            <p className="quote">{change(row.text, row.suggestion)}</p>
            <div className={"explain " + cls(row.label)}>
              <div>
                {row.label === "矛盾" ? (
                  <OctagonAlert size={16} />
                ) : (
                  <ShieldCheck size={17} />
                )}
              </div>
              <p>{row.reason}</p>
            </div>
            {row.evidence.length > 0 && (
              <div className="refs">
                <div className="titleLine">
                  <span>
                    原文依据{" "}
                    <span className="count">{row.evidence.length}</span>
                  </span>
                </div>
                {row.evidence.map((e, i) => (
                  <button key={i} className="ref" onClick={() => show(e)}>
                    <span className="refmeta">
                      <FileText size={15} />
                      <span className="truncate">{e.source}</span>
                      <span className="pagenum">第 {e.page} 页</span>
                      <ArrowUpRight size={15} />
                    </span>
                    <span>{e.quote}</span>
                  </button>
                ))}
              </div>
            )}
            {!row.evidence.length && (
              <div className="refs">
                <div className="titleLine">可回看的资料</div>
                {job.sources.map((d) => (
                  <a
                    key={d.path}
                    className="fileLine"
                    target="_blank"
                    rel="noreferrer"
                    href={"/api/jobs/" + job.id + "/file/" + d.path}
                  >
                    <FileText size={16} />
                    <span className="truncate">{d.name}</span>
                    <ArrowUpRight size={15} />
                  </a>
                ))}
              </div>
            )}
            <div className="titleLine">
              <span>
                {row.decision === "accepted" ? "已采纳的修改" : "建议改稿"}
              </span>
              <button
                className="link"
                onClick={() => {
                  if (editing) set(row.revision || row.suggestion || row.text);
                  edit(!editing);
                }}
              >
                {editing ? <X size={15} /> : <SquarePen size={15} />}
                {editing ? "取消编辑" : "编辑"}
              </button>
            </div>
            {editing ? (
              <textarea
                autoFocus
                className="rewrite"
                aria-label="修改稿"
                value={draft}
                maxLength={640}
                onChange={(e) => set(e.target.value)}
              />
            ) : row.decision === "accepted" || row.suggestion ? (
              <div className="suggest">
                {change(
                  row.decision === "accepted" ? row.revision : row.suggestion,
                  row.text,
                )}
              </div>
            ) : (
              <p className="emptytext">
                {row.label === "支持"
                  ? "原句与所给资料一致，可保留原句。"
                  : "暂无可靠替换句。请补充资料或由作者改写。"}
              </p>
            )}
          </>
        ) : tab === 1 && visual ? (
          <>
            <div className="titleLine">
              <span>关键帧 · {clock(visual.at)}</span>
            </div>
            {visual.frame && (
              <img
                className="frame"
                src={"/api/jobs/" + job.id + "/file/" + visual.frame}
                alt="该段中间帧"
              />
            )}
            {visual.match && (
              <Match key={row.id} job={job} match={visual.match} />
            )}
            <div className="vrow">
              <span>
                <AudioLines size={16} />
                口播稿
              </span>
              {row.text}
            </div>
            <div className="vrow">
              <span>Whisper 转写</span>
              {row.speech || "没有独立转写结果"}
            </div>
            <div className="vrow">
              <span>画面文字识别</span>
              {visual.ocr
                ?.split("\n")
                .filter((x) => x.length > 1)
                .join(" · ") || "未识别到画面文字"}
            </div>
            {visual.alerts.map((v, i) => (
              <p key={i} className="explain maybe">
                {v}
              </p>
            ))}
            <p className="small mt-4">
              每段中间抽取一帧，画面提示只供复核，不改变资料判定。
              {row.aligned ? "当前时间为文本与语音自动对齐的近似区间。" : ""}
            </p>
          </>
        ) : (
          <>
            <div className="metrics">
              <div>
                <b>{row.calls}</b>模型调用
              </div>
              <div>
                <b>{row.tokens_in + row.tokens_out}</b>Token
              </div>
              <div>
                <b>{(row.ms / 1000).toFixed(2)} s</b>核查耗时
              </div>
            </div>
            <div className="trace">
              {row.trace.map((t, i) => (
                <div key={i}>
                  <strong>{t.tool}</strong>
                  <p>{t.detail}</p>
                  {!!t.ids.length && (
                    <small>段落编号　{t.ids.join(" / ")}</small>
                  )}
                </div>
              ))}
            </div>
            <p className="small">
              {row.calls
                ? "本段使用 " + engine(job.mode) + "。"
                : "本段由程序核算，没有调用模型。"}
              耗时不含索引、转写与抽帧。
              {job.demo ? "演示显示已保存的实测轨迹。" : ""}
            </p>
          </>
        )}
      </div>
      <div className="actions">
        {row.decision && !editing ? (
          <>
            <span className="success">
              <CheckCircle2 size={17} />
              {row.decision === "accepted" ? "已采纳修改" : "已保留原句"}
            </span>
            <button
              className="link"
              disabled={loading}
              onClick={() => act("pending")}
            >
              重新处理
            </button>
            <div className="grow" />
            <button className="btn solid" onClick={advance}>
              下一条待审 <ArrowRight size={16} />
            </button>
          </>
        ) : (
          <>
            <button
              className="btn"
              disabled={loading}
              onClick={() => act("kept")}
            >
              保留原句
            </button>
            <button
              className="btn solid grow"
              disabled={
                loading ||
                (editing && (!draft.trim() || draft.trim() === row.text))
              }
              onClick={() => {
                if (!editing && !row.suggestion) {
                  if (row.label === "支持") act("kept");
                  else {
                    setTab(0);
                    edit(true);
                  }
                } else act("accepted", editing ? draft : row.suggestion);
              }}
            >
              <Check size={17} />
              {editing
                ? "采纳编辑内容"
                : row.suggestion
                  ? "采纳修改"
                  : row.label === "支持"
                    ? "确认通过"
                    : "手动改稿"}
            </button>
          </>
        )}
      </div>
      {ev && <Citation ev={ev} close={() => show(null)} job={job} />}
    </section>
  );
}
export default function Review({
  job,
  update,
  notify,
}: {
  job: Task;
  update: (j: Task) => void;
  notify: (s: string) => void;
}) {
  const [n, select] = useState(
    Math.max(
      0,
      job.items.findIndex((r) => !r.decision && r.label === "矛盾"),
    ),
  );
  const [filter, choose] = useState("全部"),
    [busy, lock] = useState(false),
    [exp, menu] = useState(false);
  const rows = job.items,
    done = rows.filter((r) => r.decision).length;
  const row = rows[n] || rows[0];
  const shown = rows.filter(
    (r) =>
      filter === "全部" ||
      (filter === "待审" && !r.decision) ||
      r.label === filter,
  );
  const go = (i: number) => {
    if (!shown.includes(rows[i])) choose("全部");
    select(i);
  };
  useEffect(() => {
    const line = document.querySelector<HTMLElement>(".lineitem.active");
    const list = line?.parentElement;
    if (!line || !list) return;
    const l = line.getBoundingClientRect(),
      b = list.getBoundingClientRect();
    if (l.top < b.top) list.scrollTop += l.top - b.top - 6;
    else if (l.bottom > b.bottom) list.scrollTop += l.bottom - b.bottom + 6;
  }, [n, filter]);
  useEffect(() => {
    const move = (e: KeyboardEvent) => {
      if (
        document.querySelector("dialog[open]") ||
        !e.altKey ||
        document.activeElement?.matches("textarea,input,select")
      )
        return;
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        go(
          Math.max(
            0,
            Math.min(rows.length - 1, n + (e.key === "ArrowLeft" ? -1 : 1)),
          ),
        );
      }
    };
    window.addEventListener("keydown", move);
    return () => window.removeEventListener("keydown", move);
  }, [n, filter, job]);
  const advance = () => {
    let i = rows.findIndex((r, i) => !r.decision && i > n);
    if (i < 0) i = rows.findIndex((r) => !r.decision);
    if (i >= 0) go(i);
    else notify("已处理全部口播，可以导出。");
  };
  const act = async (decision: string, revision = "") => {
    lock(true);
    try {
      const data = await api<Task>("jobs/" + job.id + "/review", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          version: job.version,
          row: row.id,
          revision,
          decision,
        }),
      });
      if (decision === "undo") {
        const i = data.items.findIndex(
          (x, i) =>
            x.decision !== rows[i].decision || x.revision !== rows[i].revision,
        );
        if (i >= 0) go(i);
      }
      update(data);
      notify(
        (
          {
            accepted: "已采纳，修订稿已更新",
            kept: "已保留原句",
            undo: "已撤销上一步",
            pending: "已恢复为待审",
          } as Record<string, string>
        )[decision],
      );
    } catch (e) {
      notify((e as Error).message);
    } finally {
      lock(false);
    }
  };
  const exports = [
    ["report", "审校报告", "HTML"],
    ["script", "修订稿", job.format.toUpperCase()],
    ["json", "完整核查记录", "JSON"],
  ];
  if (rows.every((x) => x.start !== null) && job.format !== "srt")
    exports.push(["srt", "修订字幕", "SRT"]);
  return (
    <>
      <div className="pagehead">
        <div className="min-w-0">
          <div className="flex items-center gap-3">
            <h1 className="truncate">{job.title}</h1>
            {job.demo && (
              <span className="sample">
                {job.real ? "真实资料" : "模拟样例"}
              </span>
            )}
          </div>
          <div className="sub">
            <span>
              <ListChecks />
              已处理 {done} / {rows.length}
            </span>
            <div className="progress">
              <i style={{ width: (100 * done) / rows.length + "%" }} />
            </div>
            <span className="sep" />
            <span>
              <FileText />
              {job.sources.length} 份资料
            </span>
            {job.video && (
              <span>
                <Clock3 />
                {clock(job.duration)}
              </span>
            )}
            <span className="model">
              <Activity />
              {engine(job.mode)}
            </span>
          </div>
        </div>
        <div className="flex gap-2 tools">
          <button
            className="btn"
            disabled={!job.canUndo || busy}
            onClick={() => act("undo")}
          >
            <Undo2 size={16} />
            撤销
          </button>
          <div className="relative">
            <button className="btn export" onClick={() => menu(!exp)}>
              <Download size={16} />
              导出
              <ChevronDown size={14} />
            </button>
            {exp && (
              <>
                <div className="curtain" onClick={() => menu(false)} />
                <div className="dropdown">
                  <div className="small">仅采纳内容写入修订稿</div>
                  {exports.map(([key, name, fmt]) => (
                    <a
                      onClick={() => menu(false)}
                      key={key}
                      href={"/api/jobs/" + job.id + "/export/" + key}
                    >
                      {name}
                      <span>{fmt}</span>
                    </a>
                  ))}
                </div>
              </>
            )}
          </div>
        </div>
      </div>
      {job.notice && <p className="small">{job.notice}</p>}
      {!!job.warnings?.length && (
        <details className="parseWarnings">
          <summary>文稿解析提示 · {job.warnings.length} 条</summary>
          <ul>
            {job.warnings.map((warning, i) => (
              <li key={i}>{warning}</li>
            ))}
          </ul>
        </details>
      )}
      <div className="workspace">
        <div className="left">
          <Preview job={job} current={n} go={go} />
          <section className="paper queue">
            <div className="queuehead">
              <h2>口播清单</h2>
              <div className="filters">
                {["全部", "矛盾", "证据不足", "支持", "待审"].map((f) => (
                  <button
                    key={f}
                    onClick={() => {
                      choose(f);
                      const idx = rows.findIndex(
                        (r) => r.label === f || (f === "待审" && !r.decision),
                      );
                      if (idx >= 0) select(idx);
                    }}
                    className={filter === f ? "on" : ""}
                  >
                    {["全部", "待审"].includes(f) ? f : label(f)}{" "}
                    <b>
                      {f === "全部"
                        ? rows.length
                        : f === "待审"
                          ? rows.length - done
                          : rows.filter((r) => r.label === f).length}
                    </b>
                  </button>
                ))}
              </div>
            </div>
            <div className="lines">
              {shown.map((r) => (
                <button
                  key={r.id}
                  onClick={() => select(rows.indexOf(r))}
                  className={"lineitem " + (r === row ? "active" : "")}
                >
                  <span className="stamp">
                    {r.start === null ? r.id.slice(3) : clock(r.start)}
                  </span>
                  <span className="linetext">{r.revision || r.text}</span>
                  {r.decision ? (
                    <CheckCircle2 size={16} className="done" />
                  ) : (
                    <span className={"pill " + cls(r.label)}>
                      {label(r.label)}
                    </span>
                  )}
                </button>
              ))}
              {!shown.length && <div className="blank">没有符合条件的口播</div>}
            </div>
          </section>
        </div>
        <Details
          row={row}
          job={job}
          act={act}
          loading={busy}
          advance={advance}
          back={() => go(n - 1)}
          next={() => go(n + 1)}
        />
      </div>
    </>
  );
}
