import { Badge, type BadgeTone } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import type { IncidentType, TicketStatus, ValidationStatus } from "@/types/api";
import {
  incidentTypeLabels,
  ticketStatusLabels,
  ticketStatusTone,
  validationStatusLabels,
} from "@/lib/format";

const ticketToneToBadge: Record<
  "neutral" | "info" | "warning" | "success",
  BadgeTone
> = {
  neutral: "neutral",
  info: "info",
  warning: "warning",
  success: "success",
};

export function TicketStatusBadge({
  status,
  className,
}: {
  status: TicketStatus;
  className?: string;
}) {
  const tone = ticketToneToBadge[ticketStatusTone[status]] ?? "neutral";
  return (
    <Badge tone={tone} dot className={cn("py-0.5 text-[11px]", className)}>
      {ticketStatusLabels[status]}
    </Badge>
  );
}

export function ValidationStatusBadge({
  status,
  className,
}: {
  status: ValidationStatus;
  className?: string;
}) {
  const tone: BadgeTone =
    status === "APPROVED" ? "success" : status === "REJECTED" ? "danger" : "warning";
  return (
    <Badge tone={tone} dot className={cn("py-0.5 text-[11px]", className)}>
      {validationStatusLabels[status]}
    </Badge>
  );
}

export function IncidentTypeBadge({
  type,
  className,
}: {
  type: IncidentType | null;
  className?: string;
}) {
  return (
    <Badge
      tone={type ? "info" : "outline"}
      dot={Boolean(type)}
      className={cn("py-0.5 text-[11px]", className)}
    >
      {type ? incidentTypeLabels[type] : "Non classé"}
    </Badge>
  );
}
