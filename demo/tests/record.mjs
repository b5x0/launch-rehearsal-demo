// Records ~20 s of the demo page opening a saved run, at phone size.
// Usage: cd demo/tests && node record.mjs <slug> <out.webm>
// Serves ../ (the demo folder) on a local port, so it records exactly what is deployed.
import { chromium } from "@playwright/test";
import { createServer } from "node:http";
import { readFile, rename, mkdir } from "node:fs/promises";
import { extname, join, resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const slug = process.argv[2];
const out = resolve(process.argv[3] || "demo-recording.webm");
const types = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".json": "application/json" };

const server = createServer(async (req, res) => {
  const path = decodeURIComponent(new URL(req.url, "http://x").pathname);
  try {
    const file = join(root, path.endsWith("/") ? path + "index.html" : path);
    if (!file.startsWith(root)) throw new Error("outside");
    res.writeHead(200, { "Content-Type": types[extname(file)] || "application/octet-stream" });
    res.end(await readFile(file));
  } catch { res.writeHead(404); res.end(); }
}).listen(0);
const port = server.address().port;

const browser = await chromium.launch();
const videoDir = join(dirname(out), ".video-tmp");
await mkdir(videoDir, { recursive: true });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2,
  recordVideo: { dir: videoDir, size: { width: 390, height: 844 } } });
const page = await ctx.newPage();
await page.goto(`http://127.0.0.1:${port}/`);
await page.waitForTimeout(2500);
// Open the saved run the way a visitor would: tap its card (fallback: hash).
const cards = page.locator("#saved-runs button, .run-card, [data-slug]");
if (slug && (await page.locator(`[data-slug="${slug}"]`).count())) await page.locator(`[data-slug="${slug}"]`).click();
else if (await cards.count()) await cards.first().click();
else await page.goto(`http://127.0.0.1:${port}/#run=${slug}`);
await page.waitForTimeout(2000);
// Scroll slowly through the report (~15 s).
const total = await page.evaluate(() => document.scrollingElement.scrollHeight - innerHeight);
const steps = 60;
for (let i = 1; i <= steps; i++) {
  await page.evaluate((y) => window.scrollTo(0, y), Math.round((total * i) / steps));
  await page.waitForTimeout(250);
}
await page.waitForTimeout(1000);
const video = page.video();
await ctx.close();
await rename(await video.path(), out);
await browser.close();
server.close();
console.log("saved", out);
