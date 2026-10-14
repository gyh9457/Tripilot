import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  turbopack: {
    // 仓库是 monorepo 式布局：根目录另有 openspec 的 lockfile，
    // 会导致 Turbopack 误把仓库根当作工作区根。显式钉到 frontend 目录，
    // 消除 "inferred your workspace root" 告警并保证模块解析/cache 范围正确。
    root: path.resolve(__dirname),
  },
};

export default nextConfig;
