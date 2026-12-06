import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: ".",
  testMatch: "smoke.spec.mjs",
  webServer: { command: "python3 -m http.server 4173 --directory ..", url: "http://127.0.0.1:4173/index.html", reuseExistingServer: true },
  use: { baseURL: "http://127.0.0.1:4173", viewport: { width: 390, height: 844 } },
});
