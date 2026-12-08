import { Suspense } from "react";

import { LoadState } from "@/components/load-state";
import { ReportView } from "@/components/report/report-view";

/** Page 4: Report, linked from the digest email (`DASHBOARD_BASE_URL/reports/{review_id}`). */
export default function ReportPage({ params }: PageProps<"/reports/[reviewId]">) {
  return (
    <Suspense fallback={<LoadState loading />}>
      <Report params={params} />
    </Suspense>
  );
}

async function Report({ params }: { params: PageProps<"/reports/[reviewId]">["params"] }) {
  const { reviewId } = await params;
  return <ReportView reviewId={reviewId} />;
}
