import { Check } from "lucide-react";

import { cn } from "@/lib/utils";
import type { TicketStatus } from "@/types/api";

const STEPS: { status: TicketStatus; label: string; hint: string }[] = [
  { status: "NOUVEAU", label: "Nouveau", hint: "Demande enregistrée" },
  { status: "EN_COURS", label: "En cours", hint: "Traitement par l'équipe" },
  {
    status: "EN_ATTENTE_VALIDATION",
    label: "En attente de validation",
    hint: "Capture(s) à vérifier",
  },
  { status: "CLOTURE", label: "Clôturé", hint: "Demande terminée" },
];

export function TicketWorkflowSteps({ status }: { status: TicketStatus }) {
  const currentIndex = STEPS.findIndex((step) => step.status === status);
  return (
    <ol className="space-y-0">
      {STEPS.map((step, index) => {
        const completed = index < currentIndex;
        const current = index === currentIndex;
        return (
          <li key={step.status} className="relative flex gap-3 pb-4 last:pb-0">
            {index < STEPS.length - 1 ? (
              <span
                aria-hidden="true"
                className={cn(
                  "absolute left-[11px] top-6 h-[calc(100%-12px)] w-px",
                  completed ? "bg-emerald-300" : "bg-border",
                )}
              />
            ) : null}
            <span
              className={cn(
                "relative z-10 flex size-6 shrink-0 items-center justify-center rounded-full border text-[10px] font-semibold",
                completed
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : current
                    ? "border-primary bg-primary text-primary-foreground shadow-[0_0_0_3px_rgba(105,65,198,0.14)]"
                    : "border-border bg-surface text-muted-foreground",
              )}
            >
              {completed ? (
                <Check className="size-3.5" aria-hidden="true" />
              ) : (
                index + 1
              )}
            </span>
            <div className="min-w-0 pt-0.5">
              <p
                className={cn(
                  "text-[13px] font-medium leading-5",
                  current ? "text-foreground" : completed ? "text-foreground" : "text-muted-foreground",
                )}
              >
                {step.label}
              </p>
              <p className="text-[11px] leading-4 text-muted-foreground">{step.hint}</p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
