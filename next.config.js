/** @type {import('next').NextConfig} */
const apiUrl = process.env.NEXT_PUBLIC_API_URL || '/api-proxy';
const apiUpstream = (process.env.DROIDPULSE_API_UPSTREAM_URL || (apiUrl.startsWith('http') ? apiUrl : 'http://localhost:8000')).replace(/\/$/, '');
let apiOrigin = 'http://localhost:8000';
try { apiOrigin = new URL(apiUrl).origin; } catch {}
const isProd = process.env.NODE_ENV === 'production';
const csp = [
  "default-src 'self'",
  "base-uri 'self'",
  "frame-ancestors 'none'",
  "form-action 'self'",
  "object-src 'none'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "style-src 'self' 'unsafe-inline'",
  `script-src 'self' 'unsafe-inline'${isProd ? '' : " 'unsafe-eval'"}`,
  `connect-src 'self' ${apiOrigin}`,
  "worker-src 'self' blob:",
  "manifest-src 'self'",
].join('; ');
const securityHeaders = [
  { key: 'Content-Security-Policy', value: csp },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'X-Frame-Options', value: 'DENY' },
  { key: 'Referrer-Policy', value: 'no-referrer' },
  { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=(), payment=()' },
  { key: 'Cross-Origin-Opener-Policy', value: 'same-origin' },
  { key: 'Cross-Origin-Resource-Policy', value: 'same-site' },
  ...(isProd ? [{ key: 'Strict-Transport-Security', value: 'max-age=31536000; includeSubDomains' }] : []),
];
const nextConfig = {
  output: 'standalone',
  reactStrictMode: true,
  poweredByHeader: false,
  images: { unoptimized: true },
  async headers() {
    return [
      { source: '/:path*', headers: securityHeaders },
      { source: '/', headers: [{ key: 'Cache-Control', value: 'no-store, private' }] },
      { source: '/cliente', headers: [{ key: 'Cache-Control', value: 'no-store, private' }] },
    ];
  },
  async rewrites() {
    return [{ source: '/api-proxy/:path*', destination: `${apiUpstream}/:path*` }];
  },
  experimental: { optimizePackageImports: ['lucide-react', 'recharts'] },
};
module.exports = nextConfig;
