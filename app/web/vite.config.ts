import path from "node:path";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

import { DEFAULT_PORT } from "../shared/contract.ts";

const api = `http://127.0.0.1:${DEFAULT_PORT}`;

export default defineConfig({
  root: import.meta.dirname,
  plugins: [react()],
  build: { outDir: "dist", emptyOutDir: true },
  // changeOrigin は Host を、headers は Origin を API のものにする。API はほかの送信元を断るため
  server: {
    // 集計の式を、Python のパッケージの中の1つのファイルから読む
    fs: { allow: [path.resolve(import.meta.dirname, "../..")] },
    host: "127.0.0.1",
    proxy: Object.fromEntries(
      ["/api", "/workspace"].map((path) => [path, { target: api, changeOrigin: true, headers: { origin: api } }]),
    ),
  },
});
