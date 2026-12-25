import bundleAnalyzer from "@next/bundle-analyzer";

const withBundleAnalyzer = bundleAnalyzer({
  enabled: process.env.ANALYZE === "true",
});

// In production the web app and the API sit on different hosts. Browsers that
// block third-party cookies (Safari on every iPhone) would drop Diadi's session
// cookie, so the web app forwards /api/* to the backend and the browser only
// ever talks to one site. Set DIADI_BACKEND_URL at build time and
// NEXT_PUBLIC_API_URL=/api to use it. WebSockets are forwarded too.
const backendUrl = (process.env.DIADI_BACKEND_URL || "").replace(/\/+$/, "");

// Invite and sign-in links carry their token in the URL, so pages never send
// a Referer to other sites, and nothing may frame the app.
const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Content-Security-Policy", value: "frame-ancestors 'none'" },
  { key: "Referrer-Policy", value: "no-referrer" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=(), payment=()",
  },
  ...(process.env.NODE_ENV === "production"
    ? [{ key: "Strict-Transport-Security", value: "max-age=31536000" }]
    : []),
];

/** @type {import('next').NextConfig} */
const nextConfig = {
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },

  async rewrites() {
    if (!backendUrl) return [];
    return [{ source: "/api/:path*", destination: `${backendUrl}/:path*` }];
  },

  // Standalone output for Docker deployment
  output: "standalone",

  // Next takes the topmost lockfile it finds as the project's root. This app's
  // root is web/, whatever sits in the folders above it.
  outputFileTracingRoot: import.meta.dirname,
  turbopack: { root: import.meta.dirname },

  // The dev server would otherwise write its own AGENTS.md into web/.
  agentRules: false,

  // Enable React strict mode for development
  reactStrictMode: true,

  // Experimental features for performance
  experimental: {
    // Forwarded API calls may wait on the AI for a summary; allow two minutes.
    proxyTimeout: 120_000,
    // Bodies over 10 MB are cut off (proxyClientMaxBodySize); the backend's own
    // largest limit is a chat export of about 8 MB.
    // As agentRules above: no upgrade notes written into the repository.
    agentUpgrade: false,
    // Optimize package imports for tree-shaking
    optimizePackageImports: [
      "lucide-react",
      "@radix-ui/react-dialog",
      "@radix-ui/react-switch",
      "@radix-ui/react-toggle",
      "zustand",
    ],
  },

  // Compiler options
  compiler: {
    // Remove console.log in production
    removeConsole: process.env.NODE_ENV === "production",
  },

  // Image optimization
  images: {
    formats: ["image/avif", "image/webp"],
  },
};

export default withBundleAnalyzer(nextConfig);
