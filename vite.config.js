import { defineConfig } from "vite";
import { fileURLToPath } from "node:url";

export default defineConfig({
  build: {
    rollupOptions: {
      input: {
        erp: fileURLToPath(new URL("./index.html", import.meta.url)),
        lab: fileURLToPath(new URL("./lab/index.html", import.meta.url)),
        calculators: fileURLToPath(new URL("./lab/calculators/index.html", import.meta.url)),
        studio: fileURLToPath(new URL("./lab/studio/index.html", import.meta.url)),
        library: fileURLToPath(new URL("./lab/library/index.html", import.meta.url)),
        career: fileURLToPath(new URL("./lab/career/index.html", import.meta.url)),
        market: fileURLToPath(new URL("./lab/market/index.html", import.meta.url)),
      },
    },
  },
});
