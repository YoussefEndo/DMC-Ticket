import {
  CheckCircle2,
  ClipboardCheck,
  Clock3,
  Hourglass,
  ListChecks,
  Ticket,
  type LucideIcon,
} from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";

import { PageHeader } from "@/components/shared/feedback";
import { IncidentTypeBadge, TicketStatusBadge } from "@/components/shared/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { serverApiFetchSafe } from "@/lib/api/server";
import { requirePageUser } from "@/lib/auth";
import { cn } from "@/lib/utils";
import { formatDateTime } from "@/lib/format";
import type { TicketListResponse } from "@/types/api";

export const metadata: Metadata = { title: "Administration" };

type Summary = {
  total: number;
  resolved: number;
  by_machine: { machine_id: string; count: number }[];
  by_mold: { mold_id: string; count: number }[];
  by_status: { status: string; count: number }[];
  monthly: { month: string; count: number }[];
};

const STATUS_LABELS: Record<string, string> = {
  NOUVEAU: "Nouveau",
  EN_COURS: "En cours",
  EN_ATTENTE_VALIDATION: "En attente de validation",
  CLOTURE: "Clôturé",
};

const STATUS_COLORS: Record<string, string> = {
  NOUVEAU: "#64748b",
  EN_COURS: "#6941c6",
  EN_ATTENTE_VALIDATION: "#d97706",
  CLOTURE: "#16a34a",
};

const FALLBACK_COLORS = ["#64748b", "#6941c6", "#d97706", "#16a34a", "#7c3aed", "#0891b2"];

const MONTH_SHORT = [
  "janv.",
  "févr.",
  "mars",
  "avr.",
  "mai",
  "juin",
  "juil.",
  "août",
  "sept.",
  "oct.",
  "nov.",
  "déc.",
];

function formatMonth(value: string): string {
  const match = /^(\d{4})-(\d{2})/.exec(value);
  if (!match) return value;
  const monthIndex = Number(match[2]) - 1;
  const label = MONTH_SHORT[monthIndex] ?? match[2];
  return `${label} ${match[1].slice(2)}`;
}

function DonutChart({
  items,
}: {
  items: { label: string; value: number; href?: string; status?: string }[];
}) {
  const total = items.reduce((acc, item) => acc + item.value, 0);
  const radius = 54;
  const circ = 2 * Math.PI * radius;
  const visibleItems = items.filter((item) => item.value > 0);
  const cumulativeValues = visibleItems.map((_, index) =>
    visibleItems.slice(0, index).reduce((acc, previous) => acc + previous.value, 0),
  );
  const segments = visibleItems.map((item, index) => {
    const fraction = total > 0 ? item.value / total : 0;
    const dash = fraction * circ;
    const gap = circ - dash;
    const offset = -(cumulativeValues[index] / (total || 1)) * circ;
    const color =
      (item.status && STATUS_COLORS[item.status]) ||
      FALLBACK_COLORS[index % FALLBACK_COLORS.length];
    return { ...item, color, dash, gap, offset, fraction };
  });

  return (
    <div className="flex flex-col items-center gap-6 sm:flex-row sm:items-center">
      <div className="relative shrink-0">
        <svg viewBox="0 0 140 140" className="size-44" role="img" aria-label="Répartition des tickets par statut">
          <circle cx="70" cy="70" r={radius} fill="none" stroke="#eef2f7" strokeWidth="16" />
          {segments.map((segment) => (
            <circle
              key={segment.label}
              cx="70"
              cy="70"
              r={radius}
              fill="none"
              stroke={segment.color}
              strokeWidth="16"
              strokeDasharray={`${Math.max(segment.dash - (segments.length > 1 ? 2 : 0), 0)} ${segment.gap + (segments.length > 1 ? 2 : 0)}`}
              strokeDashoffset={segment.offset}
              transform="rotate(-90 70 70)"
            />
          ))}
          <text x="70" y="66" textAnchor="middle" className="fill-slate-900 text-[24px] font-semibold">
            {total}
          </text>
          <text x="70" y="84" textAnchor="middle" className="fill-slate-500 text-[10px] uppercase tracking-wide">
            tickets
          </text>
        </svg>
      </div>
      <div className="min-w-0 flex-1 space-y-1.5">
        {segments.length === 0 ? (
          <p className="text-sm text-muted-foreground">Aucun ticket à afficher.</p>
        ) : (
          segments.map((segment) => {
            const content = (
              <div className="flex items-center justify-between gap-3 rounded-md px-2 py-1.5 text-[13px] transition-colors">
                <div className="flex min-w-0 items-center gap-2">
                  <span
                    className="inline-block size-2.5 shrink-0 rounded-full"
                    style={{ backgroundColor: segment.color }}
                    aria-hidden="true"
                  />
                  <span className="truncate text-foreground">{segment.label}</span>
                </div>
                <div className="flex shrink-0 items-center gap-2 tabular">
                  <span className="text-[11px] text-muted-foreground">
                    {Math.round(segment.fraction * 100)}%
                  </span>
                  <span className="min-w-6 text-right font-semibold text-foreground">
                    {segment.value}
                  </span>
                </div>
              </div>
            );
            return segment.href ? (
              <Link
                key={segment.label}
                href={segment.href}
                className="block rounded-md transition-colors hover:bg-surface-subtle"
              >
                {content}
              </Link>
            ) : (
              <div key={segment.label}>{content}</div>
            );
          })
        )}
      </div>
    </div>
  );
}

function LineChart({ items }: { items: { month: string; count: number }[] }) {
  if (!items.length) {
    return (
      <div className="flex h-44 items-center justify-center rounded-md border border-dashed border-border bg-surface-subtle text-sm text-muted-foreground">
        Aucune donnée mensuelle disponible.
      </div>
    );
  }
  const width = 520;
  const height = 196;
  const pad = { left: 36, right: 16, top: 16, bottom: 30 };
  const maxY = Math.max(1, ...items.map((item) => item.count));
  const innerW = width - pad.left - pad.right;
  const innerH = height - pad.top - pad.bottom;
  const x = (index: number) =>
    pad.left + (items.length === 1 ? innerW / 2 : (index / (items.length - 1)) * innerW);
  const y = (value: number) => pad.top + innerH - (value / maxY) * innerH;
  const points = items.map((item, index) => `${x(index)},${y(item.count)}`).join(" ");
  const baseY = pad.top + innerH;
  const area = `${x(0)},${baseY} ${points} ${x(items.length - 1)},${baseY}`;
  const yTicks = Array.from(new Set([0, Math.ceil(maxY / 2), maxY]));

  return (
    <svg
      viewBox={`0 0 ${width} ${height}`}
      className="h-auto w-full"
      role="img"
      aria-label="Évolution mensuelle des tickets créés"
    >
      <defs>
        <linearGradient id="dmc-area-gradient" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#6941c6" stopOpacity="0.2" />
          <stop offset="100%" stopColor="#6941c6" stopOpacity="0.01" />
        </linearGradient>
      </defs>
      {yTicks.map((tick) => (
        <g key={tick}>
          <line
            x1={pad.left}
            y1={y(tick)}
            x2={width - pad.right}
            y2={y(tick)}
            stroke="#e6ecf3"
            strokeDasharray={tick === 0 ? undefined : "4 4"}
          />
          <text
            x={pad.left - 8}
            y={y(tick) + 3.5}
            textAnchor="end"
            className="fill-slate-400 text-[9px]"
          >
            {tick}
          </text>
        </g>
      ))}
      <polygon points={area} fill="url(#dmc-area-gradient)" />
      {items.length > 1 ? (
        <polyline
          points={points}
          fill="none"
          stroke="#6941c6"
          strokeWidth="2.5"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      ) : null}
      {items.map((item, index) => (
        <g key={`${item.month}-${index}`}>
          <circle
            cx={x(index)}
            cy={y(item.count)}
            r="4"
            fill="#ffffff"
            stroke="#6941c6"
            strokeWidth="2.5"
          />
          {items.length <= 8 ? (
            <text
              x={x(index)}
              y={y(item.count) - 9}
              textAnchor="middle"
              className="fill-slate-600 text-[9px] font-semibold"
            >
              {item.count}
            </text>
          ) : null}
          {items.length <= 8 || index % 2 === 0 || index === items.length - 1 ? (
            <text
              x={x(index)}
              y={height - 8}
              textAnchor="middle"
              className="fill-slate-500 text-[9px]"
            >
              {formatMonth(item.month)}
            </text>
          ) : null}
        </g>
      ))}
    </svg>
  );
}

function BarList({
  rows,
  hrefBuilder,
  colorClass,
}: {
  rows: { label: string; count: number }[];
  hrefBuilder: (value: string) => string;
  colorClass: string;
}) {
  if (!rows.length) {
    return (
      <div className="flex h-32 items-center justify-center rounded-md border border-dashed border-border bg-surface-subtle text-[13px] text-muted-foreground">
        Aucune donnée.
      </div>
    );
  }
  const max = Math.max(1, ...rows.map((row) => row.count));
  return (
    <div className="space-y-3.5">
      {rows.map((row) => {
        const pct = Math.max(4, Math.round((row.count / max) * 100));
        return (
          <Link
            key={row.label}
            href={hrefBuilder(row.label)}
            className="group block space-y-1.5"
          >
            <div className="flex items-center justify-between gap-3 text-[13px]">
              <span className="truncate font-medium text-foreground group-hover:text-primary">
                {row.label}
              </span>
              <span className="shrink-0 rounded-md border border-border bg-surface-subtle px-1.5 py-0.5 text-[11px] font-semibold tabular text-muted-foreground">
                {row.count}
              </span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-surface-inset">
              <div
                className={cn("h-full rounded-full transition-all duration-300", colorClass)}
                style={{ width: `${pct}%` }}
              />
            </div>
          </Link>
        );
      })}
    </div>
  );
}

type Kpi = {
  label: string;
  value: number | null;
  href: string;
  icon: LucideIcon;
  iconClass: string;
};

export default async function AdminDashboardPage() {
  const user = await requirePageUser("ADMINISTRATEUR");
  const [summaryRes, recent, priority, closed] = await Promise.all([
    serverApiFetchSafe<Summary>(`/tickets/dashboard-summary`),
    serverApiFetchSafe<TicketListResponse>(
      `/tickets?page=1&page_size=8&sort_by=created_at&sort_order=desc`,
    ),
    serverApiFetchSafe<TicketListResponse>(
      `/tickets?page=1&page_size=5&status=EN_ATTENTE_VALIDATION&sort_by=created_at&sort_order=asc`,
    ),
    serverApiFetchSafe<TicketListResponse>(
      `/tickets?page=1&page_size=5&status=CLOTURE&sort_by=updated_at&sort_order=desc`,
    ),
  ]);
  const summary = summaryRes.data;
  const statusCount = (status: string) =>
    summary ? (summary.by_status.find((row) => row.status === status)?.count ?? 0) : null;

  const kpis: Kpi[] = [
    {
      label: "Total incidents DMC",
      value: summary?.total ?? null,
      href: "/admin/tickets",
      icon: Ticket,
      iconClass: "bg-slate-100 text-slate-600",
    },
    {
      label: "En attente de validation",
      value: statusCount("EN_ATTENTE_VALIDATION"),
      href: "/admin/tickets?status=EN_ATTENTE_VALIDATION",
      icon: Hourglass,
      iconClass: "bg-amber-50 text-amber-600",
    },
    {
      label: "En cours",
      value: statusCount("EN_COURS"),
      href: "/admin/tickets?status=EN_COURS",
      icon: Clock3,
      iconClass: "bg-violet-50 text-violet-700",
    },
    {
      label: "Incidents résolus",
      value: summary?.resolved ?? null,
      href: "/admin/tickets?status=CLOTURE",
      icon: CheckCircle2,
      iconClass: "bg-emerald-50 text-emerald-600",
    },
  ];

  const byStatus = (summary?.by_status ?? []).map((row) => ({
    label: STATUS_LABELS[row.status] ?? row.status,
    value: row.count,
    href: `/admin/tickets?status=${encodeURIComponent(row.status)}`,
    status: row.status,
  }));
  const monthly = summary?.monthly ?? [];
  const priorityItems = priority.data?.items ?? [];
  const closedItems = closed.data?.items ?? [];
  const recentItems = recent.data?.items ?? [];

  return (
    <div>
      <PageHeader
        eyebrow="Administration · UAP1"
        title="Tableau de bord"
        description={`Vue d'ensemble des incidents DMC. Connecté en tant que ${user.full_name}.`}
        actions={
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="outline" size="sm">
              <Link href="/admin/validations">
                <ClipboardCheck aria-hidden="true" />
                Validations
              </Link>
            </Button>
            <Button asChild size="sm">
              <Link href="/admin/tickets">
                <ListChecks aria-hidden="true" />
                Tous les tickets
              </Link>
            </Button>
          </div>
        }
      />

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <Link key={kpi.label} href={kpi.href} className="group block">
              <Card className="h-full p-4 transition-all duration-150 group-hover:border-primary/30 group-hover:shadow-raised">
                <div className="flex items-start justify-between gap-3">
                  <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                    {kpi.label}
                  </p>
                  <span
                    className={cn(
                      "flex size-8 shrink-0 items-center justify-center rounded-lg",
                      kpi.iconClass,
                    )}
                  >
                    <Icon className="size-4" aria-hidden="true" />
                  </span>
                </div>
                <p className="mt-2 text-[28px] font-semibold leading-none tracking-[-0.02em] tabular text-foreground">
                  {kpi.value === null ? "—" : kpi.value}
                </p>
                <p className="mt-3 text-[11px] font-medium text-muted-foreground transition-colors group-hover:text-primary">
                  Ouvrir la vue filtrée
                </p>
              </Card>
            </Link>
          );
        })}
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader
            title="Tickets par statut"
            description="Répartition actuelle des demandes DMC."
          />
          <div className="p-5">
            <DonutChart items={byStatus} />
          </div>
        </Card>
        <Card>
          <CardHeader
            title="Évolution mensuelle"
            description="Tickets créés par mois."
          />
          <div className="p-5">
            <LineChart items={monthly} />
          </div>
        </Card>
      </div>

      <div className="mt-6">
        <Card>
          <CardHeader
            title="Répartition par machine et moule"
            description="Volumes les plus élevés observés sur les tickets."
          />
          <div className="grid gap-8 p-5 md:grid-cols-2">
            <div>
              <p className="mb-3.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                Machines
              </p>
              <BarList
                rows={(summary?.by_machine ?? []).map((row) => ({
                  label: row.machine_id,
                  count: row.count,
                }))}
                hrefBuilder={(value) => `/admin/tickets?machine_id=${encodeURIComponent(value)}`}
                colorClass="bg-gradient-to-r from-violet-600 to-violet-700"
              />
            </div>
            <div>
              <p className="mb-3.5 text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
                Moules
              </p>
              <BarList
                rows={(summary?.by_mold ?? []).map((row) => ({
                  label: row.mold_id,
                  count: row.count,
                }))}
                hrefBuilder={(value) => `/admin/tickets?mold_id=${encodeURIComponent(value)}`}
                colorClass="bg-gradient-to-r from-purple-400 to-violet-500"
              />
            </div>
          </div>
        </Card>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <Card>
          <CardHeader
            title="À traiter en priorité"
            description="Tickets en attente de validation, les plus anciens."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/admin/tickets?status=EN_ATTENTE_VALIDATION">Voir</Link>
              </Button>
            }
          />
          <div className="divide-y divide-border">
            {priorityItems.length ? (
              priorityItems.map((ticket) => (
                <Link
                  key={ticket.id}
                  href={`/admin/tickets/${ticket.id}`}
                  className="block px-5 py-3.5 transition-colors hover:bg-surface-subtle/70"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-semibold text-primary">
                      {ticket.ticket_number}
                    </span>
                    <TicketStatusBadge status={ticket.status} />
                  </div>
                  <p className="mt-1.5 truncate text-xs text-muted-foreground">
                    Machine {ticket.machine_id ?? "—"} · Moule {ticket.mold_id ?? "—"}
                  </p>
                  <div className="mt-1.5 flex items-center justify-between gap-2">
                    <span className="truncate text-[11px] text-muted-foreground">
                      {ticket.requester.full_name}
                    </span>
                    <span className="shrink-0 text-[11px] tabular text-muted-foreground">
                      {formatDateTime(ticket.updated_at)}
                    </span>
                  </div>
                </Link>
              ))
            ) : (
              <p className="px-5 py-10 text-center text-[13px] text-muted-foreground">
                Aucun ticket en attente de validation.
              </p>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Clôturés récemment"
            description="Derniers tickets clôturés."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/admin/tickets?status=CLOTURE">Voir</Link>
              </Button>
            }
          />
          <div className="divide-y divide-border">
            {closedItems.length ? (
              closedItems.map((ticket) => (
                <Link
                  key={ticket.id}
                  href={`/admin/tickets/${ticket.id}`}
                  className="block px-5 py-3.5 transition-colors hover:bg-surface-subtle/70"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-semibold text-primary">
                      {ticket.ticket_number}
                    </span>
                    <span className="text-[11px] tabular text-muted-foreground">
                      {formatDateTime(ticket.updated_at)}
                    </span>
                  </div>
                  <p className="mt-1.5 truncate text-xs text-muted-foreground">
                    Machine {ticket.machine_id ?? "—"} · Moule {ticket.mold_id ?? "—"}
                  </p>
                  <p className="mt-1 truncate text-[11px] text-muted-foreground">
                    {ticket.requester.full_name}
                  </p>
                </Link>
              ))
            ) : (
              <p className="px-5 py-10 text-center text-[13px] text-muted-foreground">
                Aucun ticket clôturé.
              </p>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            icon={<Ticket aria-hidden="true" />}
            title="Derniers tickets"
            description="Derniers tickets créés."
            action={
              <Button asChild variant="outline" size="sm">
                <Link href="/admin/tickets">Voir tout</Link>
              </Button>
            }
          />
          <div className="divide-y divide-border">
            {recentItems.length ? (
              recentItems.map((ticket) => (
                <Link
                  key={ticket.id}
                  href={`/admin/tickets/${ticket.id}`}
                  className="block px-5 py-3.5 transition-colors hover:bg-surface-subtle/70"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-semibold text-primary">
                      {ticket.ticket_number}
                    </span>
                    <TicketStatusBadge status={ticket.status} />
                  </div>
                  <p className="mt-1.5 truncate text-xs text-muted-foreground">
                    Machine {ticket.machine_id ?? "—"} · Moule {ticket.mold_id ?? "—"}
                  </p>
                  <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2">
                    <IncidentTypeBadge type={ticket.incident_type} />
                    <span className="text-[11px] tabular text-muted-foreground">
                      {formatDateTime(ticket.created_at)}
                    </span>
                  </div>
                </Link>
              ))
            ) : (
              <p className="px-5 py-10 text-center text-[13px] text-muted-foreground">
                Aucun ticket.
              </p>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
