import { test, expect } from "@playwright/test";
import fs from "node:fs";
import { fileURLToPath } from "node:url";

const fixture = JSON.parse(fs.readFileSync(new URL("../runs/_fixture-sample.json", import.meta.url)));
const ALLOWED = ["127.0.0.1", "fonts.googleapis.com", "fonts.gstatic.com"];
const index = JSON.parse(fs.readFileSync(new URL("../runs/index.json", import.meta.url)));

test("page loads and renders a saved run with no API calls", async ({ page }) => {
  const hosts = new Set();
  const paths = [];
  page.on("request", (r) => { const u = new URL(r.url()); hosts.add(u.hostname); paths.push(u.pathname); });

  await page.goto("/index.html");
  await expect(page).toHaveTitle("Launch rehearsal (demo)");
  await expect(page.getByLabel("Describe your idea in a few sentences")).toBeVisible();
  if (index.runs.length === 0) await expect(page.getByText("Saved runs are being prepared.")).toBeVisible();
  else await expect(page.locator("button.card")).toHaveCount(index.runs.length);

  await page.goto("/index.html#run=_fixture-sample");
  for (const name of ["AI customers", "Can we trust it?", "Why it fails"]) {
    await expect(page.getByRole("heading", { name, level: 2 })).toBeVisible();
  }
  await expect(page.locator("#crowd-grid .dot")).toHaveCount(fixture.crowd.agents.length);
  await expect(page.getByText("30% would sign up", { exact: true })).toBeVisible();
  await expect(page.getByText("This is not a forecast. Ask real people.")).toBeVisible();

  for (const h of hosts) expect(ALLOWED, `unexpected host ${h}`).toContain(h);
  expect(paths.filter((p) => p.startsWith("/api/"))).toEqual([]);

  const width = await page.evaluate(() => document.scrollingElement.scrollWidth);
  expect(width).toBeLessThanOrEqual(390);

  await page.screenshot({ path: fileURLToPath(new URL("./screenshot-390.png", import.meta.url)), fullPage: true });
});

test("live button explains runs are off", async ({ page }) => {
  await page.goto("/index.html");
  await page.getByRole("button", { name: "Rehearse the launch" }).click();
  await expect(page.getByText("Live runs are off for this demo.")).toBeVisible();
});

for (const r of index.runs) {
  test(`real saved run "${r.slug}" opens from its card with no API call`, async ({ page }) => {
    const run = JSON.parse(fs.readFileSync(new URL(`../runs/${r.slug}.json`, import.meta.url)));
    const hosts = new Set();
    const paths = [];
    page.on("request", (q) => { const u = new URL(q.url()); hosts.add(u.hostname); paths.push(u.pathname); });
    await page.goto("/index.html");
    await page.locator(`button.card[data-slug="${r.slug}"]`).click();
    for (const name of ["AI customers", "Can we trust it?", "Why it fails"]) {
      await expect(page.getByRole("heading", { name, level: 2 })).toBeVisible();
    }
    await expect(page.locator("#crowd-grid .dot")).toHaveCount(run.crowd.agents.length);
    for (const o of run.objections) await expect(page.getByText(o.quote, { exact: false }).first()).toBeAttached();
    for (const h of hosts) expect(ALLOWED, `unexpected host ${h}`).toContain(h);
    expect(paths.filter((p) => p.startsWith("/api/"))).toEqual([]);
    expect(await page.evaluate(() => document.scrollingElement.scrollWidth)).toBeLessThanOrEqual(390);
    await page.screenshot({ path: fileURLToPath(new URL(`./screenshot-${r.slug}.png`, import.meta.url)), fullPage: true });
  });
}
