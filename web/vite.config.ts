import vinext from "vinext";
import { defineConfig } from "vite";

// In dev, proxy the hub API (local hub or the Pi): HUB_URL=http://desksense.local:8000 pnpm dev
const hub = process.env.HUB_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [vinext()],
  server: {
    proxy: {
      "/api": { target: hub, changeOrigin: true },
    },
  },
});
