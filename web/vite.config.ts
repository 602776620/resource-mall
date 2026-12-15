import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath, URL } from "node:url";

// dev proxy → 后端 127.0.0.1:8001（07 §1 / 08 §3）。
// 端口说明：本机 8000/5173 常驻被其他项目（pomodoro）容器占用，
// 本项目后端改用 8001、前端 dev 端口改用 5174（2026-12-14 实测，同步见 README/08 §3）。
// 真实业务 API 在 /api/v1 下；/health 为基础设施探活端点（不在 v1 前缀），
// 一并转发以便 :5174 侧验证代理链路（T02 验收）。
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5174, // 前端 dev 端口：5173 被占，改用 5174
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8001", // 后端端口同步改为 8001
        changeOrigin: true,
      },
      "/health": {
        target: "http://127.0.0.1:8001",
        changeOrigin: true,
      },
    },
  },
});
