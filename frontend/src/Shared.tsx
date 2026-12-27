import { useEffect, useState, useRef } from "react";
import type { ReactNode, FormEvent } from "react";
import {
  X,
  UploadCloud,
  FileText,
  FileVideo2,
  AlignLeft,
  ArrowRight,
  LoaderCircle,
  Check,
  ShieldCheck,
  ArrowUpRight,
  Plus,
} from "lucide-react";
import { api, engine } from "./types";
import type { Task, Config } from "./types";

export function Dialog({
  title,
  children,
  close,
}: {
  title: string;
  children: ReactNode;
  close: () => void;
}) {
  const modal = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = modal.current;
    el?.showModal();
    return () => el?.close();
  }, []);
  return (
    <dialog
      ref={modal}
      onCancel={close}
      onClick={(e) => {
        if (e.target === modal.current) close();
      }}
    >
      <section>
        <div className="modalTitle">
          <h2>{title}</h2>
          <button type="button" onClick={close} aria-label="关闭">
            <X size={21} />
          </button>
        </div>
        {children}
      </section>
    </dialog>
  );
}
export function About({ close, cfg }: { close: () => void; cfg: Config }) {
  return (
    <Dialog title="引擎与使用说明" close={close}>
      <p className="small">
        VoiceCheck 1.0 ·
        文件和审校记录保存在运行服务的电脑上。审校仅说明给定资料能否支持口播，需要作者最终确认。
      </p>
      <div className="settings">
        {[
          ["Qwen3 4B · 语义核查", cfg.qwen],
          ["BGE · 中文向量检索", cfg.bge],
          ["Whisper small · 音轨转写", cfg.whisper],
          ["Chinese CLIP · 图文匹配", cfg.clip],
          ["Tesseract · 画面文字", cfg.ocr],
          ["FFmpeg · 视频定位", cfg.ffmpeg],
          ["外部推理接口 · 默认关闭", cfg.remote],
        ].map(([s, ok]) => (
          <p key={String(s)}>
            <span>{s}</span>
            <b className={ok ? "success" : "small"}>
              {ok ? "已配置" : "未配置"}
            </b>
          </p>
        ))}
      </div>
      <p className="small">
        选择清单中的口播可跳到对应时刻。点击依据可核对原文，展开「执行轨迹」查看补查和数值换算。只有采纳的修改会写入导出稿。音画提示来自中帧
        OCR、图文相似度和可选转写，无法替代整段回看。
      </p>
      <p className="small mt-3">
        精确比对仅检查同句、部分数值和单位，无法核实大多数改写。模型安装与评测复现参见项目
        README。
      </p>
    </Dialog>
  );
}
function FileBox({
  name,
  accept,
  multiple = false,
  files,
  set,
  desc,
  head,
}: {
  name: string;
  accept: string;
  multiple?: boolean;
  files: File[];
  set: (v: File[]) => void;
  desc: string;
  head: string;
}) {
  const I =
    name === "video" ? FileVideo2 : name === "script" ? AlignLeft : FileText;
  return (
    <div className="my-3">
      <label className="caption">{head}</label>
      <div
        className="upload"
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault();
          const arr = Array.from(e.dataTransfer.files);
          set(multiple ? arr : arr.slice(0, 1));
        }}
      >
        <label>
          <I size={21} className="accent" />
          <span className="grow min-w-0">
            {files.length
              ? files.map((f, i) => (
                  <span key={i} className="block truncate">
                    {f.name}
                  </span>
                ))
              : desc}
          </span>
          <input
            type="file"
            hidden
            aria-label={head}
            name={name}
            accept={accept}
            multiple={multiple}
            onChange={(e) => {
              if (e.currentTarget.files?.length)
                set([...e.currentTarget.files]);
              e.currentTarget.value = "";
            }}
          />
          {!files.length && <UploadCloud size={18} />}
        </label>
        {!!files.length && (
          <button
            type="button"
            onClick={() => set([])}
            aria-label={"移除" + head}
          >
            <X size={17} />
          </button>
        )}
      </div>
    </div>
  );
}
export function NewJob({
  cfg,
  close,
  open,
}: {
  cfg: Config;
  close: () => void;
  open: (j: Task) => void;
}) {
  const [refs, setRefs] = useState<File[]>([]),
    [script, setScript] = useState<File[]>([]),
    [video, setVideo] = useState<File[]>([]);
  const [mode, setMode] = useState(cfg.qwen ? "qwen" : "rules"),
    [text, write] = useState(""),
    [error, bad] = useState(""),
    [busy, posting] = useState(false),
    [paste, toggle] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    bad("");
    if (!refs.length || refs.length > 5) return bad("请提供 1 到 5 份参考资料");
    if (!(video.length || (paste ? text.trim() : script.length)))
      return bad("需要文稿、字幕或有声视频");
    if (video.length && !cfg.whisper && !(paste ? text.trim() : script.length))
      return bad("转写模型未安装，请提供口播稿");
    const data = new FormData(e.currentTarget);
    for (const key of ["sources", "video", "script"]) data.delete(key);
    for (const f of refs) data.append("sources", f);
    if (video[0]) data.set("video", video[0]);
    if (!paste && script[0]) data.set("script", script[0]);
    if (paste) data.set("text", text);
    data.set("mode", mode);
    posting(true);
    try {
      const job = await api<Task>("jobs", { method: "POST", body: data });
      open(job);
      close();
    } catch (err) {
      bad((err as Error).message);
    } finally {
      posting(false);
    }
  }
  return (
    <Dialog title="新建审校" close={close}>
      <form onSubmit={submit}>
        <label className="caption" htmlFor="name">
          项目名称
        </label>
        <input
          id="name"
          name="title"
          className="field"
          placeholder="留空时使用文件名"
          maxLength={80}
        />
        <FileBox
          name="sources"
          files={refs}
          set={setRefs}
          head="参考资料 · 必选"
          multiple
          desc="PDF、TXT、MD 或 CaroCut JSON，最多 5 份"
          accept=".pdf,.txt,.md,.json"
        />
        <div className="relative">
          <button
            type="button"
            className="link chooser"
            onClick={() => toggle(!paste)}
          >
            {paste ? "上传文件" : "粘贴文稿"}
          </button>
          {!paste ? (
            <FileBox
              name="script"
              files={script}
              set={setScript}
              head="口播稿或字幕"
              desc="TXT、MD、SRT 或 VTT，支持 VO 编号"
              accept=".srt,.vtt,.md,.txt"
            />
          ) : (
            <div>
              <label htmlFor="paste" className="caption">
                粘贴口播稿
              </label>
              <textarea
                id="paste"
                placeholder="每行一句，或直接输入整段文稿"
                className="field"
                value={text}
                onChange={(e) => write(e.target.value)}
              />
            </div>
          )}
        </div>
        <FileBox
          name="video"
          files={video}
          set={setVideo}
          head="视频 · 可选"
          desc="推荐 MP4，最长 30 分钟，最大 400 MB"
          accept=".mp4,.mov,.webm,.m4v"
        />
        {!!video.length && cfg.whisper && (
          <label className="consent">
            <input
              name="transcribe"
              type="checkbox"
              defaultChecked
              value="true"
            />
            用 Whisper 转写原声。没有稿件时将自动转写。
          </label>
        )}
        <label htmlFor="mode" className="caption">
          核查引擎
        </label>
        <select
          id="mode"
          className="field"
          value={mode}
          onChange={(e) => setMode(e.target.value)}
        >
          {cfg.qwen && (
            <option value="qwen">本地 Qwen3 4B · 语义核查与工具调用</option>
          )}
          <option value="rules">精确比对 · 仅规则，不调用模型</option>
          {cfg.remote && <option value="remote">外部模型 · {cfg.model}</option>}
        </select>
        {mode === "remote" ? (
          <label className="consent">
            <input type="checkbox" value="true" name="consent" required />
            允许把这次的口播、参考摘录及文件名发送到 {cfg.url}
          </label>
        ) : (
          <p className="privacy">
            <ShieldCheck size={15} />
            内容仅在本机处理
          </p>
        )}
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        <div className="flex gap-3 mt-4">
          <button type="button" className="btn" onClick={close}>
            取消
          </button>
          <button className="btn solid grow" type="submit" disabled={busy}>
            {busy ? (
              <LoaderCircle className="spin" size={16} />
            ) : (
              <ArrowRight size={16} />
            )}
            开始审校
          </button>
        </div>
      </form>
    </Dialog>
  );
}
