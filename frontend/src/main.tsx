import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { api, engine, shortTime } from "./types";
import type { Summary, Task, Config } from "./types";
import { NewJob, About, Dialog } from "./Shared";
import Review from "./Review";
import {
  BarChart3,
  History,
  PanelsTopLeft,
  Plus,
  ArrowRight,
  LoaderCircle,
  FileCheck2,
  Trash2,
  HelpCircle,
  ChevronRight,
  TriangleAlert,
  RotateCcw,
  PlayCircle,
  LayoutList,
} from "lucide-react";
import "./style.css";
import Results from "./Results";
function App() {
  const [job, update] = useState<Task | null>(null),
    [cfg, config] = useState<Config | null>(null),
    [tasks, history] = useState<Summary[]>([]),
    [loaded, finish] = useState(false),
    [tab, setTab] = useState(0),
    [modal, setModal] = useState(""),
    [msg, toast] = useState(""),
    [remove, ask] = useState<Summary | null>(null);
  const timer = useRef<number | undefined>(undefined);
  function notify(t: string) {
    toast(t);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => toast(""), 3400);
  }
  function failed(e: unknown) {
    notify((e as Error).message);
  }
  async function refresh(init = false) {
    try {
      const jobs = await api<Summary[]>("jobs");
      history(jobs);
      if (init && jobs.length) {
        let key = localStorage.getItem("vc-current");
        const id = jobs.find((x) => x.id === key)?.id || jobs[0].id;
        const last = await api<Task>("jobs/" + id);
        // 只恢复项目，不切换页面：加载期间用户可能已经点开了别的页。
        update((current) => current ?? last);
      }
    } catch (e) {
      failed(e);
    }
  }
  useEffect(() => {
    api<Config>("config").then(config).catch(failed);
    refresh(true).finally(() => finish(true));
  }, []);
  const open = (j: Task) => {
    update(j);
    localStorage.setItem("vc-current", j.id);
    setTab(0);
  };
  const pick = async (id: string) => {
    try {
      open(await api<Task>("jobs/" + id));
    } catch (e) {
      failed(e);
    }
  };
  useEffect(() => {
    if (tab === 1) refresh();
    const key = job?.id;
    if (
      tab !== 1 &&
      (!key || !["queued", "running", "stopping"].includes(job?.state || ""))
    )
      return;
    let active = true;
    const id = setInterval(async () => {
      try {
        if (tab === 1) {
          await refresh();
          return;
        }
        const d = await api<Task>("jobs/" + key);
        if (active)
          update((old) =>
            old && old.id === key && old.version <= d.version ? d : old,
          );
      } catch (e) {
        failed(e);
      }
    }, 1150);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, [job?.id, job?.state, tab]);
  async function control(action: string) {
    try {
      if (job)
        update(
          await api<Task>("jobs/" + job.id + "/control/" + action, {
            method: "POST",
          }),
        );
    } catch (e) {
      failed(e);
    }
  }
  async function demo(sample = "lab") {
    try {
      open(await api<Task>("demo?sample=" + sample, { method: "POST" }));
    } catch (e) {
      failed(e);
    }
  }
  const running = job && ["queued", "running", "stopping"].includes(job.state);
  return (
    <>
      <header>
        <div className="nav">
          <button className="brand" onClick={() => setTab(0)}>
            <img src="/mark.svg" alt="" />
            VoiceCheck
          </button>
          <nav>
            {[PanelsTopLeft, History, BarChart3].map((I, i) => (
              <button
                key={i}
                className={tab === i ? "chosen" : ""}
                onClick={() => setTab(i)}
              >
                <I size={17} />
                {["审校工作台", "项目记录", "评测报告"][i]}
              </button>
            ))}
          </nav>
          <div className="rightnav">
            <button className="online" onClick={() => setModal("about")}>
              <i />
              本地工作区
            </button>
            <button
              className="square help"
              onClick={() => setModal("about")}
              aria-label="使用说明"
            >
              <HelpCircle />
            </button>
            <button className="btn solid" onClick={() => setModal("new")}>
              <Plus size={18} />
              新建审校
            </button>
          </div>
        </div>
      </header>
      {!cfg || !loaded ? (
        <div className="blank">连接本机服务中…</div>
      ) : tab === 2 ? (
        <Results />
      ) : tab === 1 ? (
        <main className="wide">
          <div className="pagehead">
            <div>
              <h1>项目记录</h1>
              <p className="small mt-2">
                按最近修改时间排列 · 数据仅保存在本机
              </p>
            </div>
            <div className="flex flex-wrap gap-2 justify-end">
              <button className="btn" onClick={() => demo()}>
                <RotateCcw size={16} />
                载入视频样例
              </button>
              <button className="btn" onClick={() => demo("bulletin")}>
                <FileCheck2 size={16} />
                载入统计公报样例
              </button>
            </div>
          </div>
          <section className="paper records">
            {tasks.map((t) => (
              <div className="record" key={t.id}>
                <button className="grow" onClick={() => pick(t.id)}>
                  <FileCheck2 size={22} className="accent" />
                  <div className="grow min-w-0">
                    <h3 className="truncate">
                      {t.title}
                      {t.demo && (
                        <span className="sample ml-2">
                          {t.real ? "真实资料" : "模拟样例"}
                        </span>
                      )}
                    </h3>
                    <p className="small">
                      {engine(t.mode)} · {shortTime(t.updated)}
                    </p>
                  </div>
                  <span className="small">
                    {t.state === "ready"
                      ? "已处理 " + t.handled + " / " + t.count
                      : t.stage}
                  </span>
                  <ChevronRight size={17} />
                </button>
                {["ready", "error", "paused"].includes(t.state) && (
                  <button
                    aria-label={"删除 " + t.title}
                    onClick={() => ask(t)}
                    className="square"
                  >
                    <Trash2 />
                  </button>
                )}
              </div>
            ))}
            {!tasks.length && <div className="blank">这里还没有项目</div>}
          </section>
        </main>
      ) : (
        <main className="studio">
          {job?.state === "ready" ? (
            <Review key={job.id} job={job} update={update} notify={notify} />
          ) : job ? (
            <section className="paper processing">
              {running ? (
                <LoaderCircle className="spin accent" size={36} />
              ) : (
                <TriangleAlert size={32} />
              )}
              <h2>{job.title}</h2>
              <div>{job.stage}</div>
              {job.error && <p className="error">{job.error}</p>}
              <p className="small">
                已核查 {job.items.filter((r) => r.label).length} /{" "}
                {job.items.length || "—"} 段 · {engine(job.mode)}
              </p>
              <div className="flex items-center gap-3 justify-center">
                <button className="btn" onClick={() => setTab(1)}>
                  项目记录
                </button>
                <button
                  className="btn solid"
                  disabled={job.state === "stopping"}
                  onClick={() => control(running ? "pause" : "resume")}
                >
                  {running ? "暂停任务" : "继续审校"}
                </button>
              </div>
            </section>
          ) : (
            <div className="paper processing">
              <img src="/mark.svg" width="54" />
              <h2>让每一句口播都有出处</h2>
              <button className="btn solid" onClick={() => setModal("new")}>
                新建审校
              </button>
              <button className="link" onClick={() => demo()}>
                体验模拟样例
              </button>
            </div>
          )}
        </main>
      )}
      {modal === "new" && cfg && (
        <NewJob cfg={cfg} close={() => setModal("")} open={open} />
      )}
      {modal === "about" && cfg && (
        <About cfg={cfg} close={() => setModal("")} />
      )}
      {remove && (
        <Dialog title="删除项目" close={() => ask(null)}>
          <p>
            确定删除「{remove.title}
            」及工作区里的资料副本、修改记录和审校结果？此操作无法撤销。
          </p>
          <div className="flex justify-end gap-3 mt-5">
            <button className="btn" onClick={() => ask(null)}>
              取消
            </button>
            <button
              className="btn danger"
              onClick={async () => {
                try {
                  await api("jobs/" + remove.id + "/control/delete", {
                    method: "POST",
                  });
                  if (job?.id === remove.id) update(null);
                  ask(null);
                  await refresh();
                  notify("项目已删除");
                } catch (e) {
                  failed(e);
                }
              }}
            >
              确认删除
            </button>
          </div>
        </Dialog>
      )}
      {msg && (
        <div className="toast" role="status">
          {msg}
        </div>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
