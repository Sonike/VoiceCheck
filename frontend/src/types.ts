export type Label = "支持" | "矛盾" | "证据不足";
export type Evidence = {
  page: number;
  quote: string;
  key: number;
  source: string;
  doc: number;
};
export type Row = {
  id: string;
  text: string;
  label: Label;
  start: number | null;
  end: number | null;
  decision: "kept" | "accepted" | null;
  revision: string;
  suggestion: string;
  reason: string;
  evidence: Evidence[];
  tokens_in: number;
  tokens_out: number;
  stages?: { name: string; label: Label; ids: number[] }[];
  trace: { tool: string; detail: string; ids: number[] }[];
  calls: number;
  ms: number;
  visual?: {
    match?: {
      rank: number;
      total: number;
      score: number;
      best: string;
      at: number;
      frame: string;
      bestScore: number;
    };
    frame?: string;
    ocr: string;
    alerts: string[];
    at: number;
  };
  speech?: string;
  invalid: boolean;
  aligned?: boolean;
};
export type Task = {
  id: string;
  title: string;
  state: string;
  version: number;
  items: Row[];
  mode: string;
  stage: string;
  error: string;
  demo: boolean;
  real?: boolean;
  duration: number;
  video: string;
  sources: { name: string; path: string }[];
  format: string;
  notice?: string;
  warnings?: string[];
  canUndo: boolean;
  updated: number;
};
export type Summary = Task & { count: number; done: number; handled: number };
export type Config = {
  bge: boolean;
  qwen: boolean;
  remote: boolean;
  model: string;
  url: string;
  ocr: boolean;
  clip: boolean;
  ffmpeg: boolean;
  whisper: boolean;
};
export type Bench = {
  dataset: string;
  method: string;
  model: string;
  metrics: {
    total: number;
    correct: number;
    ci95?: number[];
    false_support?: number;
    proved?: number;
    p95_ms?: number;
    settled?: number;
    recall?: number[];
    macro_f1: number;
    joint: number;
    grounded: number;
    tokens: number;
    median_ms: number;
    calls: number;
    confusion: number[][];
  };
  rows: {
    report: string;
    gold: number[] | number[][];
    stages?: Row["stages"];
    trace?: Row["trace"];
    reference: Evidence[];
    evidence: Evidence[];
    citationPass: boolean;
    calls?: number;
    ms: number;
    text: string;
    truth: string;
    label: string;
    reason?: string;
    pass: boolean;
  }[];
};
export async function api<T>(url: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch("/api/" + url, {
    ...init,
    headers: { ...init.headers, "X-VoiceCheck": "studio" },
  });
  if (!res.ok) {
    const t = await res.json().catch(() => null);
    throw Error(
      typeof t?.detail === "string"
        ? t.detail
        : "操作失败，请检查输入和本机服务",
    );
  }
  return res.json();
}
export const clock = (v: number | null) => {
  if (v == null) return "—";
  const val = Math.floor(v);
  return (
    Math.floor(val / 60)
      .toString()
      .padStart(2, "0") +
    ":" +
    (val % 60).toString().padStart(2, "0")
  );
};
export const label = (v: string) =>
  ({ 支持: "有依据", 矛盾: "有出入", 证据不足: "证据不足" })[v] || "待核查";
export const cls = (v: string) =>
  v === "支持"
    ? "yes"
    : v === "矛盾"
      ? "no"
      : v === "证据不足"
        ? "maybe"
        : "neutral";
export const engine = (mode: string) =>
  mode === "qwen" ? "Qwen3 4B" : mode === "rules" ? "精确比对" : "外部模型";
export function shortTime(v: number) {
  return new Date(1000 * v).toLocaleString("zh-CN", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
