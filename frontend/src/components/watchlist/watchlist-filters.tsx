"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select";
import { t } from "@/lib/i18n";
import { EMPTY_FILTERS, type WatchlistFilters } from "@/lib/watchlist";

const f = t.watchlist.filters;

function Field({ label, htmlFor, children }: { label: string; htmlFor?: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label htmlFor={htmlFor} className="text-xs text-muted-foreground">
        {label}
      </Label>
      {children}
    </div>
  );
}

function Range({
  label,
  min,
  max,
  step,
  onChange,
}: {
  label: string;
  min: string;
  max: string;
  step: string;
  onChange: (min: string, max: string) => void;
}) {
  return (
    <Field label={label}>
      <div className="flex items-center gap-1">
        <Input
          type="number"
          step={step}
          placeholder={f.min}
          value={min}
          onChange={(e) => onChange(e.target.value, max)}
          className="h-8 w-20"
          aria-label={`${label} ${f.min}`}
        />
        <span className="text-muted-foreground">–</span>
        <Input
          type="number"
          step={step}
          placeholder={f.max}
          value={max}
          onChange={(e) => onChange(min, e.target.value)}
          className="h-8 w-20"
          aria-label={`${label} ${f.max}`}
        />
      </div>
    </Field>
  );
}

export function WatchlistFiltersBar({
  value,
  onChange,
  shown,
  total,
}: {
  value: WatchlistFilters;
  onChange: (next: WatchlistFilters) => void;
  shown: number;
  total: number;
}) {
  const set = (patch: Partial<WatchlistFilters>) => onChange({ ...value, ...patch });
  return (
    <div className="flex flex-wrap items-end gap-4 rounded-lg border p-3">
      <Field label={f.status} htmlFor="filter-status">
        <NativeSelect
          id="filter-status"
          size="sm"
          value={value.status}
          onChange={(e) => set({ status: e.target.value as WatchlistFilters["status"] })}
        >
          <NativeSelectOption value="">{f.all}</NativeSelectOption>
          <NativeSelectOption value="candidate">{t.relationshipStatus.candidate}</NativeSelectOption>
          <NativeSelectOption value="active_partner">{t.relationshipStatus.active_partner}</NativeSelectOption>
        </NativeSelect>
      </Field>
      <Field label={f.suggestion} htmlFor="filter-suggestion">
        <NativeSelect
          id="filter-suggestion"
          size="sm"
          value={value.suggestion}
          onChange={(e) => set({ suggestion: e.target.value as WatchlistFilters["suggestion"] })}
        >
          <NativeSelectOption value="">{f.all}</NativeSelectOption>
          <NativeSelectOption value="with">{f.withSuggestion}</NativeSelectOption>
          <NativeSelectOption value="without">{f.withoutSuggestion}</NativeSelectOption>
        </NativeSelect>
      </Field>
      <Field label={f.altmanZone} htmlFor="filter-altman">
        <NativeSelect
          id="filter-altman"
          size="sm"
          value={value.altmanZone}
          onChange={(e) => set({ altmanZone: e.target.value as WatchlistFilters["altmanZone"] })}
        >
          <NativeSelectOption value="">{f.all}</NativeSelectOption>
          <NativeSelectOption value="safe">{t.altmanZone.safe}</NativeSelectOption>
          <NativeSelectOption value="grey">{t.altmanZone.grey}</NativeSelectOption>
          <NativeSelectOption value="distress">{t.altmanZone.distress}</NativeSelectOption>
        </NativeSelect>
      </Field>
      <Range
        label={f.beta}
        min={value.betaMin}
        max={value.betaMax}
        step="0.1"
        onChange={(betaMin, betaMax) => set({ betaMin, betaMax })}
      />
      <Range
        label={f.relativeDrawdown}
        min={value.drawdownMin}
        max={value.drawdownMax}
        step="1"
        onChange={(drawdownMin, drawdownMax) => set({ drawdownMin, drawdownMax })}
      />
      <div className="ml-auto flex items-center gap-3">
        <span className="text-xs text-muted-foreground">{f.shown(shown, total)}</span>
        <Button variant="ghost" size="sm" onClick={() => onChange(EMPTY_FILTERS)}>
          {f.reset}
        </Button>
      </div>
    </div>
  );
}
