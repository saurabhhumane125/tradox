import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: false,
  // Next.js 16 protects development chunks; support both local URLs explicitly.
  allowedDevOrigins: ["localhost", "127.0.0.1"],
  // Keep verification builds separate from the user's active development server.
  distDir: process.env.TRADOX_BUILD_DIR === "verify" ? ".next-verify" : ".next",
};

export default nextConfig;
