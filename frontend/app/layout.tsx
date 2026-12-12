import type { Metadata, Viewport } from "next";
import "@fontsource-variable/manrope";
import "@fontsource-variable/inter";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "@fontsource/ibm-plex-mono/600.css";
import { Toaster } from "@/components/ui/sonner";
import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "SEZLink — Industrial Collaboration Intelligence",
    template: "%s · SEZLink",
  },
  description:
    "An industrial intelligence platform helping Johor SMEs understand their capabilities from their own documents, discover procurement opportunities and build stronger industrial partnerships.",
};

export const viewport: Viewport = {
  themeColor: "#101D2D",
  colorScheme: "light",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  // A browser or one of its extensions may add a class to <html> before React loads. That difference is not an
  // error in this page, so it is not raised as one.
  return (
    <html lang="en" data-scroll-behavior="smooth" className="h-full antialiased" suppressHydrationWarning>
      <body className="min-h-full flex flex-col bg-canvas text-ink">
        {children}
        <Toaster position="bottom-right" />
      </body>
    </html>
  );
}
