import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import locatorJsxModule from "@locator/babel-jsx";

const locatorJsx =
  (locatorJsxModule as unknown as { default?: typeof locatorJsxModule }).default ?? locatorJsxModule;

export default defineConfig(({ mode }) => ({
  plugins: [
    react({
      babel: {
        plugins: mode === "development" ? [[locatorJsx, {}]] : []
      }
    })
  ],
  server: {
    port: Number(process.env.VITE_DEV_SERVER_PORT ?? 6173),
    strictPort: true,
    proxy: {
      "/api": process.env.VITE_PROXY_TARGET ?? "http://localhost:8100"
    }
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.ts"
  }
}));
