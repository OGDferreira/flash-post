import { fileURLToPath, URL } from "node:url";

import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  server: {
    proxy: {
      "/health": "http://127.0.0.1:8000",
      "/readiness": "http://127.0.0.1:8000",
      "/api": "http://127.0.0.1:8000",
    },
  },
  build: {
    // Split heavy vendor libraries into stable chunks that the browser caches
    // independently from page code — lucide-react alone is used in 138 files.
    rollupOptions: {
      output: {
        manualChunks: {
          "v-react": ["react", "react-dom", "react-router-dom"],
          "v-query": [
            "@tanstack/react-query",
            "@tanstack/react-query-persist-client",
            "@tanstack/query-sync-storage-persister",
          ],
          "v-charts": ["recharts"],
          "v-icons": ["lucide-react"],
          "v-forms": ["react-hook-form", "@hookform/resolvers", "zod"],
          "v-ui": ["clsx", "class-variance-authority", "tailwind-merge"],
        },
      },
    },
    chunkSizeWarningLimit: 600,
  },
});
