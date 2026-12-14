import type { NextConfig } from "next";

// Local development keeps the Next.js API proxy used by dev.sh.
// Vercel Services handles /api/v1/* through the repository-level vercel.json,
// so Next.js must not install a second proxy during Vercel builds.
const isVercelDeployment = process.env.VERCEL === "1";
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
    if (isVercelDeployment) return [];

    return [
      {
        source: "/api/v1/:path*",
        destination: `${BACKEND_URL}/api/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;
