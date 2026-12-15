import type { Metadata, Viewport } from "next";
import { Hanken_Grotesk, Literata } from "next/font/google";
import { PasswordGate } from "@/components/password-gate";
import { Providers } from "@/lib/session";
import "katex/dist/katex.min.css";
import "./globals.css";

const hanken = Hanken_Grotesk({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--font-hanken", display: "swap" });
const literata = Literata({ subsets: ["latin"], variable: "--font-literata", display: "swap" }); // book face for the notes

export const metadata: Metadata = { title: `${process.env.NEXT_PUBLIC_PRODUCT || "Study space"}${process.env.NEXT_PUBLIC_BRAND ? ` · ${process.env.NEXT_PUBLIC_BRAND}` : ""}`, description: "Adaptive course study space", icons: process.env.NEXT_PUBLIC_BRAND ? { icon: "/brand/icon.png", apple: "/brand/icon.png" } : undefined };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${hanken.variable} ${literata.variable}`}>
      <body className="min-h-screen">
        <Providers><PasswordGate>{children}</PasswordGate></Providers>
      </body>
    </html>
  );
}
