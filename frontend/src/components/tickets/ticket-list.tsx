"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  ListFilter,
  RefreshCw,
  RotateCcw,
  Search,
} from "lucide-react";

import { EmptyState, ErrorState } from "@/components/shared/feedback";
import { IncidentTypeBadge, TicketStatusBadge } from "@/components/shared/status-badge";
import { UserAvatar } from "@/components/shared/user-avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field, Input, Select } from "@/components/ui/form";
import { TableSkeleton } from "@/components/ui/skeleton";
import { ticketsApi } from "@/lib/api/endpoints";
import { ApiError } from "@/lib/api/http";
import { formatDateTime, ticketStatusLabels } from "@/lib/format";
import type { TicketListResponse, TicketStatus } from "@/types/api";

type Props = {
  mode: "requester" | "admin";
  basePath: string; // /tickets or /admin/tickets
};

const STATUSES: TicketStatus[] = ["NOUVEAU", "EN_COURS", "EN_ATTENTE_VALIDATION", "CLOTURE"];

function SortIcon({
  active,
  order,
}: {
  active: boolean;
  order: "asc" | "desc";
}) {
  if (!active) {
    return <ArrowUpDown className="size-3.5 opacity-50" aria-hidden="true" />;
  }
  return order === "asc" ? (
    <ArrowUp className="size-3.5 text-primary" aria-hidden="true" />
  ) : (
    <ArrowDown className="size-3.5 text-primary" aria-hidden="true" />
  );
}

export function TicketList({ mode, basePath }: Props) {
  const sp = useSearchParams();
  const [data, setData] = useState<TicketListResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [search, setSearch] = useState(sp.get("search") ?? "");
  const [status, setStatus] = useState(sp.get("status") ?? "");
  const [machineId, setMachineId] = useState(sp.get("machine_id") ?? "");
  const [moldId, setMoldId] = useState(sp.get("mold_id") ?? "");
  const [reference, setReference] = useState(sp.get("reference") ?? "");
  const [incidentFrom, setIncidentFrom] = useState(sp.get("incident_from") ?? "");
  const [incidentTo, setIncidentTo] = useState(sp.get("incident_to") ?? "");
  const [page, setPage] = useState(1);
  const [sortBy, setSortBy] = useState("created_at");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">("desc");
  const [appliedSearch, setAppliedSearch] = useState(sp.get("search") ?? "");

  const activeFilterCount = [
    status,
    machineId,
    moldId,
    reference,
    incidentFrom,
    incidentTo,
    appliedSearch,
  ].filter(Boolean).length;

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await ticketsApi.list({
        page,
        page_size: 20,
        status: status || undefined,
        machine_id: machineId || undefined,
        mold_id: moldId || undefined,
        reference: reference || undefined,
        incident_from: incidentFrom || undefined,
        incident_to: incidentTo || undefined,
        search: appliedSearch || undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
      });
      setData(res);
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Impossible de charger les tickets.");
    } finally {
      setLoading(false);
    }
  }, [
    page,
    status,
    appliedSearch,
    sortBy,
    sortOrder,
    machineId,
    moldId,
    reference,
    incidentFrom,
    incidentTo,
  ]);

  useEffect(() => {
    const timer = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(timer);
  }, [load]);

  function submitSearch(e: React.FormEvent) {
    e.preventDefault();
    setPage(1);
    setAppliedSearch(search.trim());
  }

  function toggleSort(field: string) {
    if (sortBy === field) {
      setSortOrder((order) => (order === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(field);
      setSortOrder("desc");
    }
    setPage(1);
  }

  function resetFilters() {
    setSearch("");
    setAppliedSearch("");
    setStatus("");
    setMachineId("");
    setMoldId("");
    setReference("");
    setIncidentFrom("");
    setIncidentTo("");
    setPage(1);
  }

  const columns = mode === "admin" ? 10 : 9;
  const startIndex =
    data && data.total > 0 ? (data.page - 1) * data.page_size + 1 : 0;
  const endIndex = data ? Math.min(data.total, data.page * data.page_size) : 0;

  return (
    <div className="space-y-4">
      <Card>
        <form onSubmit={submitSearch} className="space-y-4 p-4 sm:p-5" aria-label="Filtres des tickets">
          <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
            <Field label="Recherche" htmlFor="ticket-search" className="min-w-0 flex-1">
              <div className="relative">
                <Search
                  className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
                  aria-hidden="true"
                />
                <Input
                  id="ticket-search"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Numéro, description, référence..."
                  className="pl-9"
                />
              </div>
            </Field>
            <div className="flex items-center gap-2">
              <Button type="submit" className="h-10">
                <ListFilter aria-hidden="true" />
                Filtrer
              </Button>
              <Button
                type="button"
                variant="outline"
                className="h-10"
                onClick={resetFilters}
                disabled={activeFilterCount === 0 && !search}
              >
                <RotateCcw aria-hidden="true" />
                Réinitialiser
              </Button>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
            <Field label="Statut" htmlFor="filter-status">
              <Select
                id="filter-status"
                value={status}
                onChange={(e) => {
                  setStatus(e.target.value);
                  setPage(1);
                }}
              >
                <option value="">Tous les statuts</option>
                {STATUSES.map((item) => (
                  <option key={item} value={item}>
                    {ticketStatusLabels[item]}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Machine" htmlFor="filter-machine">
              <Input
                id="filter-machine"
                value={machineId}
                onChange={(e) => {
                  setMachineId(e.target.value);
                  setPage(1);
                }}
                placeholder="ex. 1301T"
              />
            </Field>
            <Field label="Moule" htmlFor="filter-mold">
              <Input
                id="filter-mold"
                value={moldId}
                onChange={(e) => {
                  setMoldId(e.target.value);
                  setPage(1);
                }}
                placeholder="ex. 5917"
              />
            </Field>
            <Field label="Référence" htmlFor="filter-reference">
              <Input
                id="filter-reference"
                value={reference}
                onChange={(e) => {
                  setReference(e.target.value);
                  setPage(1);
                }}
                placeholder="Référence"
              />
            </Field>
            <Field label="Début anomalie (du)" htmlFor="filter-incident-from">
              <Input
                id="filter-incident-from"
                type="datetime-local"
                value={incidentFrom}
                onChange={(e) => {
                  setIncidentFrom(e.target.value);
                  setPage(1);
                }}
              />
            </Field>
            <Field label="Début anomalie (au)" htmlFor="filter-incident-to">
              <Input
                id="filter-incident-to"
                type="datetime-local"
                value={incidentTo}
                onChange={(e) => {
                  setIncidentTo(e.target.value);
                  setPage(1);
                }}
              />
            </Field>
          </div>
        </form>
      </Card>

      <Card>
        <CardHeader
          icon={<ListFilter aria-hidden="true" />}
          title="Résultats"
          description={
            loading
              ? "Chargement des tickets..."
              : data
                ? `${data.total} ticket${data.total > 1 ? "s" : ""} correspondant${data.total > 1 ? "s" : ""} aux critères.`
                : "Liste des tickets."
          }
          action={
            <>
              {activeFilterCount > 0 ? (
                <Badge tone="info" dot>
                  {activeFilterCount} filtre{activeFilterCount > 1 ? "s" : ""} actif
                  {activeFilterCount > 1 ? "s" : ""}
                </Badge>
              ) : null}
              <Button
                variant="outline"
                size="sm"
                onClick={() => void load()}
                disabled={loading}
              >
                <RefreshCw className={loading ? "animate-spin" : ""} aria-hidden="true" />
                Actualiser
              </Button>
            </>
          }
        />
        {loading ? (
          <TableSkeleton rows={6} columns={columns} />
        ) : error ? (
          <ErrorState message={error} onRetry={() => void load()} />
        ) : !data || data.items.length === 0 ? (
          <EmptyState
            icon={ListFilter}
            title="Aucun ticket trouvé"
            description="Aucun ticket ne correspond aux filtres sélectionnés. Modifiez ou réinitialisez vos critères."
            action={
              activeFilterCount > 0 ? (
                <Button variant="outline" size="sm" onClick={resetFilters}>
                  <RotateCcw aria-hidden="true" />
                  Réinitialiser les filtres
                </Button>
              ) : undefined
            }
          />
        ) : (
          <>
            <div className="scrollbar-thin overflow-x-auto">
              <table className={`w-full text-sm ${mode === "admin" ? "min-w-[1180px]" : "min-w-[1060px]"}`}>
                <thead>
                  <tr className="border-b border-border bg-surface-subtle text-left text-[11px] uppercase tracking-wide text-muted-foreground">
                    <th
                      className="whitespace-nowrap px-4 py-3 font-semibold"
                      aria-sort={
                        sortBy === "ticket_number"
                          ? sortOrder === "asc"
                            ? "ascending"
                            : "descending"
                          : "none"
                      }
                    >
                      <button
                        type="button"
                        onClick={() => toggleSort("ticket_number")}
                        className="inline-flex items-center gap-1.5 transition-colors hover:text-foreground"
                      >
                        Numéro
                        <SortIcon active={sortBy === "ticket_number"} order={sortOrder} />
                      </button>
                    </th>
                    <th className="whitespace-nowrap px-4 py-3 font-semibold">Machine</th>
                    <th className="whitespace-nowrap px-4 py-3 font-semibold">Moule</th>
                    <th className="whitespace-nowrap px-4 py-3 font-semibold">Références</th>
                    <th className="whitespace-nowrap px-4 py-3 font-semibold">Type de demande</th>
                    <th className="whitespace-nowrap px-4 py-3 font-semibold">Début anomalie</th>
                    {mode === "admin" ? (
                      <th className="whitespace-nowrap px-4 py-3 font-semibold">Demandeur</th>
                    ) : null}
                    <th
                      className="whitespace-nowrap px-4 py-3 font-semibold"
                      aria-sort={
                        sortBy === "status"
                          ? sortOrder === "asc"
                            ? "ascending"
                            : "descending"
                          : "none"
                      }
                    >
                      <button
                        type="button"
                        onClick={() => toggleSort("status")}
                        className="inline-flex items-center gap-1.5 transition-colors hover:text-foreground"
                      >
                        Statut
                        <SortIcon active={sortBy === "status"} order={sortOrder} />
                      </button>
                    </th>
                    <th
                      className="whitespace-nowrap px-4 py-3 font-semibold"
                      aria-sort={
                        sortBy === "created_at"
                          ? sortOrder === "asc"
                            ? "ascending"
                            : "descending"
                          : "none"
                      }
                    >
                      <button
                        type="button"
                        onClick={() => toggleSort("created_at")}
                        className="inline-flex items-center gap-1.5 transition-colors hover:text-foreground"
                      >
                        Créé le
                        <SortIcon active={sortBy === "created_at"} order={sortOrder} />
                      </button>
                    </th>
                    <th className="whitespace-nowrap px-4 py-3 text-right font-semibold">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {data.items.map((ticket) => {
                    const refs = ticket.references_to_declare ?? [];
                    return (
                      <tr
                        key={ticket.id}
                        className="group transition-colors hover:bg-surface-subtle/70"
                      >
                        <td className="whitespace-nowrap px-4 py-3.5">
                          <Link
                            href={`${basePath}/${ticket.id}`}
                            className="font-semibold text-primary hover:underline"
                          >
                            {ticket.ticket_number}
                          </Link>
                        </td>
                        <td className="whitespace-nowrap px-4 py-3.5 font-medium text-foreground">
                          {ticket.machine_id ?? "—"}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3.5 text-muted-foreground">
                          {ticket.mold_id ?? "—"}
                        </td>
                        <td className="px-4 py-3.5">
                          {refs.length ? (
                            <div
                              className="flex max-w-[220px] flex-wrap gap-1"
                              title={refs.join(", ")}
                            >
                              {refs.slice(0, 2).map((ref, index) => (
                                <span
                                  key={`${ticket.id}-${ref}-${index}`}
                                  className="max-w-full truncate rounded border border-border bg-surface-subtle px-1.5 py-0.5 font-mono text-[10px] text-slate-600"
                                >
                                  {ref}
                                </span>
                              ))}
                              {refs.length > 2 ? (
                                <span className="rounded border border-border bg-surface-subtle px-1.5 py-0.5 text-[10px] font-semibold text-muted-foreground">
                                  +{refs.length - 2}
                                </span>
                              ) : null}
                            </div>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3.5">
                          <IncidentTypeBadge type={ticket.incident_type} />
                        </td>
                        <td className="whitespace-nowrap px-4 py-3.5 text-xs tabular text-muted-foreground">
                          {formatDateTime(ticket.incident_start_datetime)}
                        </td>
                        {mode === "admin" ? (
                          <td className="px-4 py-3.5">
                            <div className="flex items-center gap-2">
                              <UserAvatar name={ticket.requester.full_name} size="sm" />
                              <span className="max-w-[140px] truncate text-xs text-foreground">
                                {ticket.requester.full_name}
                              </span>
                            </div>
                          </td>
                        ) : null}
                        <td className="whitespace-nowrap px-4 py-3.5">
                          <TicketStatusBadge status={ticket.status} />
                        </td>
                        <td className="whitespace-nowrap px-4 py-3.5 text-xs tabular text-muted-foreground">
                          {formatDateTime(ticket.created_at)}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3.5 text-right">
                          <Button asChild variant="outline" size="sm">
                            <Link href={`${basePath}/${ticket.id}`}>
                              Ouvrir
                              <ArrowUpRight aria-hidden="true" />
                            </Link>
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border bg-surface-subtle/50 px-4 py-3 text-xs text-muted-foreground">
              <p className="tabular">
                Affichage de {startIndex}–{endIndex} sur {data.total} ticket
                {data.total > 1 ? "s" : ""}
              </p>
              <div className="flex items-center gap-2">
                <span className="hidden tabular sm:inline">
                  Page {data.page} sur {data.total_pages || 1}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1 || loading}
                  onClick={() => setPage((current) => current - 1)}
                >
                  <ChevronLeft aria-hidden="true" />
                  Précédent
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page >= data.total_pages || loading}
                  onClick={() => setPage((current) => current + 1)}
                >
                  Suivant
                  <ChevronRight aria-hidden="true" />
                </Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
