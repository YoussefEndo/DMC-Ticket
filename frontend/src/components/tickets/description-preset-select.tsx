"use client";

import { Select } from "@/components/ui/form";
import { DESCRIPTION_PRESETS } from "@/lib/description-presets";

type Props = {
  id: string;
  value: string;
  onChange: (value: string) => void;
  className?: string;
};

export function DescriptionPresetSelect({ id, value, onChange, className }: Props) {
  return (
    <Select
      id={id}
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className={className}
    >
      <option value="">Sélectionner un modèle…</option>
      {DESCRIPTION_PRESETS.map((preset) => (
        <option key={preset} value={preset}>
          {preset}
        </option>
      ))}
    </Select>
  );
}
