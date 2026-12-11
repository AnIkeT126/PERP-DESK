import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Perp Desk | Paper Trading Research",
  description: "Multi-agent perpetuals research terminal with deterministic risk controls.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
