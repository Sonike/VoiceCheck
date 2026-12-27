// Record only an isolated local app in Playwright. Never capture the desktop.
import { chromium } from "@playwright/test";
import { mkdir } from "node:fs/promises";
import { join } from "node:path";
import { execFileSync } from "node:child_process";

const dir = process.env.VC_ARTIFACTS || "../.runs/video";
await mkdir(dir, { recursive: true });
const origin = process.env.VC_TEST_URL || "http://127.0.0.1:18765";
const browser = await chromium.launch({ channel: "chrome" });
const size = { width: 1440, height: 1050 };
try {
  const ctx = await browser.newContext({
    viewport: size,
    recordVideo: { dir, size },
  });
  const response = await ctx.request.post(origin + "/api/demo", {
    headers: { "X-VoiceCheck": "studio" },
  });
  const sample = await response.json();
  if (!sample.demo || sample.state !== "ready")
    throw Error("请启动专用测试服务");
  await ctx.addInitScript(
    (id) => localStorage.setItem("vc-current", id),
    sample.id,
  );
  const page = await ctx.newPage();
  const video = page.video();
  await page.route(origin + "/recorder", (route) =>
    route.fulfill({
      contentType: "text/html; charset=utf-8",
      body: '<!doctype html><style>*{box-sizing:border-box}body{margin:0;background:#141b39;font:24px -apple-system,system-ui;color:white}header{display:flex;align-items:center;gap:24px;padding:0 48px;height:90px}b{color:#a9befd;letter-spacing:2px;font-size:18px}aside{font-size:15px;color:#ccd2ea;margin-left:auto}iframe{border:0;display:block;width:100%;height:960px}i{pointer-events:none;width:32px;height:32px;border-radius:100%;position:fixed;top:-60px;left:-60px;transform:translate(-50%,-50%);box-shadow:0 0 0 2px white,0 0 0 4px #5054dc;background:#5054dc38;transition:left .36s ease,top .36s ease,transform .2s}</style><header><b>01 / 08</b><strong>一句“提升了 12%”，该怎么改？</strong><aside>VoiceCheck　·　本地推理结果回放</aside></header><iframe src="/"></iframe><i></i>',
    }),
  );
  await page.goto(origin + "/recorder");
  const app = page.frameLocator("iframe");
  const btn = (name) => app.getByRole("button", { name, exact: true });
  const hold = (ms) => page.waitForTimeout(ms);
  const title = (n, message) =>
    page.evaluate(
      ([n, message]) => {
        document.querySelector("b").textContent = "0" + n + " / 08";
        document.querySelector("strong").textContent = message;
      },
      [n, message],
    );
  const point = async (el) => {
    await el.scrollIntoViewIfNeeded();
    const box = await el.boundingBox();
    await page.evaluate((b) => {
      Object.assign(document.querySelector("i").style, {
        left: b.x + b.width * 0.8 + "px",
        top: b.y + b.height * 0.55 + "px",
      });
    }, box);
    await hold(510);
  };
  const hide = () =>
    page.evaluate(() => {
      document.querySelector("i").style.left = "-60px";
    });
  const tap = async (el) => {
    await point(el);
    await el.click();
    await hold(140);
    await hide();
  };
  await app.getByText("口播原句").waitFor();
  await hold(2500);
  await tap(app.locator("video"));
  await hold(2600);
  await tap(app.locator("video"));
  await title(2, "看原文。80% 到 92%，相差 12 个百分点，相对增长 15%。");
  await tap(app.locator("button.ref").first());
  await app.locator("dialog .lit").waitFor();
  await hold(3800);
  await page.keyboard.press("Escape");
  await title(3, "核对声音和画面。中帧文字仅作提醒，原片可回听。");
  await tap(btn("音画对照"));
  await hold(3400);
  await title(4, "这一句由程序算清，没有调用模型。每一步都能复查。");
  await tap(btn("执行轨迹"));
  await hold(2600);
  await app.locator(".trace > div").last().scrollIntoViewIfNeeded();
  await hold(2100);
  await title(5, "作者采纳后才改稿。导出保留原时间码，操作可以撤销。");
  await tap(btn("核查结论"));
  await hold(850);
  await tap(btn("采纳修改"));
  await hold(1050);
  await tap(btn("导出"));
  await hold(1200);
  const download = page.waitForEvent("download");
  await tap(app.locator(".dropdown a").nth(1));
  await (await download).path();
  await hold(900);
  await tap(btn("撤销"));
  await title(6, "资料没有测量续航，就把问题交给作者确认。");
  await tap(app.locator(".lineitem").last());
  await hold(3100);
  await title(7, "换成真实资料：两年统计公报，加一段埋了错误的口播。");
  await tap(btn("项目记录"));
  await hold(900);
  await tap(btn("载入统计公报样例"));
  await app.getByText("口播原句").waitFor();
  await tap(app.locator(".lineitem").nth(2));
  await title(7, "念的是 2023 年的产量。程序对上 2024 年公报，给出正确数字。");
  await hold(3600);
  await tap(app.locator(".lineitem").nth(5));
  await title(7, "“提高 0.84%”和“提高 0.84 个百分点”，不是一回事。");
  await hold(3600);
  await title(8, "同一个 4B 模型，第三方标注的 180 句上由 51% 提高到 67%。");
  await tap(btn("评测报告"));
  await hold(4600);
  await title(8, "逐个关掉部件重跑，看每一步到底贡献多少。");
  await app.locator(".ablate").scrollIntoViewIfNeeded();
  await hold(4200);
  await ctx.close();
  const raw = await video.path();
  execFileSync("ffmpeg", [
    "-y",
    "-v",
    "error",
    "-ss",
    "0.64",
    "-i",
    raw,
    "-vf",
    "fps=25,format=yuv420p",
    "-an",
    "-c:v",
    "libx264",
    "-crf",
    "17",
    "-preset",
    "fast",
    "-movflags",
    "+faststart",
    join(dir, "VoiceCheck.mp4"),
  ]);
} finally {
  await browser.close();
}
