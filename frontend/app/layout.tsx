import type { Metadata, Viewport } from "next";
import "@fontsource-variable/atkinson-hyperlegible-next";
import "./globals.css";

export const metadata: Metadata = {
  title: "RSI Monitor",
  description: "Detección de fatiga muscular con BITalino (algoritmo Ver 4.6)",
  icons: { icon: "/icono.svg" },
};

export const viewport: Viewport = {
  themeColor: "#0f2a26",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="es">
      <body>{children}</body>
    </html>
  );
}
