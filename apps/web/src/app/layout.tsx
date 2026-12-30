import React, { Suspense } from "react";
import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { IntelProvider } from "@/components/shell/intel-context";
import { AppShell } from "@/components/shell/app-shell";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "APILA — Autonomous Product Intelligence & Living Architecture",
  description:
    "Enterprise command centre for autonomous, evidence-backed product research, version lineage, quality gates, and living technical documentation.",
};

// Apply persisted theme before first paint to prevent flash of wrong theme.
const THEME_INIT_SCRIPT = `(function(){try{var t=localStorage.getItem('apila.theme');if(t!=='light'&&t!=='dark'){t='dark';}var r=document.documentElement;r.setAttribute('data-theme',t);if(t==='dark'){r.classList.add('dark');}else{r.classList.remove('dark');}}catch(e){}})();`;

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      data-theme="dark"
      suppressHydrationWarning
      className={`${inter.variable} ${jetbrainsMono.variable} dark h-full`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-full bg-[var(--bg-canvas)] text-[var(--text-primary)] antialiased">
        <IntelProvider>
          <AppShell>
            <Suspense fallback={<div className="min-h-screen bg-[var(--bg-canvas)]" />}>
              {children}
            </Suspense>
          </AppShell>
        </IntelProvider>
      </body>
    </html>
  );
}
