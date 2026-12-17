import {
  ArrowRightLeft,
  Ban,
  CheckCircle2,
  ChevronDown,
  FilePlus2,
  History,
  Paperclip,
  PencilLine,
  Trash2,
  UserCheck,
  XCircle,
  type LucideIcon,
} from "lucide-react";
import { useState } from "react";

import { UserAvatar } from "@/components/shared/user-avatar";
import { describeHistoryEntry, type HistoryDetail } from "@/lib/history";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { TicketHistory } from "@/types/api";

const actionIcons: Record<string, LucideIcon> = {
  TICKET_CREATED: FilePlus2,
  TICKET_UPDATED: PencilLine,
  DECLARATION_UPDATED: PencilLine,
  ASSIGNMENT_CHANGED: UserCheck,
  STATUS_CHANGED: ArrowRightLeft,
  TICKET_CLOSED: CheckCircle2,
  TICKET_CANCELLED: Ban,
  ATTACHMENT_UPLOADED: Paperclip,
  ATTACHMENT_DELETED: Trash2,
  ATTACHMENT_VALIDATED: CheckCircle2,
  ATTACHMENT_REJECTED: XCircle,
};

const actionTone: Record<string, string> = {
  TICKET_CREATED: "border-violet-200 bg-violet-50 text-violet-700",
  TICKET_UPDATED: "border-slate-200 bg-slate-50 text-slate-700",
  DECLARATION_UPDATED: "border-slate-200 bg-slate-50 text-slate-700",
  ASSIGNMENT_CHANGED: "border-slate-200 bg-slate-50 text-slate-700",
  STATUS_CHANGED: "border-indigo-200 bg-indigo-50 text-indigo-700",
  TICKET_CLOSED: "border-emerald-200 bg-emerald-50 text-emerald-700",
  TICKET_CANCELLED: "border-red-200 bg-red-50 text-red-700",
  ATTACHMENT_UPLOADED: "border-slate-200 bg-slate-50 text-slate-700",
  ATTACHMENT_DELETED: "border-red-200 bg-red-50 text-red-700",
  ATTACHMENT_VALIDATED: "border-emerald-200 bg-emerald-50 text-emerald-700",
  ATTACHMENT_REJECTED: "border-red-200 bg-red-50 text-red-700",
};

function HistoryDetails({
  entryId,
  details,
  collapsible,
}: {
  entryId: string;
  details: HistoryDetail[];
  collapsible: boolean;
}) {
  const [open, setOpen] = useState(false);
  const list = (
    <ul className="mt-2 space-y-1.5">
      {details.map((detail, detailIndex) => (
        <li
          key={`${entryId}-${detail.field}-${detailIndex}`}
          className="rounded-md border border-border bg-surface-subtle px-2.5 py-1.5 text-[11px] leading-relaxed"
        >
          <span className="font-medium text-foreground">{detail.label}</span>
          {detail.from !== undefined ? (
            <>
              {" : "}
              <span className="break-words text-muted-foreground line-through decoration-slate-300">
                {detail.from}
              </span>
              <span className="mx-1.5 text-muted-foreground">→</span>
              <span className="break-words text-foreground">{detail.to}</span>
            </>
          ) : (
            <>
              {" : "}
              <span className="break-words text-foreground">{detail.to}</span>
            </>
          )}
        </li>
      ))}
    </ul>
  );

  if (!collapsible) return list;

  return (
    <div className="mt-1.5">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="inline-flex items-center gap-1 rounded text-[11px] font-medium text-primary transition-colors hover:text-primary-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
      >
        <ChevronDown
          className={cn("size-3.5 transition-transform", open && "rotate-180")}
          aria-hidden="true"
        />
        {open ? "Masquer les modifications" : `Voir les modifications (${details.length})`}
      </button>
      {open ? list : null}
    </div>
  );
}

export function TicketHistoryTimeline({
  entries,
  userNames,
}: {
  entries: TicketHistory[];
  userNames?: Record<string, string>;
}) {
  if (entries.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center px-5 py-10 text-center">
        <span className="flex size-10 items-center justify-center rounded-lg border border-border bg-surface-inset">
          <History className="size-4 text-muted-foreground" aria-hidden="true" />
        </span>
        <p className="mt-3 text-[13px] text-muted-foreground">Aucun historique.</p>
      </div>
    );
  }

  return (
    <ol className="relative space-y-0">
      {entries.map((entry, index) => {
        const { actionLabel, details } = describeHistoryEntry(entry, userNames);
        const Icon = actionIcons[entry.action] ?? History;
        const tone =
          actionTone[entry.action] ?? "border-slate-200 bg-slate-50 text-slate-700";
        const collapsible =
          entry.action === "TICKET_UPDATED" ||
          entry.action === "DECLARATION_UPDATED" ||
          details.some(
            (detail) =>
              detail.field === "description" ||
              detail.field === "error_message" ||
              (detail.to?.length ?? 0) > 40 ||
              (detail.from?.length ?? 0) > 40,
          );
        return (
          <li key={entry.id} className="relative flex gap-3.5 pb-5 last:pb-1">
            {index < entries.length - 1 ? (
              <span
                aria-hidden="true"
                className="absolute left-[15px] top-9 h-[calc(100%-24px)] w-px bg-border"
              />
            ) : null}
            <span
              className={`relative z-10 mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full border ${tone}`}
            >
              <Icon className="size-3.5" aria-hidden="true" />
            </span>
            <div className="min-w-0 flex-1 pt-0.5">
              <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
                <p className="text-[13px] font-semibold text-foreground">{actionLabel}</p>
                <p className="text-[11px] tabular text-muted-foreground">
                  {formatDateTime(entry.created_at)}
                </p>
              </div>
              <div className="mt-1 flex items-center gap-1.5 text-[11px] text-muted-foreground">
                <UserAvatar name={entry.user.full_name} size="xs" />
                <span>{entry.user.full_name}</span>
              </div>
              {details.length > 0 ? (
                <HistoryDetails
                  entryId={entry.id}
                  details={details}
                  collapsible={collapsible}
                />
              ) : null}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
