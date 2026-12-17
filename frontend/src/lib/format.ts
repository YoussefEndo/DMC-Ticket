import type { IncidentType, TicketStatus, ValidationStatus } from "@/types/api";

export const ticketStatusLabels: Record<TicketStatus, string> = {
  NOUVEAU: "Nouveau",
  EN_COURS: "En cours",
  EN_ATTENTE_VALIDATION: "En attente de validation",
  CLOTURE: "Clôturé",
};

export const ticketStatusTone: Record<TicketStatus, "neutral" | "info" | "warning" | "success"> = {
  NOUVEAU: "neutral",
  EN_COURS: "info",
  EN_ATTENTE_VALIDATION: "warning",
  CLOTURE: "success",
};

export const validationStatusLabels: Record<ValidationStatus, string> = {
  PENDING: "En attente",
  APPROVED: "Approuvée",
  REJECTED: "Rejetée",
};

export const incidentTypeLabels: Record<IncidentType, string> = {
  ERRONEOUS_DECLARATION: "Déclaration erronée",
  MISSING_DECLARATION: "Non-déclaration",
  NEW_MOLD_VALIDATION: "Nouvelle validation de moule",
  OTHER: "Autre",
};

export const INCIDENT_TYPES: IncidentType[] = [
  "ERRONEOUS_DECLARATION",
  "MISSING_DECLARATION",
  "NEW_MOLD_VALIDATION",
  "OTHER",
];

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  return new Intl.DateTimeFormat("fr-FR", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} o`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} Ko`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} Mo`;
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}
