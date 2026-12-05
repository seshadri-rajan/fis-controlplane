import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rollupOptions: {
      input: {
        main: "index.html",
        redirect: "redirect.html",
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      // Specific control-plane paths must precede the calendar /v1 proxy.
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "^/v1/(dags|[^/]+/dags)(/|\\?|$)": {
        target: "http://127.0.0.1:8001",
        changeOrigin: true,
      },
      "/v1": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/health": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
});
