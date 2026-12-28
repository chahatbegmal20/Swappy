import path from "path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Required by infra/docker/Dockerfile.web (ignored by Vercel hosting)
  output: "standalone",
  // Monorepo: prefer this app's lockfile over the repo-root one
  outputFileTracingRoot: path.join(__dirname, "../.."),
  // Scoring, editing and AI help now live in Studio.
  async redirects() {
    return [
      { source: "/upload", destination: "/studio?start=analyse", permanent: false },
      { source: "/editor", destination: "/studio?start=upload", permanent: false },
      { source: "/agents", destination: "/studio?start=help", permanent: false },
    ];
  },
  webpack: (config, { dev }) => {
    if (dev) {
      config.watchOptions = {
        ...config.watchOptions,
        ignored: [
          "**/node_modules/**",
          "**/.git/**",
          "**/*.db",
          "**/*.db-shm",
          "**/*.db-wal",
        ],
      };
    }
    return config;
  },
};

export default nextConfig;
