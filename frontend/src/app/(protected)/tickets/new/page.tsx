import type { Metadata } from "next";
import { CheckCircle2, ClipboardCheck, FilePlus2, Info, ShieldCheck, UserCheck } from "lucide-react";

import { PageHeader } from "@/components/shared/feedback";
import { TicketCreateForm } from "@/components/tickets/ticket-create-form";
import { Card, CardContent, CardHeader } from "@/components/ui/card";

export const metadata: Metadata = { title: "Déclaration d'incident DMC — UAP1" };

const nextSteps = [
  {
    icon: FilePlus2,
    title: "Enregistrement",
    description: "Votre demande reçoit un numéro DMC et passe au statut Nouveau.",
  },
  {
    icon: UserCheck,
    title: "Prise en charge",
    description: "Un administrateur assigne et traite le ticket.",
  },
  {
    icon: ClipboardCheck,
    title: "Capture et validation",
    description: "Une capture vous est demandée puis vérifiée par l'administrateur.",
  },
  {
    icon: CheckCircle2,
    title: "Clôture",
    description: "Le ticket est clôturé dès qu'une capture est approuvée.",
  },
];

export default function NewTicketPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Demandeur · Déclaration"
        title="Déclaration d'un incident DMC — UAP1"
        description="Veuillez renseigner les informations suivantes afin de déclarer un incident DMC. Les informations fournies permettront à l'équipe responsable d'analyser et de traiter votre demande."
      />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Card>
          <CardHeader
            icon={<FilePlus2 aria-hidden="true" />}
            title="Formulaire de déclaration"
            description="Les champs marqués d'un astérisque (*) sont obligatoires."
          />
          <CardContent className="p-5 sm:p-6">
            <TicketCreateForm />
          </CardContent>
        </Card>

        <aside className="space-y-6">
          <Card>
            <CardHeader
              icon={<ClipboardCheck aria-hidden="true" />}
              title="Ce qui se passe ensuite"
              description="Le parcours de votre demande."
            />
            <CardContent>
              <ol className="space-y-4">
                {nextSteps.map((step, index) => {
                  const Icon = step.icon;
                  return (
                    <li key={step.title} className="flex gap-3">
                      <span className="flex size-7 shrink-0 items-center justify-center rounded-md border border-border bg-surface-subtle text-muted-foreground">
                        <Icon className="size-3.5" aria-hidden="true" />
                      </span>
                      <div className="min-w-0">
                        <p className="text-[13px] font-medium leading-5 text-foreground">
                          {index + 1}. {step.title}
                        </p>
                        <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                          {step.description}
                        </p>
                      </div>
                    </li>
                  );
                })}
              </ol>
            </CardContent>
          </Card>

          <Card>
            <CardHeader
              icon={<Info aria-hidden="true" />}
              title="Bon à savoir"
              description="Informations utiles avant l'envoi."
            />
            <CardContent className="space-y-3 text-xs leading-relaxed text-muted-foreground">
              <p className="flex items-start gap-2">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
                Vous pourrez modifier votre déclaration tant que le ticket est au statut
                Nouveau.
              </p>
              <p className="flex items-start gap-2">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
                Le type de demande choisi pourra être corrigé par un administrateur si
                nécessaire.
              </p>
              <p className="flex items-start gap-2">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden="true" />
                Les captures d&apos;écran sont ajoutées depuis le détail du ticket.
              </p>
            </CardContent>
          </Card>
        </aside>
      </div>
    </div>
  );
}
