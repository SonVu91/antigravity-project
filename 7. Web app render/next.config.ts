import type { NextConfig } from "next";

const isStaticPages = process.env.NEXT_PUBLIC_STATIC_EXPORT === "true";

const nextConfig: NextConfig = {
  images: {
    unoptimized: true,
  },
  ...(isStaticPages
    ? {
        output: "export",
        basePath: "/antigravity-project/interior-studio",
        trailingSlash: true,
      }
    : {}),
};

export default nextConfig;
