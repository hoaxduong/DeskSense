import type { NextConfig } from "next";

// Static export (ADR 0004): built to dist/client/ and served by the hub's FastAPI.
// No server components data fetching / server actions / API routes at runtime.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
};

export default nextConfig;
