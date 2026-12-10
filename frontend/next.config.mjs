/** La interfaz se exporta como archivos estáticos (out/) que sirve el backend FastAPI. */
const nextConfig = {
  output: "export",
  images: { unoptimized: true },
  reactStrictMode: true,
};
export default nextConfig;
