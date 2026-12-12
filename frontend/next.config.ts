import type { NextConfig } from "next";

// Server-side only: where the web server finds the API. dev.sh sets this to match the backend port.
const BACKEND_URL = process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8042";

const nextConfig: NextConfig = {
  // The idle "N" badge sat over the workspace's account control. Errors and warnings still show.
  devIndicators: false,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${BACKEND_URL}/api/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;
