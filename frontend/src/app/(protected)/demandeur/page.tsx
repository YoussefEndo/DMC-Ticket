import {
  CheckCircle2,
  Clock3,
  EyeOff,
  FilePlus2,
  Hourglass,
  Inbox,
  LifeBuoy,
  LockKeyhole,
  Plus,
  Route,
  ShieldCheck,
  Ticket,
  type LucideIcon,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { PageHeader, EmptyState } from "@/components/shared/feedback";
import { IncidentTypeBadge, TicketStatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { serverApiFetchSafe } from "@/lib/api/server";
import { requirePageUser } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { formatDateTime } from "@/lib/format";
import type { TicketListResponse } from "@/types/api";

export const metadata: Metadata = {
  title: "Demandeur",
};

async function getCount(status?: string): Promise<number | null> {
  const q = status
    ? `?status=${encodeURIComponent(status)}&page=1&page_size=1`
    : "?page=1&page_size=1";
  const res = await serverApiFetchSafe<TicketListResponse>(`/tickets${q}`);
  return res.data?.total ?? null;
}

type StatCard = {
  label: string;
  value: number | null;
  href: string;
  icon: LucideIcon;
  iconClass: string;
  valueClass?: string;
};

const journeySteps = [
  {
    title: "Déclaration",
    description: "Vous créez votre ticket avec les champs DMC et le type de demande.",
  },
  {
    title: "Prise en charge",
    description: "L'équipe administrateur assigne et traite la demande.",
  },
  {
    title: "Validation",
    description: "Vous ajoutez une capture, puis l'administrateur l'approuve.",
  },
  {
    title: "Clôture",
    description: "Le ticket est clôturé avec au moins une capture approuvée.",
  },
];

export default async function RequesterDashboardPage() {
  const user = await requirePageUser("DEMANDEUR");
  const [total, nouveau, enCours, attente, cloture, recent] = await Promise.all([
    getCount(),
    getCount("NOUVEAU"),
    getCount("EN_COURS"),
    getCount("EN_ATTENTE_VALIDATION"),
    getCount("CLOTURE"),
    serverApiFetchSafe<TicketListResponse>(
      "/tickets?page=1&page_size=5&sort_by=created_at&sort_order=desc",
    ),
  ]);

  const stats: StatCard[] = [
    {
      label: "Total",
      value: total,
      href: "/tickets",
      icon: Ticket,
      iconClass: "bg-slate-100 text-slate-600",
    },
    {
      label: "Nouveaux",
      value: nouveau,
      href: "/tickets?status=NOUVEAU",
      icon: FilePlus2,
      iconClass: "bg-slate-100 text-slate-600",
    },
    {
      label: "En cours",
      value: enCours,
      href: "/tickets?status=EN_COURS",
      icon: Clock3,
      iconClass: "bg-violet-50 text-violet-700",
    },
    {
      label: "En attente de validation",
      value: attente,
      href: "/tickets?status=EN_ATTENTE_VALIDATION",
      icon: Hourglass,
      iconClass: "bg-amber-50 text-amber-600",
    },
    {
      label: "Clôturés",
      value: cloture,
      href: "/tickets?status=CLOTURE",
      icon: CheckCircle2,
      iconClass: "bg-emerald-50 text-emerald-600",
    },
  ];

  return (
    <div>
      <PageHeader
        eyebrow="Espace demandeur"
        title="Tableau de bord"
        description={`Bienvenue, ${user.full_name}. Suivez vos demandes DMC et l'avancement de leur traitement.`}
        actions={
          <Button asChild size="sm">
            <Link href="/tickets/new">
              <Plus aria-hidden="true" />
              Créer un ticket
            </Link>
          </Button>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {stats.map((stat) => {
          const Icon = stat.icon;
          return (
            <Link key={stat.label} href={stat.href} className="group block">
              <Card className="h-full p-4 transition-all duration-150 group-hover:border-primary/30 group-hover:shadow-raised">
                <div className="flex items-start justify-between gap-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {stat.label}
                  </p>
                  <span
                    className={cn(
                      "flex size-8 shrink-0 items-center justify-center rounded-lg",
                      stat.iconClass,
                    )}
                  >
                    <Icon className="size-4" aria-hidden="true" />
                  </span>
                </div>
                <p className="mt-2 text-[26px] font-semibold leading-none tracking-[-0.02em] tabular text-foreground">
                  {stat.value === null ? "—" : stat.value}
                </p>
                <p className="mt-3 text-[11px] font-medium text-muted-foreground transition-colors group-hover:text-primary">
                  Consulter les tickets
                </p>
              </Card>
            </Link>
          );
        })}
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <CardHeader
            icon={<Inbox aria-hidden="true" />}
            title="Mes tickets récents"
            description="Les 5 dernières demandes créées."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/tickets">Voir tout</Link>
              </Button>
            }
          />
          {recent.data?.items.length ? (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[680px] text-sm">
                <thead>
                  <tr className="border-b border-border bg-surface-subtle text-left text-[11px] uppercase tracking-wide text-muted-foreground">
                    <th className="px-5 py-2.5 font-semibold">Numéro</th>
                    <th className="px-5 py-2.5 font-semibold">Machine</th>
                    <th className="px-5 py-2.5 font-semibold">Moule</th>
                    <th className="px-5 py-2.5 font-semibold">Type</th>
                    <th className="px-5 py-2.5 font-semibold">Statut</th>
                    <th className="px-5 py-2.5 font-semibold">Créé le</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {recent.data.items.map((ticket) => (
                    <tr key={ticket.id} className="transition-colors hover:bg-surface-subtle/70">
                      <td className="px-5 py-3">
                        <Link
                          href={`/tickets/${ticket.id}`}
                          className="font-semibold text-primary hover:underline"
                        >
                          {ticket.ticket_number}
                        </Link>
                      </td>
                      <td className="px-5 py-3 font-medium text-foreground">
                        {ticket.machine_id ?? "—"}
                      </td>
                      <td className="px-5 py-3 text-muted-foreground">{ticket.mold_id ?? "—"}</td>
                      <td className="px-5 py-3">
                        <IncidentTypeBadge type={ticket.incident_type} />
                      </td>
                      <td className="px-5 py-3">
                        <TicketStatusBadge status={ticket.status} />
                      </td>
                      <td className="whitespace-nowrap px-5 py-3 text-xs tabular text-muted-foreground">
                        {formatDateTime(ticket.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <EmptyState
              icon={Inbox}
              title="Aucune demande enregistrée"
              description="Créez votre premier ticket pour démarrer le suivi de vos demandes DMC."
              action={
                <Button asChild size="sm">
                  <Link href="/tickets/new">
                    <FilePlus2 aria-hidden="true" />
                    Créer un ticket
                  </Link>
                </Button>
              }
            />
          )}
        </Card>

        <div className="space-y-6">
          <Card>
            <CardHeader
              icon={<Route aria-hidden="true" />}
              title="Parcours de votre demande"
              description="Les étapes clés du traitement."
            />
            <CardContent>
              <ol className="space-y-4">
                {journeySteps.map((step, index) => (
                  <li key={step.title} className="flex gap-3">
                    <span className="flex size-6 shrink-0 items-center justify-center rounded-full border border-border bg-surface-subtle text-[11px] font-semibold text-muted-foreground">
                      {index + 1}
                    </span>
                    <div className="min-w-0">
                      <p className="text-[13px] font-medium leading-5 text-foreground">
                        {step.title}
                      </p>
                      <p className="mt-0.5 text-xs leading-relaxed text-muted-foreground">
                        {step.description}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>

          <Card>
            <CardHeader
              icon={<ShieldCheck aria-hidden="true" />}
              title="Accès et aide"
              description="Confidentialité et bonnes pratiques."
            />
            <CardContent className="space-y-3">
              <ul className="space-y-2.5 text-[13px] text-foreground">
                <li className="flex items-start gap-2.5">
                  <LockKeyhole className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                  Session sécurisée à durée limitée
                </li>
                <li className="flex items-start gap-2.5">
                  <ShieldCheck className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                  Rôle demandeur contrôlé par le serveur
                </li>
                <li className="flex items-start gap-2.5">
                  <EyeOff className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                  Vos tickets sont visibles uniquement par vous et les administrateurs
                </li>
              </ul>
              <div className="flex items-start gap-2 border-t border-border pt-3 text-xs leading-relaxed text-muted-foreground">
                <LifeBuoy className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                Contactez votre administrateur pour toute question d&apos;accès.
              </div>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
