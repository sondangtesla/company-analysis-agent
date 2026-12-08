import { Suspense } from "react";

import { DecideView } from "@/components/batches/decide-view";
import { LoadState } from "@/components/load-state";

/** Decision page (D4.19): the digest email links here. The param is read inside <Suspense> (Cache Components). */
export default function DecidePage({ params }: PageProps<"/batches/[batchId]/decide">) {
  return (
    <Suspense fallback={<LoadState loading />}>
      <Decide params={params} />
    </Suspense>
  );
}

async function Decide({ params }: { params: PageProps<"/batches/[batchId]/decide">["params"] }) {
  const { batchId } = await params;
  return <DecideView batchId={batchId} />;
}
