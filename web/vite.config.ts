import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// One script and one style file, so the dashboard can also be written into a single HTML file.
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { chunkSizeWarningLimit: 1500, modulePreload: false },
  server: { proxy: { "/api": "http://localhost:8000" } },
});
