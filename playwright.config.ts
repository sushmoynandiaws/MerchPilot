import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
import { randomBytes } from "node:crypto";
import { tmpdir } from "node:os";
const python = existsSync(".venv/Scripts/python.exe")
  ? ".venv\\Scripts\\python.exe"
  : existsSync(".venv/bin/python")
    ? ".venv/bin/python"
    : "python";

function workspace(port: number) {
  return {
    command: python + " -m uvicorn app:app --port " + port,
    url: "http://127.0.0.1:" + port + "/api/session",
    timeout: 90000,
    env: {
      DATABASE_URL:
        "sqlite:///" + tmpdir() + "/merchpilot-test-" + randomBytes(8).toString("hex") + ".db",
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
  };
}

export default defineConfig({
  testDir: "e2e",
  workers: 1,
  timeout: 45000,
  use: {
    baseURL: "http://127.0.0.1:8133",
    channel: process.env.BROWSER_CHANNEL || "chrome",
    screenshot: "only-on-failure",
  },
  // Evidence and mailbox comparisons each need the original PO-7801 quantities.
  webServer: [workspace(8133), workspace(8134), workspace(8135), workspace(8136), workspace(8137), workspace(8138), workspace(8139)],
});
