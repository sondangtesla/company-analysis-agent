import type { Metadata } from "next";
import { Instrument_Sans } from "next/font/google";
import Link from "next/link";
import { Suspense } from "react";

import { MainNav, NavLinks } from "@/components/main-nav";
import { t } from "@/lib/i18n";

import "./globals.css";

/** One family (D4.18); the width axis gives the condensed ticker codes. */
const instrumentSans = Instrument_Sans({
  variable: "--font-sans",
  subsets: ["latin"],
  axes: ["wdth"],
});

export const metadata: Metadata = {
  title: t.app.title,
  description: t.app.description,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang={t.htmlLang} className={`${instrumentSans.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <header className="border-b bg-card">
          <div className="mx-auto flex h-14 w-full max-w-7xl items-stretch gap-6 px-4 sm:gap-8 sm:px-6">
            <Link href="/" className="flex items-center gap-2.5 text-[15px] font-semibold tracking-tight">
              <span aria-hidden className="flex h-5 items-stretch gap-[3px]">
                <span className="w-[3px] rounded-full bg-risk-high" />
                <span className="w-[3px] rounded-full bg-risk-medium" />
                <span className="w-[3px] rounded-full bg-risk-low" />
              </span>
              <span className="whitespace-nowrap max-sm:sr-only">{t.app.title}</span>
            </Link>
            <Suspense fallback={<NavLinks pathname="" />}>
              <MainNav />
            </Suspense>
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6">{children}</main>
      </body>
    </html>
  );
}
