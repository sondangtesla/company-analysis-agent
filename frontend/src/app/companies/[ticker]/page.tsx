import { Suspense } from "react";

import { CompanyView } from "@/components/company/company-view";
import { LoadState } from "@/components/load-state";

/** Page 2: Ticker detail. The ticker param is read inside <Suspense> (Next.js Cache Components). */
export default function CompanyPage({ params }: PageProps<"/companies/[ticker]">) {
  return (
    <Suspense fallback={<LoadState loading />}>
      <Company params={params} />
    </Suspense>
  );
}

async function Company({ params }: { params: PageProps<"/companies/[ticker]">["params"] }) {
  const { ticker } = await params;
  return <CompanyView ticker={decodeURIComponent(ticker)} />;
}
