import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "OrderRescue",
  description: "AI agent dashboard for order problem resolution",
};

const NAV = [
  { href: "/", label: "Incidents" },
  { href: "/approvals", label: "Approvals" },
  { href: "/metrics", label: "Metrics" },
  { href: "/simulate", label: "Simulate" },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">
        <nav
          className="flex items-center gap-6 px-6 py-3 border-b"
          style={{ borderColor: "var(--border)", background: "var(--card)" }}
        >
          <span className="font-bold text-lg" style={{ color: "var(--accent)" }}>
            OrderRescue
          </span>
          {NAV.map((n) => (
            <Link
              key={n.href}
              href={n.href}
              className="text-sm hover:underline"
              style={{ color: "var(--muted)" }}
            >
              {n.label}
            </Link>
          ))}
        </nav>
        <main className="flex-1 p-6">{children}</main>
      </body>
    </html>
  );
}
