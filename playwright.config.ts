import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
import { randomBytes } from "node:crypto";
import { tmpdir } from "node:os";
const python = existsSync(".venv/Scripts/python.exe")
  ? ".venv\\Scripts\\python.exe"
  : existsSync(".venv/bin/python")
    ? ".venv/bin/python"
    : "python";
export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 45000,
  use: {
    baseURL: "http://127.0.0.1:8133",
    channel: process.env.BROWSER_CHANNEL || "chrome",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: python + " -m uvicorn app:app --port 8133",
    url: "http://127.0.0.1:8133/api/session",
    timeout: 90000,
    env: {
      DATABASE_URL:
        "sqlite:///" + tmpdir() + "/merchpilot-test-" + Date.now() + ".db",
      SEED_DEMO: "1",
      ERP_PASSWORDS: "{}",
      ERP_VAULT_KEY: randomBytes(32)
        .toString("base64")
        .replaceAll("+", "-")
        .replaceAll("/", "_"),
      GOOGLE_CLIENT_ID: "",
      GOOGLE_CLIENT_SECRET: "",
      OLLAMA_MODEL: "",
    },
  },
});
