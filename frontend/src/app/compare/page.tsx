import { Suspense } from "react";

import { CompareForm } from "@/components/compare/compare-view";
import { ComparisonResult } from "@/components/compare/comparison-result";
import { LoadState } from "@/components/load-state";
import { t } from "@/lib/i18n";

/** Page 5: Company comparison. The comparison on screen is the `id` of the URL, so it can be shared or reloaded. */
export default function ComparePage({ searchParams }: PageProps<"/compare">) {
  return (
    <section className="space-y-6">
      <div>
        <h1 className="font-heading text-2xl font-semibold tracking-tight">{t.compare.title}</h1>
        <p className="text-sm text-muted-foreground">{t.compare.intro}</p>
      </div>
      <CompareForm />
      <Suspense fallback={<LoadState loading />}>
        <Chosen searchParams={searchParams} />
      </Suspense>
    </section>
  );
}

async function Chosen({ searchParams }: { searchParams: PageProps<"/compare">["searchParams"] }) {
  const { id } = await searchParams;
  return typeof id === "string" ? <ComparisonResult comparisonId={id} /> : null;
}
