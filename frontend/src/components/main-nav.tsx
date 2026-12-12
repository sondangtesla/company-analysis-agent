"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { t } from "@/lib/i18n";
import { cn } from "@/lib/utils";

const LINKS = [
  { href: "/", label: t.nav.watchlist, match: (p: string) => p === "/" || p.startsWith("/companies") },
  { href: "/batches", label: t.nav.batches, match: (p: string) => p.startsWith("/batches") || p.startsWith("/reports") },
  { href: "/compare", label: t.nav.compare, match: (p: string) => p.startsWith("/compare") },
];

/** Reads the URL, so the layout renders it inside <Suspense> (Cache Components). */
export function MainNav() {
  return <NavLinks pathname={usePathname()} />;
}

/** The links; also the Suspense fallback (no active link) while the URL is not known yet. */
export function NavLinks({ pathname }: { pathname: string }) {
  return (
    <nav className="flex items-stretch gap-6">
      {LINKS.map((link) => (
        <Link
          key={link.href}
          href={link.href}
          aria-current={link.match(pathname) ? "page" : undefined}
          className={cn(
            "flex items-center border-b-2 pt-0.5 text-sm whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
            link.match(pathname)
              ? "border-foreground font-medium text-foreground"
              : "border-transparent text-muted-foreground hover:text-foreground",
          )}
        >
          {link.label}
        </Link>
      ))}
    </nav>
  );
}
