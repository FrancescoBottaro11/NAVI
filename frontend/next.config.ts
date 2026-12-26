import type { NextConfig } from "next";

const csp = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'self'",
].join("; ");

const nextConfig: NextConfig = {
  devIndicators: false,
  // Addresses of the Italian version keep working
  async redirects() {
    const moved = [["/flotta", "/fleet"], ["/diagnosi", "/problems"], ["/ottimizza", "/optimize"], ["/interventi", "/interventions"], ["/dati", "/data"], ["/rapporti", "/reports"], ["/rapporti/:id", "/reports/:id"], ["/capire", "/learn"], ["/impostazioni", "/settings"], ["/navi/:id", "/vessels/:id"]];
    return moved.map(([source, destination]) => ({ source, destination, permanent: true }));
  },
  async headers() {
    if (process.env.NODE_ENV !== "production") return [];
    return [{ source: "/:path*", headers: [{ key: "Content-Security-Policy", value: csp }, { key: "X-Content-Type-Options", value: "nosniff" }, { key: "Referrer-Policy", value: "same-origin" }] }];
  },
  turbopack: { rules: { "*.css": { loaders: ["@tailwindcss/turbopack"], as: "*.css" } } },
};

export default nextConfig;
