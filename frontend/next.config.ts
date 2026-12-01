import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  turbopack: {
    // 将 Turbopack 的模块解析和缓存范围固定在 frontend 目录。
    root: path.resolve(__dirname),
  },
};

export default nextConfig;
