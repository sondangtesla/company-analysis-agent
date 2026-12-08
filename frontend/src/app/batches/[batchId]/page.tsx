import { Suspense } from "react";

import { BatchView } from "@/components/batches/batch-view";
import { LoadState } from "@/components/load-state";

/** Page 3: batch detail. The param is read inside <Suspense> (Next.js Cache Components). */
export default function BatchPage({ params }: PageProps<"/batches/[batchId]">) {
  return (
    <Suspense fallback={<LoadState loading />}>
      <Batch params={params} />
    </Suspense>
  );
}

async function Batch({ params }: { params: PageProps<"/batches/[batchId]">["params"] }) {
  const { batchId } = await params;
  return <BatchView batchId={batchId} />;
}
