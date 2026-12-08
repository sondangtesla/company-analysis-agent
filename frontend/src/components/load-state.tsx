"use client";

import { Button } from "@/components/ui/button";
import { t } from "@/lib/i18n";

/** Loading and error states shared by every page (step 4.8). Renders nothing once data is there. */
export function LoadState({
  loading,
  error,
  onRetry,
}: {
  loading: boolean;
  error?: string;
  onRetry?: () => void;
}) {
  if (loading) {
    return <p className="py-8 text-sm text-muted-foreground">{t.common.loading}</p>;
  }
  if (error) {
    return (
      <div className="flex items-center gap-3 rounded-lg border border-destructive/40 px-4 py-3 text-sm">
        <span>
          {t.common.error}: {error}
        </span>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            {t.common.retry}
          </Button>
        )}
      </div>
    );
  }
  return null;
}
