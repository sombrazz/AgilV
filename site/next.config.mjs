import { fileURLToPath } from "node:url";
export default {
  output: "export",
  trailingSlash: true,
  outputFileTracingRoot: fileURLToPath(new URL(".", import.meta.url)),
  devIndicators: false,
  experimental: { cpus: 2 },
  webpack(config) {
    config.resolve.symlinks = false;
    config.resolveLoader.symlinks = false;
    return config;
  },
};
