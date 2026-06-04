import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

let locatorJsx: unknown = null;
try {
  // eslint-disable-next-line @typescript-eslint/ban-ts-comment
  // @ts-ignore
  const mod = await import("@locator/babel-jsx");
  locatorJsx = (mod as { default?: unknown }).default ?? mod;
} catch {
  // @locator/babel-jsx not installed — skip click-to-source plugin
}

export default defineConfig(({ mode }) => ({
  plugins: [
    react({
      babel: {
        plugins: mode === "development" && locatorJsx ? [[locatorJsx, {}]] : []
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
