import { AlertCircle, Inbox, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function PageHeader({
  eyebrow,
  title,
  description,
  actions,
  className,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  actions?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "mb-6 flex flex-wrap items-end justify-between gap-4 sm:mb-7",
        className,
      )}
    >
      <div className="min-w-0 max-w-3xl">
        {eyebrow ? (
          <div className="flex items-center gap-2">
            <span className="h-1 w-4 rounded-full bg-primary" aria-hidden="true" />
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-primary">
              {eyebrow}
            </p>
          </div>
        ) : null}
        <h1 className="mt-1.5 text-[24px] font-semibold leading-tight tracking-[-0.02em] text-foreground sm:text-[26px]">
          {title}
        </h1>
        {description ? (
          <p className="mt-1.5 max-w-2xl text-[13px] leading-relaxed text-muted-foreground">
            {description}
          </p>
        ) : null}
      </div>
      {actions ? (
        <div className="flex flex-wrap items-center gap-2">{actions}</div>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  icon: Icon = Inbox,
  action,
  className,
}: {
  title: string;
  description?: string;
  icon?: LucideIcon;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center px-5 py-14 text-center",
        className,
      )}
    >
      <span className="flex size-12 items-center justify-center rounded-xl border border-border bg-gradient-to-b from-surface to-surface-inset shadow-card">
        <Icon className="size-5 text-muted-foreground" aria-hidden="true" />
      </span>
      <p className="mt-4 text-sm font-semibold text-foreground">{title}</p>
      {description ? (
        <p className="mt-1 max-w-sm text-xs leading-relaxed text-muted-foreground">
          {description}
        </p>
      ) : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry?: () => void;
}) {
  return (
    <div className="flex flex-col items-center justify-center px-5 py-12 text-center">
      <span className="flex size-12 items-center justify-center rounded-xl border border-red-200 bg-red-50">
        <AlertCircle className="size-5 text-red-600" aria-hidden="true" />
      </span>
      <p className="mt-4 text-sm font-semibold text-foreground">
        Impossible de charger les données
      </p>
      <p className="mt-1 max-w-md text-xs leading-relaxed text-muted-foreground">{message}</p>
      {onRetry ? (
        <Button variant="outline" size="sm" onClick={onRetry} className="mt-4">
          Réessayer
        </Button>
      ) : null}
    </div>
  );
}

export function LoadingBlock({ label = "Chargement..." }: { label?: string }) {
  return (
    <div
      role="status"
      className="flex items-center justify-center px-5 py-12 text-[13px] text-muted-foreground"
    >
      <span className="inline-flex items-center gap-2.5">
        <span className="size-4 animate-spin rounded-full border-2 border-border border-t-primary" />
        {label}
      </span>
    </div>
  );
}
