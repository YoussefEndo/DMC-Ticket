"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowUpRight,
  CheckCircle2,
  ClipboardCheck,
  Download,
  FileImage,
  Inbox,
  Loader2,
  RefreshCw,
  UserRound,
  XCircle,
} from "lucide-react";

import { AttachmentPreviewButton } from "@/components/shared/attachment-preview";
import { EmptyState, ErrorState } from "@/components/shared/feedback";
import { IncidentTypeBadge, TicketStatusBadge, ValidationStatusBadge } from "@/components/shared/status-badge";
import { UserAvatar } from "@/components/shared/user-avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { InlineAlert, Textarea } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { ticketsApi } from "@/lib/api/endpoints";
import { ApiError } from "@/lib/api/http";
import { formatDateTime, formatFileSize } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Attachment, AttachmentValidation, Ticket } from "@/types/api";

type TicketValidationBlock = {
  ticket: Ticket;
  attachments: Attachment[];
  validations: AttachmentValidation[];
};

function ValidationsSkeleton() {
  return (
    <div className="space-y-5" role="status" aria-label="Chargement des validations">
      <div className="grid gap-4 sm:grid-cols-3">
        {Array.from({ length: 3 }).map((_, index) => (
          <div key={index} className="rounded-lg border border-border bg-surface p-4">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="mt-3 h-7 w-12" />
          </div>
        ))}
      </div>
      {Array.from({ length: 2 }).map((_, index) => (
        <div key={index} className="rounded-lg border border-border bg-surface">
          <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-4">
            <div className="space-y-2">
              <Skeleton className="h-4 w-36" />
              <Skeleton className="h-3 w-64" />
            </div>
            <Skeleton className="h-9 w-32" />
          </div>
          <div className="space-y-3 p-5">
            <Skeleton className="h-16 w-full" />
            <Skeleton className="h-16 w-full" />
          </div>
        </div>
      ))}
    </div>
  );
}

export function AdminValidations() {
  const toast = useToast();
  const [blocks, setBlocks] = useState<TicketValidationBlock[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [rejectingId, setRejectingId] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    else setRefreshing(true);
    setError(null);
    try {
      const res = await ticketsApi.list({
        status: "EN_ATTENTE_VALIDATION",
        page: 1,
        page_size: 50,
        sort_by: "updated_at",
        sort_order: "desc",
      });
      const details = await Promise.all(
        res.items.map(async (ticket) => {
          const [a, v] = await Promise.all([
            ticketsApi.listAttachments(ticket.id),
            ticketsApi.listValidations(ticket.id),
          ]);
          return { ticket, attachments: a.items, validations: v.items };
        }),
      );
      setBlocks(details);
    } catch (e) {
      const message =
        e instanceof ApiError ? e.detail : "Impossible de charger les validations.";
      if (silent) setActionError(message);
      else setError(message);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    const t = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(t);
  }, [load]);

  const stats = useMemo(() => {
    const decidedByBlock = blocks.map((b) => new Set(b.validations.map((v) => v.attachment_id)));
    const pending = blocks.reduce(
      (acc, b, index) =>
        acc + b.attachments.filter((a) => !decidedByBlock[index].has(a.id)).length,
      0,
    );
    const total = blocks.reduce((acc, b) => acc + b.attachments.length, 0);
    return { pending, total };
  }, [blocks]);

  async function download(ticketId: string, attachment: Attachment) {
    setActionError(null);
    try {
      const { blob, filename } = await ticketsApi.downloadAttachment(ticketId, attachment.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename || attachment.file_name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Téléchargement impossible.");
    }
  }

  async function approve(ticketId: string, attachmentId: string) {
    setBusy(`approve-${attachmentId}`);
    setActionError(null);
    try {
      await ticketsApi.validateAttachment(ticketId, attachmentId, {});
      toast.success("Capture approuvée.");
      await load(true);
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Validation impossible.");
    } finally {
      setBusy(null);
    }
  }

  async function reject(ticketId: string, attachmentId: string) {
    if (!rejectReason.trim()) {
      setActionError("Le motif de rejet est obligatoire.");
      return;
    }
    setBusy(`reject-${attachmentId}`);
    setActionError(null);
    try {
      await ticketsApi.rejectAttachment(ticketId, attachmentId, {
        comment: rejectReason.trim(),
      });
      toast.success("Capture rejetée.");
      setRejectingId(null);
      setRejectReason("");
      await load(true);
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Rejet impossible.");
    } finally {
      setBusy(null);
    }
  }

  if (loading) return <ValidationsSkeleton />;
  if (error) return <ErrorState message={error} onRetry={() => void load()} />;

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <Card className="p-4">
          <div className="flex items-start justify-between gap-3">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
              Tickets à vérifier
            </p>
            <span className="flex size-8 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
              <ClipboardCheck className="size-4" aria-hidden="true" />
            </span>
          </div>
          <p className="mt-2 text-[26px] font-semibold leading-none tracking-[-0.02em] tabular text-foreground">
            {blocks.length}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-start justify-between gap-3">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
              Captures sans décision
            </p>
            <span className="flex size-8 items-center justify-center rounded-lg bg-violet-50 text-violet-700">
              <FileImage className="size-4" aria-hidden="true" />
            </span>
          </div>
          <p className="mt-2 text-[26px] font-semibold leading-none tracking-[-0.02em] tabular text-foreground">
            {stats.pending}
          </p>
        </Card>
        <Card className="p-4">
          <div className="flex items-start justify-between gap-3">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
              Captures au total
            </p>
            <span className="flex size-8 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
              <Inbox className="size-4" aria-hidden="true" />
            </span>
          </div>
          <p className="mt-2 text-[26px] font-semibold leading-none tracking-[-0.02em] tabular text-foreground">
            {stats.total}
          </p>
        </Card>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-[13px] text-muted-foreground">
          File de validation triée par dernière mise à jour.
        </p>
        <Button
          variant="outline"
          size="sm"
          onClick={() => void load(true)}
          disabled={refreshing}
        >
          <RefreshCw className={cn("size-4", refreshing && "animate-spin")} aria-hidden="true" />
          Actualiser
        </Button>
      </div>

      {actionError ? (
        <InlineAlert variant="danger" title="Action impossible">
          {actionError}
        </InlineAlert>
      ) : null}

      {blocks.length === 0 ? (
        <Card>
          <EmptyState
            icon={CheckCircle2}
            title="Aucun ticket en attente de validation"
            description="Les tickets passant en attente de validation apparaîtront ici pour vérification des captures."
          />
        </Card>
      ) : (
        <div className="space-y-5">
          {blocks.map((block) => {
            const vByAttachment = new Map(block.validations.map((v) => [v.attachment_id, v]));
            return (
              <Card key={block.ticket.id}>
                <CardHeader
                  icon={<FileImage aria-hidden="true" />}
                  title={
                    <span className="flex flex-wrap items-center gap-2.5">
                      <Link
                        href={`/admin/tickets/${block.ticket.id}`}
                        className="font-semibold text-primary transition-colors hover:text-primary-hover hover:underline"
                      >
                        {block.ticket.ticket_number}
                      </Link>
                      <TicketStatusBadge status={block.ticket.status} />
                      <IncidentTypeBadge type={block.ticket.incident_type} />
                    </span>
                  }
                  description={`Machine ${block.ticket.machine_id ?? "—"} · Moule ${block.ticket.mold_id ?? "—"} · Mis à jour le ${formatDateTime(block.ticket.updated_at)}`}
                  action={
                    <Button asChild variant="outline" size="sm">
                      <Link href={`/admin/tickets/${block.ticket.id}`}>
                        Ouvrir le ticket
                        <ArrowUpRight aria-hidden="true" />
                      </Link>
                    </Button>
                  }
                />

                <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 border-b border-border bg-surface-subtle/60 px-5 py-2.5 text-xs text-muted-foreground">
                  <span className="inline-flex items-center gap-2">
                    <UserAvatar name={block.ticket.requester.full_name} size="xs" />
                    <span className="font-medium text-foreground">
                      {block.ticket.requester.full_name}
                    </span>
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <UserRound className="size-3.5" aria-hidden="true" />
                    Demandeur
                  </span>
                  <span className="tabular">
                    Créé le {formatDateTime(block.ticket.created_at)}
                  </span>
                </div>

                {block.attachments.length === 0 ? (
                  <div className="flex items-center gap-2.5 px-5 py-6 text-[13px] text-muted-foreground">
                    <FileImage className="size-4" aria-hidden="true" />
                    Aucune capture pour ce ticket.
                  </div>
                ) : (
                  <ul className="divide-y divide-border">
                    {block.attachments.map((attachment) => {
                      const v = vByAttachment.get(attachment.id);
                      const isRejecting = rejectingId === attachment.id;
                      return (
                        <li key={attachment.id} className="px-5 py-4">
                          <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                            <div className="flex min-w-0 items-start gap-3">
                              <span className="mt-0.5 flex size-10 shrink-0 items-center justify-center rounded-lg border border-violet-100 bg-violet-50 text-violet-700">
                                <FileImage className="size-4" aria-hidden="true" />
                              </span>
                              <div className="min-w-0">
                                <p className="truncate text-[13px] font-semibold text-foreground">
                                  {attachment.file_name}
                                </p>
                                <p className="mt-0.5 text-[11px] leading-relaxed text-muted-foreground">
                                  {formatFileSize(attachment.file_size)} · Ajoutée le{" "}
                                  {formatDateTime(attachment.created_at)} par{" "}
                                  {attachment.uploader.full_name}
                                </p>
                                <div className="mt-2 flex flex-wrap items-center gap-2">
                                  {v ? (
                                    <ValidationStatusBadge status={v.status} />
                                  ) : (
                                    <Badge tone="warning" dot>
                                      En attente de décision
                                    </Badge>
                                  )}
                                  {v?.comment ? (
                                    <span className="text-xs text-muted-foreground">
                                      Motif/commentaire : {v.comment}
                                    </span>
                                  ) : null}
                                </div>
                              </div>
                            </div>
                            <div className="flex flex-wrap items-center gap-2 lg:justify-end">
                              <AttachmentPreviewButton
                                ticketId={block.ticket.id}
                                attachment={attachment}
                              />
                              <Button
                                variant="outline"
                                size="sm"
                                onClick={() => void download(block.ticket.id, attachment)}
                              >
                                <Download aria-hidden="true" />
                                Télécharger
                              </Button>
                              {!v ? (
                                <>
                                  <Button
                                    size="sm"
                                    onClick={() => void approve(block.ticket.id, attachment.id)}
                                    disabled={busy === `approve-${attachment.id}`}
                                  >
                                    {busy === `approve-${attachment.id}` ? (
                                      <Loader2 className="animate-spin" aria-hidden="true" />
                                    ) : (
                                      <CheckCircle2 aria-hidden="true" />
                                    )}
                                    Approuver
                                  </Button>
                                  <Button
                                    variant="outline"
                                    size="sm"
                                    onClick={() => {
                                      setRejectingId(attachment.id);
                                      setRejectReason("");
                                      setActionError(null);
                                    }}
                                    className="text-red-700 hover:border-red-200 hover:bg-red-50"
                                  >
                                    <XCircle aria-hidden="true" />
                                    Rejeter
                                  </Button>
                                </>
                              ) : null}
                            </div>
                          </div>

                          {isRejecting ? (
                            <div className="mt-4 rounded-lg border border-red-200 bg-red-50/50 p-4">
                              <label
                                htmlFor={`reject-reason-${attachment.id}`}
                                className="block text-[13px] font-medium text-foreground"
                              >
                                Motif de rejet (obligatoire)
                              </label>
                              <Textarea
                                id={`reject-reason-${attachment.id}`}
                                value={rejectReason}
                                onChange={(e) => setRejectReason(e.target.value)}
                                rows={3}
                                className="mt-2 bg-surface"
                                placeholder="Expliquez pourquoi la capture est rejetée..."
                              />
                              <div className="mt-3 flex flex-wrap gap-2">
                                <Button
                                  size="sm"
                                  variant="destructive"
                                  onClick={() => void reject(block.ticket.id, attachment.id)}
                                  disabled={busy === `reject-${attachment.id}`}
                                >
                                  {busy === `reject-${attachment.id}` ? (
                                    <Loader2 className="animate-spin" aria-hidden="true" />
                                  ) : null}
                                  Confirmer le rejet
                                </Button>
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => {
                                    setRejectingId(null);
                                    setRejectReason("");
                                  }}
                                >
                                  Annuler
                                </Button>
                              </div>
                            </div>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
