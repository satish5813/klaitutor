import type { Metadata, Viewport } from "next";
import { PasswordGate } from "@/components/password-gate";
import { Providers } from "@/lib/session";
import "katex/dist/katex.min.css";
import "./globals.css";

export const metadata: Metadata = { title: "Study space", description: "Adaptive course study space" };
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body className="min-h-screen">
        <Providers><PasswordGate>{children}</PasswordGate></Providers>
      </body>
    </html>
  );
}
