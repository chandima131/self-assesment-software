/** @type {import('next').NextConfig} */
const nextConfig = {
  // Build to plain static files in out/, served by the Cloudflare Worker in ../cloudflare
  output: "export",
};
export default nextConfig;
