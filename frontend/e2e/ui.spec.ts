import { test, expect } from "@playwright/test";
test("宽屏和手机布局", async ({ page }, testInfo) => {
  await page.goto("/");

  await page.getByRole("button", { name: "项目记录" }).click();
  await page.getByRole("button", { name: "载入视频样例" }).click();
  await expect(page.getByText("口播原句")).toBeVisible();
  await expect(page.locator("video")).toHaveJSProperty("readyState", 4);
  for (const [w, h] of [
    [1420, 960],
    [1280, 800],
    [390, 844],
    [834, 1100],
  ]) {
    await page.setViewportSize({ width: w, height: h });
    await page.mouse.move(0, 0);
    await expect(page.locator("nav .chosen")).toContainText("审校工作台");
    await page.screenshot({
      animations: "disabled",
      path: testInfo.outputPath("preview-" + w + ".png"),
      fullPage: w > 800,
    });
    expect(
      await page.evaluate(() => document.body.scrollWidth),
    ).toBeLessThanOrEqual(w + 1);
  }
});

test("评测摘要、消融差值与分步判定（模拟接口）", async ({ page }, testInfo) => {
  const report = (dataset: string, method: string, correct: number) => ({
    dataset,
    method,
    model: "mock",
    metrics: {
      correct,
      total: 100,
      ci95: [0.61, 0.82],
      macro_f1: 0.72,
      false_support: 4,
      calls: 100,
      median_ms: 300,
    },
  });
  const list = [
    report("cfever-test", "agent", 72),
    report("cfever-test", "rag", 70),
    report("cfever-test", "agent-rules", 75),
    report("cfever-test", "agent-recheck", 72),
    report("cfever-test", "agent-tools", 71),
    report("cfever-test", "agent-dense", 70),
    report("bulletin-test", "agent", 75),
    report("bulletin-calib", "agent", 90),
    report("holdout", "agent", 80),
    report("transfer", "agent", 80),
    report("dev", "agent", 80),
  ];
  await page.route("**/api/bench", (r) => r.fulfill({ json: list }));
  await page.route("**/api/bench/*/*", (r) =>
    r.fulfill({
      json: {
        rows: [
          {
            text: "界面测试样例，数据为模拟值。",
            truth: "矛盾",
            label: "支持",
            pass: false,
            citationPass: true,
            report: "样例",
            gold: [[1], [2]],
            evidence: [],
            reference: [],
            stages: [
              { name: "模型判定", label: "矛盾", ids: [1] },
              { name: "独立核算", label: "支持", ids: [2] },
            ],
          },
        ],
      },
    }),
  );
  await page.goto("/");
  await page.getByRole("button", { name: "评测报告" }).click();
  await expect(page.locator(".comparison")).toHaveCount(2);
  await expect(page.locator(".comparison").first()).toContainText(
    "+2.0 个百分点",
  );
  await expect(page.locator(".comparison").last()).toContainText("暂无记录");
  await expect(page.locator(".ablate")).toContainText("-3.0 个百分点");
  await expect(page.locator(".ablate")).toContainText("0.0 个百分点");
  await expect(page.locator("button.benchrow")).toContainText("误判支持");
  for (const [width, height] of [
    [1420, 960],
    [834, 1100],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height });
    await page.screenshot({
      path: testInfo.outputPath("mock-" + width + ".png"),
      fullPage: true,
    });
    expect(
      await page.evaluate(() => document.body.scrollWidth),
    ).toBeLessThanOrEqual(width);
  }
  await page.locator("button.benchrow").click();
  await expect(page.locator(".steps li")).toHaveCount(2);
  await expect(page.locator("dialog")).toContainText("[1] 或 [2]");
});

test("评测页在三种宽度下无横向溢出", async ({ page }, testInfo) => {
  await page.goto("/");
  await page.getByRole("button", { name: "评测报告" }).click();
  await expect(page.locator("button.benchrow").first()).toBeVisible();
  for (const [width, height] of [
    [1420, 960],
    [834, 1100],
    [390, 844],
  ]) {
    await page.setViewportSize({ width, height });
    await page.screenshot({
      path: testInfo.outputPath("results-" + width + ".png"),
    });
    expect(
      await page.evaluate(() => document.body.scrollWidth),
    ).toBeLessThanOrEqual(width);
  }
});

test("工作台标注程序核算且未调用模型的段落", async ({ page }) => {
  await page.route("**/api/demo?*", async (route) => {
    const response = await route.fetch();
    const task = await response.json();
    for (const row of task.items) {
      row.calls = 0;
      row.stages = [{ name: "程序核算", label: row.label, ids: [] }];
    }
    await route.fulfill({ response, json: task });
  });
  await page.goto("/");
  await page.getByRole("button", { name: "项目记录" }).click();
  await page.getByRole("button", { name: "载入视频样例" }).click();
  await expect(page.getByText("程序核算，未调用模型")).toBeVisible();
});

test("启动时恢复上次项目，不会顶掉用户已点开的页面", async ({ page }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route(/\/api\/jobs\/[0-9a-f]+$/, async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/");
  await page.getByRole("button", { name: "项目记录", exact: true }).click();
  const restored = page.waitForResponse(/\/api\/jobs\/[0-9a-f]+$/);
  release();
  await restored;
  await expect(page.getByRole("heading", { name: "项目记录" })).toBeVisible();
  await page.getByRole("button", { name: "审校工作台", exact: true }).click();
  await expect(page.getByText("口播原句")).toBeVisible();
});
