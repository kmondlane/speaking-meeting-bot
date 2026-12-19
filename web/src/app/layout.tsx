import type { Metadata, Viewport } from "next";
import { Manrope, Noto_Serif } from "next/font/google";
import "./globals.css";
import { QueryProvider } from "@/providers/query-provider";
import { RAIL_SCRIPT } from "@/components/navigation/rail-script";

// Typefaces from the Stitch design export: Noto Serif for display, Manrope for body.
const notoSerif = Noto_Serif({
  subsets: ["latin"],
  variable: "--font-serif",
  display: "swap",
});
const manrope = Manrope({
  subsets: ["latin"],
  variable: "--font-sans",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Diadi",
  description:
    "Look after the relationships that matter to you: how things stand, what to say next, and a neutral facilitator for the harder conversations",
};

// viewport-fit=cover lets the bottom bar sit under the iPhone home indicator
// and pad itself clear of it (env(safe-area-inset-bottom)).
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: "#F8F6F2",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    // The script below marks <html> before React sees it.
    <html lang="en" suppressHydrationWarning>
      <body
        className={`${notoSerif.variable} ${manrope.variable} font-sans antialiased`}
      >
        <script dangerouslySetInnerHTML={{ __html: RAIL_SCRIPT }} />
        <QueryProvider>{children}</QueryProvider>
      </body>
    </html>
  );
}
