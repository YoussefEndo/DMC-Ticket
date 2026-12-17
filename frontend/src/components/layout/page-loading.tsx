import { Loader2 } from "lucide-react";

import { DetailSkeleton, Skeleton } from "@/components/ui/skeleton";

export function FullPageLoader() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 bg-background">
      <span className="flex size-11 items-center justify-center overflow-hidden rounded-xl bg-white shadow-card ring-1 ring-border">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/enteor_logo.jpeg" alt="Enteor" className="h-full w-full object-contain" />
      </span>
      <div className="flex items-center gap-2 text-[13px] text-muted-foreground">
        <Loader2 className="size-4 animate-spin text-primary" aria-hidden="true" />
        <span className="sr-only">Chargement…</span>
        Chargement…
      </div>
    </div>
  );
}

export function ContentLoader() {
  return (
    <div className="flex min-h-64 items-center justify-center" role="status">
      <Loader2 className="size-5 animate-spin text-primary" aria-hidden="true" />
      <span className="sr-only">Chargement…</span>
    </div>
  );
}

export function PageLoadingSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Chargement de la page">
      <div className="space-y-2.5">
        <Skeleton className="h-3 w-28" />
        <Skeleton className="h-7 w-64" />
        <Skeleton className="h-4 w-96 max-w-full" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {Array.from({ length: 5 }).map((_, index) => (
          <div key={index} className="rounded-lg border border-border bg-surface p-4">
            <Skeleton className="h-3 w-20" />
            <Skeleton className="mt-3 h-7 w-12" />
          </div>
        ))}
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="rounded-lg border border-border bg-surface p-5 xl:col-span-2">
          <Skeleton className="h-4 w-40" />
          <div className="mt-5 space-y-3">
            {Array.from({ length: 5 }).map((_, index) => (
              <Skeleton key={index} className="h-10 w-full" />
            ))}
          </div>
        </div>
        <div className="rounded-lg border border-border bg-surface p-5">
          <Skeleton className="h-4 w-32" />
          <div className="mt-5 space-y-3">
            {Array.from({ length: 4 }).map((_, index) => (
              <Skeleton key={index} className="h-8 w-full" />
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

export function TicketDetailSkeleton() {
  return <DetailSkeleton />;
}
