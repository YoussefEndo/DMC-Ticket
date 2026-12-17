import type { IncidentType } from "@/types/api";

export const DESCRIPTION_PRESETS = [
  "Déclaration erronée",
  "Non-déclaration",
  "Configuration d'une nouvelle validation de moule",
] as const;

export const INCIDENT_TYPE_DESCRIPTION_PRESET: Partial<Record<IncidentType, string>> = {
  ERRONEOUS_DECLARATION: "Déclaration erronée",
  MISSING_DECLARATION: "Non-déclaration",
  NEW_MOLD_VALIDATION: "Configuration d'une nouvelle validation de moule",
};

export function getDescriptionPreset(value: string): string {
  return DESCRIPTION_PRESETS.find((preset) => preset === value) ?? "";
}
