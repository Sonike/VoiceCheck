import { test, expect } from "@playwright/test";
import { readFile } from "node:fs/promises";
import path from "node:path";

test("从原文定位、视频跳转、人工改稿到撤销和下载", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true });
  await page.goto("/");
  await button("项目记录").click();
  await button("载入视频样例").click();
  await expect(page.getByText("口播原句")).toBeVisible();
  await page.locator("button.ref").first().click();
  await expect(page.locator("dialog .lit")).toContainText(/80%|92%/);
  await page.keyboard.press("Escape");
  await button("音画对照").click();
  await expect(page.locator(".frame")).toHaveJSProperty("complete", true);
  await expect(page.locator(".detailBody")).toContainText("Whisper");
  await button("执行轨迹").click();
  await expect(page.locator(".trace")).toContainText("程序核算");
  await button("核查结论").click();
  await button("下一段").click();
  await expect(page.locator(".id")).toHaveText("VO_003");
  await expect
    .poll(() =>
      page.locator("video").evaluate((e: HTMLVideoElement) => e.currentTime),
    )
    .toBeGreaterThan(11);
  await button("上一段").click();
  await button("编辑").click();
  await page.getByLabel("修改稿").fill("两组相差十二个百分点。");
  await button("采纳编辑内容").click();
  await expect(page.locator(".actions")).toContainText("已采纳修改");
  await page.reload();
  await expect(page.locator(".lineitem").nth(1)).toContainText(
    "两组相差十二个百分点",
  );
  await button("导出").click();
  const pending = page.waitForEvent("download");
  await page.locator(".dropdown a").nth(1).click();
  const download = await pending;
  const s = await readFile(await download.path(), "utf8");
  expect(s).toContain("两组相差十二个百分点。");
  expect(s).toContain("00:00:06,417 --> 00:00:11,958");
  await button("撤销").click();
  await expect(page.locator(".lineitem").nth(1)).toContainText("提升了 12%");
  await button("保留原句").click();
  await expect(page.locator(".actions")).toContainText("已保留原句");
  await button("重新处理").click();
  await expect(page.locator(".actions")).toContainText("保留原句");
  expect(errors).toEqual([]);
});
test("上传独立资料、粘贴待核查口播、生成分析、删除任务", async ({ page }) => {
  const title = "灯具试验 " + Date.now();
  await page.goto("/");
  await page.getByRole("button", { name: "新建审校" }).click();
  await page.locator("#name").fill(title);
  await page.locator("input[name=sources]").setInputFiles({
    name: "物料.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("厂区安装 48 盏灯。\n工期 5 天。"),
  });
  await page.getByText("粘贴文稿").click();
  await page
    .locator("#paste")
    .fill("[VO_001] 厂区安装 38 盏灯。\n未编号\n[VO_002] 工期 5 天。");
  await page.locator("#mode").selectOption("rules");
  await page.getByRole("button", { name: "开始审校" }).click();
  await expect(page.locator(".quote")).toContainText("38", { timeout: 12000 });
  await page.locator(".parseWarnings summary").click();
  await expect(page.locator(".parseWarnings")).toContainText("第 2 行");
  await expect(page.locator(".suggest")).toContainText("48");
  await page.getByRole("button", { name: "采纳修改" }).click();
  await expect(page.locator(".actions")).toContainText("已采纳");
  await page.getByRole("button", { name: "项目记录" }).click();
  await page.getByRole("button", { name: "删除 " + title }).click();
  await page.getByRole("button", { name: "确认删除" }).click();
  await expect(page.locator(".records")).not.toContainText(title);
});
test("评测切换与小屏幕审校", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "评测报告" }).click();
  await page.getByRole("button", { name: "开发集" }).click();
  await page.getByLabel("评测方案").selectOption("literal");
  await expect(page.locator(".benchrow")).toHaveCount(16);
  await page.getByRole("button", { name: "项目记录" }).click();
  await page.getByText("载入视频样例").click();
  await page.locator(".lineitem").nth(3).click();
  await page.getByRole("button", { name: "采纳修改" }).click();
  await expect(page.locator(".success")).toContainText("已采纳修改");
  expect(
    await page.evaluate(() => document.body.scrollWidth),
  ).toBeLessThanOrEqual(390);
});
test("真实本机模型对上传文档取证与下载报告", async ({ page }) => {
  test.skip(!process.env.VC_REAL, "需显式启用本地模型");
  test.setTimeout(180000);
  await page.goto("/");
  await page.getByRole("button", { name: "新建审校" }).click();
  await page.locator("#name").fill("本地推理验收");
  await page
    .locator("input[name=sources]")
    .setInputFiles(path.resolve("../examples/lab/source.pdf"));
  await page.locator("input[name=script]").setInputFiles({
    name: "单条.md",
    mimeType: "text/markdown",
    buffer: Buffer.from(
      '- **[VO_009]** "室内试验持续 48 小时，全程使用同一台网关。"',
    ),
  });
  await page.locator("#mode").selectOption("qwen");
  await page.getByRole("button", { name: "开始审校" }).click();
  await expect(page.locator("h1")).toContainText("本地推理验收", {
    timeout: 140000,
  });
  await expect(page.locator(".quote")).toContainText("48");
  await expect(page.locator("button.ref").first()).toContainText("第 1 页");
  await page.getByRole("button", { name: "导出" }).click();
  const pending = page.waitForEvent("download");
  await page.locator(".dropdown a").first().click();
  const content = await readFile(await (await pending).path(), "utf8");
  expect(content).toContain("VO_009");
  expect(content).toContain("支持");
});
test("查看一条误判支持的错例并展开轨迹", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await page.getByRole("button", { name: "评测报告" }).click();
  await page.getByRole("button", { name: /桃园市四面皆不靠海/ }).click();
  const modal = page.locator("dialog");
  await expect(modal.locator(".steps li")).toHaveCount(2);
  await expect(modal).toContainText("参考答案");
  await expect(modal).toContainText("实际预测");
  await modal.getByText("执行轨迹").click();
  await expect(modal).toContainText("证据回填");
  await page.keyboard.press("Escape");
  await expect(modal).toHaveCount(0);
});
test("统计公报样例由程序指出拿错年份的数字", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "项目记录" }).click();
  await page.getByRole("button", { name: "载入统计公报样例" }).click();
  await expect(page.locator(".pagehead")).toContainText("真实资料");
  await page.locator(".lineitem").nth(2).click();
  await expect(page.locator(".suggest")).toContainText("1316.8万辆");
  await expect(page.locator(".detailBody")).toContainText("程序核算");
  await page.locator("button.ref").first().click();
  await expect(page.locator("dialog")).toContainText("2024年国民经济");
});
