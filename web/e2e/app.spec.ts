import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, test } from "@playwright/test";

const PAGES = ["/", "/runs", "/runs/new", "/routing", "/tests", "/models", "/display"];
const LOOKS = [
  { name: "light", display: { theme: "light" } },
  { name: "dark", display: { theme: "dark" } },
  { name: "light, high contrast", display: { theme: "light", contrast: "high" } },
  { name: "dark, high contrast", display: { theme: "dark", contrast: "high" } },
  { name: "light, color-blind safe", display: { theme: "light", colors: "safe" } },
  { name: "dark, color-blind safe", display: { theme: "dark", colors: "safe" } },
  { name: "largest text, legible typeface", display: { text: "150", font: "legible" } },
];

let problems: string[] = [];
test.beforeEach(({ page }) => {
  problems = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => message.type() === "error" && problems.push(message.text()));
});
test.afterEach(() => expect(problems).toEqual([]));

async function open(page: Page, path: string) {
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
}

for (const look of LOOKS) {
  test(`every page is accessible and fits: ${look.name} @every-size`, async ({ page }) => {
    await page.addInitScript((value) => localStorage.setItem("modelassay-display", value), JSON.stringify(look.display));
    for (const path of PAGES) {
      await open(page, path);
      const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
      expect(result.violations.map((v) => `${path} ${v.id}: ${v.nodes[0]?.target}`)).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), `${path} scrolls sideways`).toBeLessThanOrEqual(0);
    }
  });
}

test("read one task with the keyboard alone", async ({ page }) => {
  await open(page, "/");
  await page.locator(".cell[tabindex='0']").focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowDown");
  const square = page.locator(".cell:focus");
  await expect(square).toHaveAccessibleName(/Create an urgent ticket/);
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Create an urgent ticket" });
  await expect(dialog).toContainText("Right answer");
  const result = await new AxeBuilder({ page }).analyze();
  expect(result.violations.map((v) => v.id)).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(square).toHaveAccessibleName(/Create an urgent ticket/);
});

test("replay recorded answers, then delete the run", async ({ page }) => {
  await open(page, "/runs/new");
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByRole("alert")).toHaveText("Choose at least one model.");
  await page.getByRole("group", { name: "Recorded answers" }).getByRole("checkbox").first().check();
  await page.getByLabel("Name (optional)").fill("Browser test");
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page.getByText(/of 40 answers/)).toBeVisible();
  await expect(page.getByText(/Replay of recorded answers/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Delete" })).toBeVisible({ timeout: 15_000 });
  await page.getByRole("button", { name: "Delete" }).click();
  await page.getByRole("button", { name: "Delete this run for good" }).click();
  await expect(page.getByRole("heading", { name: "Runs" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Browser test" })).toHaveCount(0);
});

test("a stopped run can be resumed", async ({ page }) => {
  await open(page, "/runs/new");
  await page.getByRole("group", { name: "Recorded answers" }).getByRole("checkbox").first().check();
  await page.getByLabel("Name (optional)").fill("Stop test");
  await page.getByRole("button", { name: "Start run" }).click();
  await page.getByRole("button", { name: "Stop run" }).click();
  await expect(page.getByText("Stopped by you")).toBeVisible();
  await page.getByRole("button", { name: "Resume run" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText("of 40 right", { timeout: 15_000 });
});

test("routing falls back, then refuses when nothing is left", async ({ page }) => {
  await open(page, "/routing");
  await page.getByRole("button", { name: "Send task" }).click();
  await expect(page.locator(".trace li.answered")).toHaveCount(1);
  const offline = page.getByRole("group", { name: "Treat as offline" }).getByRole("checkbox");
  for (const box of await offline.all()) await box.check();
  await page.getByRole("button", { name: "Send task" }).click();
  await expect(page.locator(".trace")).toContainText("Refused");
  await expect(page.locator(".trace li.answered")).toHaveCount(0);
});

test("a bad test set is refused with a reason", async ({ page }) => {
  await open(page, "/tests");
  const file = (text: string) => ({ name: "mine.json", mimeType: "application/json", buffer: Buffer.from(text) });
  const input = page.locator("input[type=file]");
  await input.setInputFiles(file("not json"));
  await expect(page.getByRole("alert")).toContainText("mine.json is not a valid JSON file");
  problems = [];
  await input.setInputFiles(file("{}"));
  await expect(page.getByRole("alert")).toContainText("format: Field required");
  problems = problems.filter((text) => !text.includes("422"));
});

test("display settings are kept after a reload", async ({ page }) => {
  await open(page, "/display");
  await page.getByRole("radio", { name: "Dark" }).check();
  await page.getByRole("radio", { name: "Largest" }).check();
  await page.reload();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "dark");
  await expect(page.locator("html")).toHaveAttribute("data-text", "150");
  await page.getByRole("button", { name: "Reset all" }).click();
  await expect(page.locator("html")).toHaveAttribute("data-text", "100");
});

test("a server problem is explained and can be retried", async ({ page }) => {
  await page.route("**/api/runs", (route) => route.abort());
  await page.goto("/runs");
  await expect(page.getByRole("alert")).toContainText("Check that it is still running");
  await page.unroute("**/api/runs");
  await page.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByRole("table")).toBeVisible();
  problems = problems.filter((text) => !text.includes("ERR_FAILED"));
});
