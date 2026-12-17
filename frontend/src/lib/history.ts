import {
  formatDateTime,
  incidentTypeLabels,
  shortId,
  ticketStatusLabels,
} from "@/lib/format";
import type {
  IncidentType,
  TicketHistory,
  TicketStatus,
} from "@/types/api";

export const historyActionLabels: Record<string, string> = {
  TICKET_CREATED: "Ticket créé",
  DECLARATION_UPDATED: "Déclaration mise à jour",
  TICKET_UPDATED: "Ticket mis à jour",
  ASSIGNMENT_CHANGED: "Assignation modifiée",
  STATUS_CHANGED: "Statut modifié",
  TICKET_CLOSED: "Ticket clôturé",
  TICKET_CANCELLED: "Ticket annulé",
  ATTACHMENT_UPLOADED: "Capture ajoutée",
  ATTACHMENT_DELETED: "Capture supprimée",
  ATTACHMENT_VALIDATED: "Capture approuvée",
  ATTACHMENT_REJECTED: "Capture rejetée",
};

const fieldLabels: Record<string, string> = {
  incident_start_datetime: "Date/heure début anomalie",
  machine_id: "Machine",
  mold_id: "Moule",
  references_to_declare: "Références",
  description: "Description",
  error_message: "Message d'erreur",
  incident_type: "Type de demande",
  assigned_to: "Assigné à",
  status: "Statut",
  declaration_completeness: "Complétude",
};

function parseValue(raw: string | null): unknown {
  if (raw === null || raw === undefined || raw === "") return null;
  try {
    return JSON.parse(raw);
  } catch {
    return raw;
  }
}

function formatScalar(
  field: string | null,
  value: unknown,
  userNames?: Record<string, string>,
): string {
  if (value === null || value === undefined || value === "") {
    if (field === "incident_type") return "Non classé";
    if (field === "assigned_to") return "Non assigné";
    if (field === "error_message") return "Aucun";
    return "—";
  }
  if (field === "status" && typeof value === "string") {
    return ticketStatusLabels[value as TicketStatus] ?? value;
  }
  if (field === "incident_type" && typeof value === "string") {
    return incidentTypeLabels[value as IncidentType] ?? value;
  }
  if (field === "incident_start_datetime" && typeof value === "string") {
    return formatDateTime(value);
  }
  if (field === "assigned_to" && typeof value === "string") {
    return userNames?.[value] ?? shortId(value);
  }
  if (Array.isArray(value)) {
    return value.length ? value.join(", ") : "—";
  }
  if (typeof value === "object") {
    return JSON.stringify(value);
  }
  const text = String(value);
  return text.length > 160 ? `${text.slice(0, 160)}…` : text;
}

export type HistoryDetail = {
  field: string;
  label: string;
  from?: string;
  to?: string;
};

export function describeHistoryEntry(
  entry: TicketHistory,
  userNames?: Record<string, string>,
): { actionLabel: string; details: HistoryDetail[] } {
  const actionLabel = historyActionLabels[entry.action] ?? entry.action;
  const oldValue = parseValue(entry.old_value);
  const newValue = parseValue(entry.new_value);

  if (entry.action === "TICKET_CREATED") {
    return {
      actionLabel,
      details: newValue && typeof newValue === "object"
        ? [{ field: "status", label: "Statut initial", to: "Nouveau" }]
        : [],
    };
  }

  if (entry.action === "STATUS_CHANGED" || entry.action === "TICKET_CANCELLED") {
    return {
      actionLabel,
      details: [
        {
          field: "status",
          label: "Statut",
          from: formatScalar("status", oldValue, userNames),
          to: formatScalar("status", newValue, userNames),
        },
      ],
    };
  }

  if (entry.action === "ASSIGNMENT_CHANGED") {
    return {
      actionLabel,
      details: [
        {
          field: "assigned_to",
          label: "Assignation",
          from: formatScalar("assigned_to", oldValue, userNames),
          to: formatScalar("assigned_to", newValue, userNames),
        },
      ],
    };
  }

  if (entry.action === "TICKET_CLOSED") {
    const count =
      newValue && typeof newValue === "object" && "approved_screenshot_count" in newValue
        ? Number((newValue as { approved_screenshot_count?: unknown }).approved_screenshot_count ?? 0)
        : 0;
    return {
      actionLabel,
      details: count
        ? [{ field: "status", label: "Captures approuvées", to: String(count) }]
        : [],
    };
  }

  if (
    entry.action === "TICKET_UPDATED" ||
    entry.action === "DECLARATION_UPDATED"
  ) {
    if (
      oldValue &&
      newValue &&
      typeof oldValue === "object" &&
      typeof newValue === "object" &&
      !Array.isArray(oldValue) &&
      !Array.isArray(newValue)
    ) {
      const oldRecord = oldValue as Record<string, unknown>;
      const newRecord = newValue as Record<string, unknown>;
      const keys = Array.from(
        new Set([...Object.keys(oldRecord), ...Object.keys(newRecord)]),
      ).sort();
      return {
        actionLabel,
        details: keys.map((key) => ({
          field: key,
          label: fieldLabels[key] ?? key,
          from: formatScalar(key, oldRecord[key], userNames),
          to: formatScalar(key, newRecord[key], userNames),
        })),
      };
    }
  }

  if (entry.action.startsWith("ATTACHMENT_")) {
    const details: HistoryDetail[] = [];
    if (entry.action === "ATTACHMENT_REJECTED") {
      if (typeof newValue === "string" && newValue.trim()) {
        details.push({ field: "comment", label: "Motif", to: newValue });
      } else if (
        newValue &&
        typeof newValue === "object" &&
        !Array.isArray(newValue)
      ) {
        const record = newValue as Record<string, unknown>;
        const comment = record.comment ?? record.reason;
        if (typeof comment === "string" && comment.trim()) {
          details.push({ field: "comment", label: "Motif", to: comment });
        }
      }
    } else if (entry.action === "ATTACHMENT_VALIDATED") {
      if (
        newValue &&
        typeof newValue === "object" &&
        !Array.isArray(newValue)
      ) {
        const record = newValue as Record<string, unknown>;
        const comment = record.comment;
        if (typeof comment === "string" && comment.trim()) {
          details.push({ field: "comment", label: "Commentaire", to: comment });
        }
      }
    }
    return { actionLabel, details };
  }

  if (entry.new_value) {
    return {
      actionLabel,
      details: [
        {
          field: "value",
          label: "Valeur",
          to: formatScalar(null, newValue, userNames),
        },
      ],
    };
  }

  return { actionLabel, details: [] };
}
