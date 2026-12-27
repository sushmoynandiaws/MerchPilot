import { defineConfig } from "@neon/config/v1";

export default defineConfig({
  buckets: { "merchpilot-files": { access: "private" } },
  functions: {
    merchapi: {
      name: "MerchPilot API",
      runtime: "python314",
      source: "./api",
      entrypoint: "cloud:app",
      env: {
        // CI updates code while retaining the existing write-only Neon secrets.
        MERCH_RELEASE: { value: process.env.MERCH_RELEASE || "manual", type: "config", required: true },
        ...(process.env.MERCH_RELEASE ? {} : {
          ERP_VAULT_KEY: { value: process.env.ERP_VAULT_KEY, required: true },
          SESSION_SECRET: { value: process.env.SESSION_SECRET, required: true },
        }),
      },
    },
  },
  triggers: {
    "merchpilot-mail": {
      type: "schedule", function: "merchapi", functionPath: "/internal/scheduled",
      cron: "*/30 * * * *",
    },
  },
});
