import { defineConfig, externalizeDepsPlugin } from "electron-vite";
import react from "@vitejs/plugin-react";
import { basename } from "node:path";
import type { Plugin } from "vite";
import { relaxCspForDev } from "./app-electron/shared/devCsp";

// index.html'deki CSP paketlenmiş uygulamanın politikası. Vite geliştirme
// sunucusu satır içi react-refresh betiği ve HMR websocket'i istiyor; yalnızca
// `serve` kipinde gevşetiliyor, derleme çıktısı sıkı kalıyor.
function devContentSecurityPolicy(): Plugin {
  return {
    name: "dev-content-security-policy",
    apply: "serve",
    transformIndexHtml: {
      order: "pre",
      handler: (html, ctx) => (basename(ctx.filename) === "index.html" ? relaxCspForDev(html) : html)
    }
  };
}

export default defineConfig({
  main: {
    plugins: [externalizeDepsPlugin({ exclude: ["fast-xml-parser"] })],
    build: {
      outDir: "dist-electron/main",
      rollupOptions: {
        input: "app-electron/main/index.ts"
      }
    }
  },
  preload: {
    plugins: [externalizeDepsPlugin()],
    build: {
      outDir: "dist-electron/preload",
      rollupOptions: {
        input: "app-electron/preload/index.ts",
        // Ana pencere `sandbox: true` (bkz. app-electron/main/index.ts):
        // sandbox'lı pencerede preload ESM olamıyor. Paket `type: module`
        // olduğu için electron-vite varsayılan olarak .mjs üretiyordu.
        output: { format: "cjs", entryFileNames: "[name].cjs" }
      }
    }
  },
  renderer: {
    root: ".",
    plugins: [react(), devContentSecurityPolicy()],
    build: {
      outDir: "dist",
      // esbuild minification: index bundle ~%50 küçülür (varsayılan: false).
      minify: "esbuild",
      rollupOptions: {
        input: { index: "index.html" }
      }
    }
  }
});
