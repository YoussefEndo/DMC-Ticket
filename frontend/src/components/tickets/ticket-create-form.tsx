"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { AlertCircle, Factory, FileText, Loader2, Plus, Send, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Field, FieldLabel, InlineAlert, Input, Select, Textarea } from "@/components/ui/form";
import { ticketsApi } from "@/lib/api/endpoints";
import { ApiError } from "@/lib/api/http";
import {
  DESCRIPTION_PRESETS,
  INCIDENT_TYPE_DESCRIPTION_PRESET,
} from "@/lib/description-presets";
import { INCIDENT_TYPES, incidentTypeLabels } from "@/lib/format";
import type { IncidentType } from "@/types/api";

const DESCRIPTION_MAX_LENGTH = 20_000;

export function TicketCreateForm() {
  const router = useRouter();
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  const [incidentStart, setIncidentStart] = useState("");
  const [machineId, setMachineId] = useState("");
  const [moldId, setMoldId] = useState("");
  const [refs, setRefs] = useState<string[]>([""]);
  const [description, setDescription] = useState("");
  const [incidentType, setIncidentType] = useState<IncidentType | "">("");
  const [errorMessage, setErrorMessage] = useState("");

  function clearError(key: string) {
    setFieldErrors((prev) => {
      if (!prev[key]) return prev;
      const next = { ...prev };
      delete next[key];
      return next;
    });
  }

  function setRef(index: number, value: string) {
    setRefs((prev) => prev.map((ref, i) => (i === index ? value : ref)));
    clearError("references_to_declare");
  }
  function addRef() {
    setRefs((prev) => [...prev, ""]);
  }
  function removeRef(index: number) {
    setRefs((prev) => (prev.length === 1 ? prev : prev.filter((_, i) => i !== index)));
  }
  function applyIncidentType(value: string) {
    const nextType = value as IncidentType | "";
    setIncidentType(nextType);
    if (!nextType) {
      clearError("incident_type");
      return;
    }
    const preset = INCIDENT_TYPE_DESCRIPTION_PRESET[nextType];
    const currentDescription = description.trim();
    if (
      preset &&
      (!currentDescription ||
        (DESCRIPTION_PRESETS as readonly string[]).includes(currentDescription))
    ) {
      setDescription(preset);
    }
    setFieldErrors((prev) => {
      const next = { ...prev };
      if (next.incident_type) delete next.incident_type;
      if (preset && next.description) delete next.description;
      return next;
    });
  }
  function handleDescriptionChange(value: string) {
    setDescription(value);
    clearError("description");
  }

  function validate(): boolean {
    const next: Record<string, string> = {};
    if (!incidentStart) {
      next.incident_start_datetime = "La date/heure de début de l'anomalie est obligatoire.";
    } else {
      const dt = new Date(incidentStart);
      if (Number.isNaN(dt.getTime())) {
        next.incident_start_datetime = "Date/heure invalide.";
      } else if (dt.getTime() > Date.now() + 60_000) {
        next.incident_start_datetime = "La date/heure ne peut pas être dans le futur.";
      }
    }
    if (!machineId.trim()) next.machine_id = "L'ID machine est obligatoire.";
    if (!moldId.trim()) next.mold_id = "L'ID moule est obligatoire.";
    const cleanRefs = refs.map((ref) => ref.trim()).filter(Boolean);
    if (cleanRefs.length === 0) {
      next.references_to_declare = "Au moins une référence est obligatoire.";
    }
    if (!incidentType) next.incident_type = "Le type de demande est obligatoire.";
    if (!description.trim()) next.description = "La description détaillée est obligatoire.";
    setFieldErrors(next);
    return Object.keys(next).length === 0;
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setError(null);
    if (!validate()) return;
    setSubmitting(true);
    try {
      const cleanRefs = refs.map((ref) => ref.trim()).filter(Boolean);
      const ticket = await ticketsApi.create({
        incident_start_datetime: new Date(incidentStart).toISOString(),
        machine_id: machineId.trim(),
        mold_id: moldId.trim(),
        references_to_declare: cleanRefs,
        description: description.trim(),
        error_message: errorMessage.trim() || null,
        incident_type: incidentType || null,
      });
      router.push(`/tickets/${ticket.id}?created=1`);
      router.refresh();
    } catch (err) {
      if (err instanceof ApiError) setError(err.detail);
      else setError("Impossible de créer le ticket.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form onSubmit={onSubmit} className="space-y-6" noValidate>
      {error ? (
        <InlineAlert variant="danger" title="Création impossible">
          {error}
        </InlineAlert>
      ) : null}

      <section>
        <div className="mb-4 flex items-start gap-2.5">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
            <Factory className="size-4" aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-[14px] font-semibold tracking-[-0.01em] text-foreground">
              Identification de l&apos;anomalie
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Date, machine et moule concernés par l&apos;incident.
            </p>
          </div>
        </div>
        <div className="grid gap-4 md:grid-cols-3">
          <Field
            label="Date/Heure de début de l'anomalie"
            htmlFor="ticket-incident-start"
            required
            error={fieldErrors.incident_start_datetime}
          >
            <Input
              id="ticket-incident-start"
              type="datetime-local"
              value={incidentStart}
              onChange={(e) => {
                setIncidentStart(e.target.value);
                clearError("incident_start_datetime");
              }}
              required
              aria-invalid={Boolean(fieldErrors.incident_start_datetime)}
            />
          </Field>

          <Field
            label="ID Machine"
            htmlFor="ticket-machine-id"
            required
            error={fieldErrors.machine_id}
          >
            <Input
              id="ticket-machine-id"
              value={machineId}
              onChange={(e) => {
                setMachineId(e.target.value);
                clearError("machine_id");
              }}
              required
              maxLength={50}
              placeholder="Ex. 1301T"
              aria-invalid={Boolean(fieldErrors.machine_id)}
            />
          </Field>

          <Field
            label="ID Moule"
            htmlFor="ticket-mold-id"
            required
            error={fieldErrors.mold_id}
          >
            <Input
              id="ticket-mold-id"
              value={moldId}
              onChange={(e) => {
                setMoldId(e.target.value);
                clearError("mold_id");
              }}
              required
              maxLength={50}
              placeholder="Ex. 5917"
              aria-invalid={Boolean(fieldErrors.mold_id)}
            />
          </Field>
        </div>
      </section>

      <div className="border-t border-border" />

      <section>
        <div className="mb-4 flex items-start gap-2.5">
          <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
            <FileText className="size-4" aria-hidden="true" />
          </span>
          <div>
            <h2 className="text-[14px] font-semibold tracking-[-0.01em] text-foreground">
              Détail de la déclaration
            </h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Références, nature de la demande et description des éléments constatés.
            </p>
          </div>
        </div>

        <div className="space-y-5">
          <div>
            <FieldLabel required>Références à déclarer</FieldLabel>
            <div className="space-y-2">
              {refs.map((ref, idx) => (
                <div key={idx} className="flex items-center gap-2">
                  <Input
                    value={ref}
                    onChange={(e) => setRef(idx, e.target.value)}
                    required={idx === 0}
                    maxLength={120}
                    placeholder="Ex. 409350203NTN"
                    aria-label={`Référence à déclarer ${idx + 1}`}
                    aria-invalid={Boolean(fieldErrors.references_to_declare)}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    onClick={() => removeRef(idx)}
                    disabled={refs.length === 1}
                    aria-label={`Supprimer la référence ${idx + 1}`}
                    title={`Supprimer la référence ${idx + 1}`}
                    className="shrink-0"
                  >
                    <Trash2 aria-hidden="true" />
                  </Button>
                </div>
              ))}
            </div>
            <div className="mt-2">
              <Button type="button" variant="outline" size="sm" onClick={addRef}>
                <Plus aria-hidden="true" />
                Ajouter une référence
              </Button>
            </div>
            {fieldErrors.references_to_declare ? (
              <p
                className="mt-1.5 flex items-center gap-1.5 text-xs font-medium text-red-600"
                role="alert"
              >
                <AlertCircle className="size-3.5 shrink-0" aria-hidden="true" />
                {fieldErrors.references_to_declare}
              </p>
            ) : null}
          </div>

          <div className="grid gap-4">
            <Field
              label="Type de demande"
              htmlFor="ticket-incident-type"
              required
              error={fieldErrors.incident_type}
              hint="Le type préremplit la description si elle est vide ou correspond déjà à un modèle. L'administrateur pourra le corriger si besoin."
            >
              <Select
                id="ticket-incident-type"
                value={incidentType}
                onChange={(e) => applyIncidentType(e.target.value)}
                required
                aria-invalid={Boolean(fieldErrors.incident_type)}
              >
                <option value="">Sélectionner un type…</option>
                {INCIDENT_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {incidentTypeLabels[type]}
                  </option>
                ))}
              </Select>
            </Field>

            <Field
              label="Description détaillée"
              htmlFor="ticket-description"
              required
              error={fieldErrors.description}
            >
              <Textarea
                id="ticket-description"
                value={description}
                onChange={(e) => handleDescriptionChange(e.target.value)}
                required
                rows={6}
                maxLength={DESCRIPTION_MAX_LENGTH}
                placeholder="Décrivez la nature de l'incident (déclaration erronée, non-déclaration) et les éléments constatés..."
                aria-invalid={Boolean(fieldErrors.description)}
                className="min-h-[140px] resize-y"
              />
            </Field>

            <Field
              label="Message d'erreur affiché"
              htmlFor="ticket-error-message"
              hint="Facultatif — copiez le message d'erreur affiché par le système DMC, si disponible."
            >
              <Textarea
                id="ticket-error-message"
                value={errorMessage}
                onChange={(e) => setErrorMessage(e.target.value)}
                rows={3}
                placeholder="Copiez le message d'erreur affiché par le système DMC, si disponible (facultatif)"
                className="resize-y"
              />
            </Field>
          </div>
        </div>
      </section>

      <div className="flex flex-wrap items-center gap-3 border-t border-border pt-5">
        <Button type="submit" disabled={submitting}>
          {submitting ? (
            <Loader2 className="animate-spin" aria-hidden="true" />
          ) : (
            <Send aria-hidden="true" />
          )}
          Soumettre la demande
        </Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => router.back()}
          disabled={submitting}
        >
          Annuler
        </Button>
        <p className="text-xs leading-relaxed text-muted-foreground">
          Les champs marqués d&apos;un astérisque (*) sont obligatoires. Le numéro DMC sera
          généré automatiquement.
        </p>
      </div>
    </form>
  );
}
