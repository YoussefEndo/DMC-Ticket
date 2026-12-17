"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  ArrowLeft,
  Box,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Factory,
  FileImage,
  FileText,
  History,
  Loader2,
  MessageSquare,
  Paperclip,
  PencilLine,
  Plus,
  RefreshCw,
  Send,
  SlidersHorizontal,
  Trash2,
  Upload,
  UserRound,
  XCircle,
} from "lucide-react";

import { AttachmentPreviewButton } from "@/components/shared/attachment-preview";
import { ErrorState, LoadingBlock } from "@/components/shared/feedback";
import { IncidentTypeBadge, TicketStatusBadge, ValidationStatusBadge } from "@/components/shared/status-badge";
import { UserAvatar } from "@/components/shared/user-avatar";
import { DescriptionPresetSelect } from "@/components/tickets/description-preset-select";
import { TicketHistoryTimeline } from "@/components/tickets/ticket-history-timeline";
import { TicketWorkflowSteps } from "@/components/tickets/ticket-workflow-steps";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader } from "@/components/ui/card";
import { ConfirmDialog } from "@/components/ui/dialog";
import { Field, InlineAlert, Input, Select, Textarea } from "@/components/ui/form";
import { Tooltip } from "@/components/ui/tooltip";
import { useToast } from "@/components/ui/toast";
import { ticketsApi, referencesApi } from "@/lib/api/endpoints";
import { ApiError } from "@/lib/api/http";
import { getDescriptionPreset } from "@/lib/description-presets";
import {
  formatDateTime,
  formatFileSize,
  INCIDENT_TYPES,
  incidentTypeLabels,
  ticketStatusLabels,
} from "@/lib/format";
import { cn } from "@/lib/utils";
import type {
  Attachment,
  AttachmentValidation,
  Comment,
  IncidentType,
  TicketDetail,
  TicketHistory,
  TicketStatus,
  UserSummary,
} from "@/types/api";

type Props = {
  ticketId: string;
  mode: "requester" | "admin";
  backHref: string;
};

// Must mirror backend/app/permissions/ticket_permissions.py
const STATUS_TRANSITIONS: Record<TicketStatus, TicketStatus[]> = {
  NOUVEAU: ["EN_COURS"],
  EN_COURS: ["EN_ATTENTE_VALIDATION"],
  EN_ATTENTE_VALIDATION: ["CLOTURE"],
  CLOTURE: [],
};

function canRequesterEdit(status: TicketStatus) {
  return status === "NOUVEAU";
}
function canRequesterUpload(status: TicketStatus) {
  return status === "NOUVEAU" || status === "EN_COURS" || status === "EN_ATTENTE_VALIDATION";
}
function canAdminCancel(status: TicketStatus) {
  return status === "NOUVEAU" || status === "EN_COURS" || status === "EN_ATTENTE_VALIDATION";
}

function InfoItem({
  label,
  children,
  className,
}: {
  label: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <dt className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
        {label}
      </dt>
      <dd className="mt-1 text-[13px] leading-relaxed text-foreground">{children || "—"}</dd>
    </div>
  );
}

function toDateTimeLocal(value: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function TicketDetailView({ ticketId, mode, backHref }: Props) {
  const searchParams = useSearchParams();
  const created = searchParams.get("created") === "1";
  const toast = useToast();

  const [ticket, setTicket] = useState<TicketDetail | null>(null);
  const [comments, setComments] = useState<Comment[]>([]);
  const [history, setHistory] = useState<TicketHistory[]>([]);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [validations, setValidations] = useState<AttachmentValidation[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // edit (six UAP1 DMC declaration fields)
  const [editing, setEditing] = useState(false);
  const [editIncidentStart, setEditIncidentStart] = useState("");
  const [editMachineId, setEditMachineId] = useState("");
  const [editMoldId, setEditMoldId] = useState("");
  const [editRefs, setEditRefs] = useState<string[]>([""]);
  const [editDescription, setEditDescription] = useState("");
  const [editDescriptionPreset, setEditDescriptionPreset] = useState("");
  const [editErrorMessage, setEditErrorMessage] = useState("");

  // comment
  const [commentText, setCommentText] = useState("");
  const [commentInternal, setCommentInternal] = useState(false);

  // status
  const [nextStatus, setNextStatus] = useState<TicketStatus | "">("");
  // assignment
  const [assignableUsers, setAssignableUsers] = useState<UserSummary[]>([]);
  const [assigneeId, setAssigneeId] = useState("");
  // request type reclassification (admin)
  const [incidentTypeValue, setIncidentTypeValue] = useState<string>("");

  // rejection
  const [rejectingId, setRejectingId] = useState<string | null>(null);
  const [rejectReason, setRejectReason] = useState("");

  // destructive confirmations
  const [cancelDialogOpen, setCancelDialogOpen] = useState(false);
  const [deletingAttachmentId, setDeletingAttachmentId] = useState<string | null>(null);

  const createdToastShown = useRef(false);

  const load = useCallback(
    async (silent = false) => {
      if (!silent) {
        setLoading(true);
        setError(null);
      }
      try {
        const [t, c, h, a] = await Promise.all([
          ticketsApi.get(ticketId),
          ticketsApi.listComments(ticketId),
          ticketsApi.listHistory(ticketId),
          ticketsApi.listAttachments(ticketId),
        ]);
        setTicket(t);
        setAssigneeId(t.assignee?.id ?? "");
        setIncidentTypeValue(t.incident_type ?? "");
        setComments(c);
        setHistory(h);
        setAttachments(a.items);
        if (mode === "admin") {
          const v = await ticketsApi.listValidations(ticketId);
          setValidations(v.items);
        } else {
          setValidations([]);
        }
        if (silent) setError(null);
      } catch (e) {
        const message = e instanceof ApiError ? e.detail : "Impossible de charger le ticket.";
        if (silent) setActionError(message);
        else setError(message);
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [ticketId, mode],
  );

  useEffect(() => {
    const timer = setTimeout(() => {
      void load();
    }, 0);
    return () => clearTimeout(timer);
  }, [load]);

  useEffect(() => {
    if (created && ticket && !createdToastShown.current) {
      createdToastShown.current = true;
      toast.success("Ticket créé avec succès.");
    }
  }, [created, ticket, toast]);

  useEffect(() => {
    if (mode !== "admin") return;
    let cancelled = false;
    referencesApi
      .listAssignableUsers()
      .then((users) => {
        if (!cancelled) setAssignableUsers(users);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [mode]);

  const validationByAttachment = useMemo(() => {
    const map = new Map<string, AttachmentValidation>();
    // Seed from attachment metadata (available to both roles).
    for (const attachment of attachments) {
      if (attachment.validation) {
        map.set(attachment.id, {
          id: "",
          ticket_id: attachment.ticket_id,
          attachment_id: attachment.id,
          status: attachment.validation.status,
          comment: attachment.validation.comment,
          validated_at: attachment.validation.validated_at,
          validator: attachment.uploader, // placeholder; not used for display
          created_at: attachment.created_at,
        });
      }
    }
    // Admin endpoint records override with full data.
    for (const validation of validations) map.set(validation.attachment_id, validation);
    return map;
  }, [attachments, validations]);

  const screenshotAttachments = useMemo(
    () => attachments.filter((attachment) => attachment.attachment_type === "SCREENSHOT"),
    [attachments],
  );
  const approvedScreenshots = useMemo(
    () =>
      screenshotAttachments.filter(
        (attachment) => validationByAttachment.get(attachment.id)?.status === "APPROVED",
      ).length,
    [screenshotAttachments, validationByAttachment],
  );
  const pendingScreenshots = useMemo(
    () =>
      screenshotAttachments.filter((attachment) => {
        const validation = validationByAttachment.get(attachment.id);
        return !validation || validation.status === "PENDING";
      }).length,
    [screenshotAttachments, validationByAttachment],
  );
  const rejectedScreenshots = useMemo(
    () =>
      screenshotAttachments.filter(
        (attachment) => validationByAttachment.get(attachment.id)?.status === "REJECTED",
      ).length,
    [screenshotAttachments, validationByAttachment],
  );

  const userNames = useMemo(
    () => Object.fromEntries(assignableUsers.map((user) => [user.id, user.full_name])),
    [assignableUsers],
  );

  function startEdit() {
    if (!ticket) return;
    setEditIncidentStart(toDateTimeLocal(ticket.incident_start_datetime));
    setEditMachineId(ticket.machine_id ?? "");
    setEditMoldId(ticket.mold_id ?? "");
    setEditRefs(
      ticket.references_to_declare?.length ? [...ticket.references_to_declare] : [""],
    );
    setEditDescription(ticket.description);
    setEditDescriptionPreset(getDescriptionPreset(ticket.description));
    setEditErrorMessage(ticket.error_message ?? "");
    setEditing(true);
    setActionError(null);
  }

  function setEditRef(index: number, value: string) {
    setEditRefs((previous) =>
      previous.map((ref, currentIndex) => (currentIndex === index ? value : ref)),
    );
  }
  function addEditRef() {
    setEditRefs((previous) => [...previous, ""]);
  }
  function removeEditRef(index: number) {
    setEditRefs((previous) =>
      previous.length === 1 ? previous : previous.filter((_, currentIndex) => currentIndex !== index),
    );
  }
  function applyEditDescriptionPreset(value: string) {
    setEditDescriptionPreset(value);
    if (value) setEditDescription(value);
  }
  function handleEditDescriptionChange(value: string) {
    setEditDescription(value);
    if (value !== editDescriptionPreset) setEditDescriptionPreset("");
  }

  async function saveEdit() {
    if (!ticket) return;
    const cleanRefs = editRefs.map((ref) => ref.trim()).filter(Boolean);
    if (!editIncidentStart) {
      setActionError("La date/heure de début de l'anomalie est obligatoire.");
      return;
    }
    if (!editMachineId.trim()) {
      setActionError("L'ID machine est obligatoire.");
      return;
    }
    if (!editMoldId.trim()) {
      setActionError("L'ID moule est obligatoire.");
      return;
    }
    if (cleanRefs.length === 0) {
      setActionError("Au moins une référence est obligatoire.");
      return;
    }
    if (!editDescription.trim()) {
      setActionError("La description détaillée est obligatoire.");
      return;
    }
    const incidentDate = new Date(editIncidentStart);
    if (Number.isNaN(incidentDate.getTime()) || incidentDate.getTime() > Date.now() + 60_000) {
      setActionError("La date/heure de début de l'anomalie ne peut pas être dans le futur.");
      return;
    }
    setBusy("edit");
    setActionError(null);
    try {
      const updated = await ticketsApi.update(ticket.id, {
        incident_start_datetime: incidentDate.toISOString(),
        machine_id: editMachineId.trim(),
        mold_id: editMoldId.trim(),
        references_to_declare: cleanRefs,
        description: editDescription.trim(),
        error_message: editErrorMessage.trim() || null,
      });
      setTicket((previous) => (previous ? { ...previous, ...updated } : previous));
      setEditing(false);
      await load(true);
      toast.success("Ticket mis à jour.");
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Mise à jour impossible.");
    } finally {
      setBusy(null);
    }
  }

  async function submitComment(e: React.FormEvent) {
    e.preventDefault();
    if (!ticket || !commentText.trim()) return;
    setBusy("comment");
    setActionError(null);
    try {
      await ticketsApi.addComment(ticket.id, {
        content: commentText.trim(),
        is_internal: mode === "admin" ? commentInternal : false,
      });
      setCommentText("");
      setCommentInternal(false);
      const currentComments = await ticketsApi.listComments(ticket.id);
      setComments(currentComments);
      toast.success("Commentaire ajouté.");
    } catch (e) {
      setActionError(
        e instanceof ApiError ? e.detail : "Impossible d'ajouter le commentaire.",
      );
    } finally {
      setBusy(null);
    }
  }

  async function performCancel() {
    if (!ticket) return;
    setBusy("cancel");
    setActionError(null);
    try {
      await ticketsApi.cancel(ticket.id);
      setCancelDialogOpen(false);
      await load(true);
      toast.success("Ticket annulé.");
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Annulation impossible.");
      setCancelDialogOpen(false);
    } finally {
      setBusy(null);
    }
  }

  async function handleAssignmentChange() {
    if (!ticket) return;
    setBusy("assign");
    setActionError(null);
    try {
      await ticketsApi.update(ticket.id, { assigned_to: assigneeId || null });
      await load(true);
      toast.success("Assignation mise à jour.");
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Assignation impossible.");
    } finally {
      setBusy(null);
    }
  }

  async function handleIncidentTypeChange() {
    if (!ticket) return;
    setBusy("incident-type");
    setActionError(null);
    try {
      await ticketsApi.update(ticket.id, {
        incident_type: incidentTypeValue ? (incidentTypeValue as IncidentType) : null,
      });
      await load(true);
      toast.success("Type de demande mis à jour.");
    } catch (e) {
      setActionError(
        e instanceof ApiError ? e.detail : "Mise à jour du type impossible.",
      );
    } finally {
      setBusy(null);
    }
  }

  async function handleStatusChange() {
    if (!ticket || !nextStatus) return;
    setBusy("status");
    setActionError(null);
    try {
      await ticketsApi.changeStatus(ticket.id, { status: nextStatus });
      setNextStatus("");
      await load(true);
      toast.success("Statut mis à jour.");
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Changement de statut impossible.");
    } finally {
      setBusy(null);
    }
  }

  async function handleRefresh() {
    setBusy("refresh");
    setActionError(null);
    await load(true);
    setBusy(null);
  }

  async function copyTicketNumber() {
    if (!ticket) return;
    try {
      await navigator.clipboard.writeText(ticket.ticket_number);
      toast.info("Numéro de ticket copié.");
    } catch {
      toast.error("Copie impossible.");
    }
  }

  async function handleUpload(file: File) {
    if (!ticket) return;
    setBusy("upload");
    setActionError(null);
    try {
      await ticketsApi.uploadAttachment(ticket.id, file);
      const currentAttachments = await ticketsApi.listAttachments(ticket.id);
      setAttachments(currentAttachments.items);
      if (mode === "admin") {
        const currentValidations = await ticketsApi.listValidations(ticket.id);
        setValidations(currentValidations.items);
      }
      toast.success("Pièce jointe ajoutée.");
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Téléversement impossible.");
    } finally {
      setBusy(null);
    }
  }

  async function handleDeleteAttachment(attachmentId: string) {
    if (!ticket) return;
    setBusy(`delete-${attachmentId}`);
    setActionError(null);
    try {
      await ticketsApi.deleteAttachment(ticket.id, attachmentId);
      setDeletingAttachmentId(null);
      await load(true);
      toast.success("Pièce jointe supprimée.");
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Suppression impossible.");
      setDeletingAttachmentId(null);
    } finally {
      setBusy(null);
    }
  }

  async function handleDownload(attachment: Attachment) {
    if (!ticket) return;
    setActionError(null);
    try {
      const { blob, filename } = await ticketsApi.downloadAttachment(ticket.id, attachment.id);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = filename || attachment.file_name;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Téléchargement impossible.");
    }
  }

  async function handleApprove(attachmentId: string) {
    if (!ticket) return;
    setBusy(`approve-${attachmentId}`);
    setActionError(null);
    try {
      await ticketsApi.validateAttachment(ticket.id, attachmentId, {});
      await load(true);
      toast.success("Capture validée.");
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Validation impossible.");
    } finally {
      setBusy(null);
    }
  }

  async function handleReject(attachmentId: string) {
    if (!ticket) return;
    if (!rejectReason.trim()) {
      setActionError("Le motif de rejet est obligatoire.");
      return;
    }
    setBusy(`reject-${attachmentId}`);
    setActionError(null);
    try {
      await ticketsApi.rejectAttachment(ticket.id, attachmentId, {
        comment: rejectReason.trim(),
      });
      setRejectingId(null);
      setRejectReason("");
      await load(true);
      toast.success("Capture rejetée.");
    } catch (e) {
      setActionError(e instanceof ApiError ? e.detail : "Rejet impossible.");
    } finally {
      setBusy(null);
    }
  }

  if (loading) return <LoadingBlock label="Chargement du ticket..." />;
  if (error || !ticket)
    return <ErrorState message={error ?? "Ticket introuvable."} onRetry={() => void load()} />;

  const adminTransitions = STATUS_TRANSITIONS[ticket.status] ?? [];
  const requesterCanEdit = mode === "requester" && canRequesterEdit(ticket.status);
  const adminCanEdit = mode === "admin" && ticket.status !== "CLOTURE";
  const canEdit = requesterCanEdit || adminCanEdit;
  const requesterCanUpload = mode === "requester" && canRequesterUpload(ticket.status);
  const adminCanUpload = mode === "admin" && ticket.status !== "CLOTURE";
  const closureEligible = approvedScreenshots >= 1 && pendingScreenshots === 0;
  const closureBlockReason =
    pendingScreenshots > 0
      ? "Clôture bloquée : une ou plusieurs captures sont en attente d'examen."
      : "Clôture bloquée : aucune capture approuvée.";
  const canCancel = mode === "requester" ? ticket.status === "NOUVEAU" || ticket.status === "EN_COURS" : canAdminCancel(ticket.status);

  const fileInput = (requesterCanUpload || adminCanUpload) ? (
    <input
      id="attachment-upload-input"
      type="file"
      accept="image/png,image/jpeg,image/webp"
      className="sr-only"
      disabled={busy === "upload"}
      onChange={(event) => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file) void handleUpload(file);
      }}
    />
  ) : null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="h-1 w-4 rounded-full bg-primary" aria-hidden="true" />
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-primary">
              {mode === "admin" ? "Administration" : "Espace demandeur"}
            </p>
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-2.5">
            <h1 className="text-[26px] font-semibold leading-none tracking-[-0.02em] text-foreground">
              {ticket.ticket_number}
            </h1>
            <Tooltip content="Copier le numéro">
              <button
                type="button"
                onClick={() => void copyTicketNumber()}
                aria-label="Copier le numéro de ticket"
                className="inline-flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
              >
                <Copy className="size-3.5" aria-hidden="true" />
              </button>
            </Tooltip>
            <TicketStatusBadge status={ticket.status} />
            <IncidentTypeBadge type={ticket.incident_type} />
          </div>
          <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1.5">
              <Factory className="size-3.5" aria-hidden="true" />
              Machine <span className="font-medium text-foreground">{ticket.machine_id ?? "—"}</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Box className="size-3.5" aria-hidden="true" />
              Moule <span className="font-medium text-foreground">{ticket.mold_id ?? "—"}</span>
            </span>
            <span className="inline-flex items-center gap-1.5">
              <UserRound className="size-3.5" aria-hidden="true" />
              {ticket.requester.full_name}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CalendarClock className="size-3.5" aria-hidden="true" />
              Créé le {formatDateTime(ticket.created_at)}
            </span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button asChild variant="outline" size="sm">
            <Link href={backHref}>
              <ArrowLeft aria-hidden="true" />
              Retour
            </Link>
          </Button>
          <Button
            variant="outline"
            size="sm"
            onClick={() => void handleRefresh()}
            disabled={busy === "refresh"}
          >
            <RefreshCw className={busy === "refresh" ? "animate-spin" : ""} aria-hidden="true" />
            Actualiser
          </Button>
          {canEdit && !editing ? (
            <Button size="sm" onClick={startEdit}>
              <PencilLine aria-hidden="true" />
              Modifier
            </Button>
          ) : null}
        </div>
      </div>

      {actionError ? (
        <InlineAlert variant="danger" title="Action impossible">
          {actionError}
        </InlineAlert>
      ) : null}

      {mode === "requester" && ticket.status === "EN_ATTENTE_VALIDATION" ? (
        <section className="relative overflow-hidden rounded-lg border border-amber-200 bg-gradient-to-r from-amber-50 to-orange-50/60 px-5 py-4 shadow-card">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex min-w-0 items-start gap-3">
              <span className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-amber-200 bg-white/80 text-amber-700">
                <FileImage className="size-5" aria-hidden="true" />
              </span>
              <div className="min-w-0">
                <h2 className="text-[15px] font-semibold text-amber-950">
                  Capture d&apos;écran requise
                </h2>
                <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-amber-900/90">
                  Votre demande est en attente de validation. Veuillez ajouter au moins une
                  capture d&apos;écran montrant le résultat de l&apos;intervention afin que
                  l&apos;administrateur puisse vérifier et clôturer votre ticket.
                </p>
              </div>
            </div>
            <label
              htmlFor="attachment-upload-input"
              className={cn(
                "inline-flex h-9 cursor-pointer items-center justify-center gap-2 rounded-md border border-amber-300 bg-white px-3 text-xs font-medium text-amber-950 shadow-[0_1px_2px_rgba(120,53,15,0.08)] transition-colors hover:bg-amber-100/70 focus-within:ring-2 focus-within:ring-amber-400/50",
                busy === "upload" && "pointer-events-none opacity-60",
              )}
            >
              {busy === "upload" ? (
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              ) : (
                <Upload className="size-4" aria-hidden="true" />
              )}
              Ajouter une capture d&apos;écran
            </label>
          </div>
        </section>
      ) : null}

      <div className="grid items-start gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card>
            <CardHeader
              icon={<FileText aria-hidden="true" />}
              title="Informations du ticket"
              description="Détails de la demande et suivi."
              action={<TicketStatusBadge status={ticket.status} />}
            />
            {!editing ? (
              <dl className="grid gap-x-6 gap-y-4 px-5 py-5 sm:grid-cols-2 lg:grid-cols-3">
                <InfoItem label="Numéro">
                  <span className="font-semibold">{ticket.ticket_number}</span>
                </InfoItem>
                <InfoItem label="Statut">{ticketStatusLabels[ticket.status]}</InfoItem>
                <InfoItem label="Type de demande">
                  <IncidentTypeBadge type={ticket.incident_type} />
                </InfoItem>
                <InfoItem label="Demandeur">
                  <span className="inline-flex items-center gap-2">
                    <UserAvatar name={ticket.requester.full_name} size="sm" />
                    <span>{ticket.requester.full_name}</span>
                  </span>
                </InfoItem>
                <InfoItem label="Assigné à">
                  {ticket.assignee ? (
                    <span className="inline-flex items-center gap-2">
                      <UserAvatar name={ticket.assignee.full_name} size="sm" />
                      <span>{ticket.assignee.full_name}</span>
                    </span>
                  ) : (
                    <span className="text-muted-foreground">Non assigné</span>
                  )}
                </InfoItem>
                <InfoItem label="Créé le">{formatDateTime(ticket.created_at)}</InfoItem>
                <InfoItem label="Mis à jour le">{formatDateTime(ticket.updated_at)}</InfoItem>
              </dl>
            ) : (
              <CardContent className="space-y-5">
                <div className="grid gap-4 md:grid-cols-3">
                  <Field
                    label="Date/Heure de début de l'anomalie"
                    htmlFor="edit-ticket-incident-start"
                    required
                  >
                    <Input
                      id="edit-ticket-incident-start"
                      type="datetime-local"
                      value={editIncidentStart}
                      onChange={(e) => setEditIncidentStart(e.target.value)}
                    />
                  </Field>
                  <Field label="ID Machine" htmlFor="edit-ticket-machine-id" required>
                    <Input
                      id="edit-ticket-machine-id"
                      value={editMachineId}
                      onChange={(e) => setEditMachineId(e.target.value)}
                      maxLength={50}
                      placeholder="Ex. 1301T"
                    />
                  </Field>
                  <Field label="ID Moule" htmlFor="edit-ticket-mold-id" required>
                    <Input
                      id="edit-ticket-mold-id"
                      value={editMoldId}
                      onChange={(e) => setEditMoldId(e.target.value)}
                      maxLength={50}
                      placeholder="Ex. 5917"
                    />
                  </Field>
                </div>

                <div>
                  <p className="mb-1.5 text-[13px] font-medium text-foreground">
                    Références à déclarer <span className="text-red-600">*</span>
                  </p>
                  <div className="space-y-2">
                    {editRefs.map((ref, idx) => (
                      <div key={idx} className="flex items-center gap-2">
                        <Input
                          value={ref}
                          onChange={(e) => setEditRef(idx, e.target.value)}
                          aria-label={`Référence à déclarer ${idx + 1}`}
                          maxLength={120}
                          placeholder="Ex. 409350203NTN"
                        />
                        <Button
                          type="button"
                          variant="outline"
                          size="icon"
                          onClick={() => removeEditRef(idx)}
                          disabled={editRefs.length === 1}
                          aria-label={`Supprimer la référence ${idx + 1}`}
                          className="shrink-0"
                        >
                          <Trash2 aria-hidden="true" />
                        </Button>
                      </div>
                    ))}
                  </div>
                  <div className="mt-2">
                    <Button type="button" variant="outline" size="sm" onClick={addEditRef}>
                      <Plus aria-hidden="true" />
                      Ajouter une référence
                    </Button>
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="edit-ticket-description-preset"
                    className="mb-1.5 block text-xs font-medium text-muted-foreground"
                  >
                    Modèle de description
                  </label>
                  <DescriptionPresetSelect
                    id="edit-ticket-description-preset"
                    value={editDescriptionPreset}
                    onChange={applyEditDescriptionPreset}
                  />
                </div>

                <Field
                  label="Description détaillée"
                  htmlFor="edit-ticket-description"
                  required
                >
                  <Textarea
                    id="edit-ticket-description"
                    value={editDescription}
                    onChange={(e) => handleEditDescriptionChange(e.target.value)}
                    rows={5}
                    maxLength={20_000}
                    className="resize-y"
                  />
                </Field>

                <Field label="Message d'erreur affiché" htmlFor="edit-ticket-error-message">
                  <Textarea
                    id="edit-ticket-error-message"
                    value={editErrorMessage}
                    onChange={(e) => setEditErrorMessage(e.target.value)}
                    rows={3}
                    placeholder="Message d'erreur affiché par le système DMC (facultatif)"
                    className="resize-y"
                  />
                </Field>

                <div className="flex flex-wrap items-center gap-2 border-t border-border pt-4">
                  <Button size="sm" onClick={() => void saveEdit()} disabled={busy === "edit"}>
                    {busy === "edit" ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    ) : null}
                    Enregistrer
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => setEditing(false)}
                    disabled={busy === "edit"}
                  >
                    Annuler
                  </Button>
                </div>
              </CardContent>
            )}
          </Card>

          <Card>
            <CardHeader
              icon={<ClipboardCheck aria-hidden="true" />}
              title="Informations de déclaration DMC"
              description="Déclaration d'incident UAP1."
            />
            <dl className="grid gap-x-6 gap-y-5 px-5 py-5 sm:grid-cols-2 xl:grid-cols-3">
              <InfoItem label="Date/heure début anomalie">
                {formatDateTime(ticket.incident_start_datetime)}
              </InfoItem>
              <InfoItem label="ID Machine">{ticket.machine_id ?? "—"}</InfoItem>
              <InfoItem label="ID Moule">{ticket.mold_id ?? "—"}</InfoItem>
              <InfoItem label="Références à déclarer" className="sm:col-span-2 xl:col-span-3">
                {ticket.references_to_declare?.length ? (
                  <span className="flex flex-wrap gap-1.5">
                    {ticket.references_to_declare.map((ref, index) => (
                      <span
                        key={`${ref}-${index}`}
                        className="rounded-md border border-border bg-surface-subtle px-2 py-0.5 font-mono text-xs text-slate-700"
                      >
                        {ref}
                      </span>
                    ))}
                  </span>
                ) : (
                  "—"
                )}
              </InfoItem>
              <InfoItem label="Description détaillée" className="sm:col-span-2 xl:col-span-3">
                <div className="whitespace-pre-wrap rounded-md border border-border bg-surface-subtle px-3.5 py-3 text-[13px] leading-relaxed">
                  {ticket.description || "—"}
                </div>
              </InfoItem>
              <InfoItem label="Message d'erreur affiché" className="sm:col-span-2 xl:col-span-3">
                {ticket.error_message ? (
                  <pre className="whitespace-pre-wrap break-words rounded-md border border-red-200/70 bg-red-50/50 px-3.5 py-3 font-mono text-xs leading-relaxed text-red-900">
                    {ticket.error_message}
                  </pre>
                ) : (
                  <span className="text-muted-foreground">—</span>
                )}
              </InfoItem>
            </dl>
          </Card>

          <Card id="attachments">
            <CardHeader
              icon={<Paperclip aria-hidden="true" />}
              title="Pièces jointes"
              description="Captures d'écran (PNG, JPG, WEBP). Taille maximale selon la configuration serveur."
              action={
                requesterCanUpload || adminCanUpload ? (
                  <label
                    htmlFor="attachment-upload-input"
                    className={cn(
                      "inline-flex h-9 cursor-pointer items-center justify-center gap-2 rounded-md border border-border-strong bg-surface px-3 text-xs font-medium text-foreground shadow-[0_1px_1px_rgba(16,39,70,0.04)] transition-colors hover:bg-surface-subtle focus-within:ring-2 focus-within:ring-ring/40",
                      busy === "upload" && "pointer-events-none opacity-50",
                    )}
                  >
                    {busy === "upload" ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    ) : (
                      <Upload className="size-4" aria-hidden="true" />
                    )}
                    Ajouter une capture
                    {fileInput}
                  </label>
                ) : undefined
              }
            />
            {attachments.length === 0 ? (
              <div className="flex flex-col items-center justify-center px-5 py-12 text-center">
                <span className="flex size-11 items-center justify-center rounded-xl border border-border bg-surface-inset">
                  <Paperclip className="size-4 text-muted-foreground" aria-hidden="true" />
                </span>
                <p className="mt-3 text-[13px] font-semibold text-foreground">
                  Aucune pièce jointe
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Aucune capture n&apos;a été ajoutée à ce ticket.
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-border">
                {attachments.map((attachment) => {
                  const validation = validationByAttachment.get(attachment.id);
                  const canDelete =
                    (requesterCanUpload && !validation) ||
                    (mode === "admin" &&
                      ticket.status !== "CLOTURE" &&
                      validation?.status !== "APPROVED");
                  const canDecide =
                    mode === "admin" && ticket.status !== "CLOTURE" && !validation;
                  return (
                    <li
                      key={attachment.id}
                      className="flex flex-col gap-3 px-5 py-4 lg:flex-row lg:items-start lg:justify-between"
                    >
                      <div className="flex min-w-0 items-start gap-3">
                        <span className="mt-0.5 flex size-10 shrink-0 items-center justify-center rounded-lg border border-violet-100 bg-violet-50 text-violet-700">
                          <FileImage className="size-4" aria-hidden="true" />
                        </span>
                        <div className="min-w-0">
                          <p className="truncate text-[13px] font-semibold text-foreground">
                            {attachment.file_name}
                          </p>
                          <p className="mt-0.5 text-[11px] leading-relaxed text-muted-foreground">
                            {formatFileSize(attachment.file_size)} · {attachment.mime_type} ·
                            Ajoutée le {formatDateTime(attachment.created_at)} par{" "}
                            {attachment.uploader.full_name}
                          </p>
                          <div className="mt-2 flex flex-wrap items-center gap-2">
                            {validation ? (
                              <ValidationStatusBadge status={validation.status} />
                            ) : (
                              <span className="inline-flex items-center gap-1.5 rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                                <span className="size-1.5 rounded-full bg-amber-500" aria-hidden="true" />
                                En attente de revue
                              </span>
                            )}
                            {validation?.comment ? (
                              <span className="text-xs text-muted-foreground">
                                {validation.status === "REJECTED"
                                  ? `Motif du rejet : ${validation.comment}`
                                  : `Commentaire : ${validation.comment}`}
                              </span>
                            ) : null}
                          </div>
                          {validation?.status === "REJECTED" &&
                          mode === "requester" &&
                          requesterCanUpload ? (
                            <p className="mt-2 inline-flex items-center gap-1.5 rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
                              Capture rejetée : vous pouvez téléverser une nouvelle capture.
                            </p>
                          ) : null}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2 lg:justify-end">
                        <AttachmentPreviewButton
                          ticketId={ticket.id}
                          attachment={attachment}
                        />
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => void handleDownload(attachment)}
                        >
                          <DownloadIcon />
                          Télécharger
                        </Button>
                        {canDelete ? (
                          <Button
                            variant="outline"
                            size="sm"
                            onClick={() => setDeletingAttachmentId(attachment.id)}
                            disabled={busy === `delete-${attachment.id}`}
                            className="text-red-700 hover:border-red-200 hover:bg-red-50"
                          >
                            <Trash2 aria-hidden="true" />
                            Supprimer
                          </Button>
                        ) : null}
                        {canDecide ? (
                          <>
                            <Button
                              size="sm"
                              onClick={() => void handleApprove(attachment.id)}
                              disabled={busy === `approve-${attachment.id}`}
                            >
                              {busy === `approve-${attachment.id}` ? (
                                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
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
                              }}
                            >
                              <XCircle aria-hidden="true" />
                              Rejeter
                            </Button>
                          </>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}

            {rejectingId ? (
              <div className="border-t border-border bg-surface-subtle px-5 py-4">
                <label
                  htmlFor="detail-reject-reason"
                  className="block text-[13px] font-medium text-foreground"
                >
                  Motif de rejet (obligatoire)
                </label>
                <Textarea
                  id="detail-reject-reason"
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
                    onClick={() => void handleReject(rejectingId)}
                    disabled={busy === `reject-${rejectingId}`}
                  >
                    {busy === `reject-${rejectingId}` ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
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
          </Card>
        </div>

        <div className="xl:sticky xl:top-20">
          {mode === "admin" ? (
            <Card>
              <CardHeader
                icon={<SlidersHorizontal aria-hidden="true" />}
                title="Actions"
                description="Gestion administrative du ticket."
              />
              <div className="divide-y divide-border">
                <div className="space-y-2.5 px-5 py-4">
                  <label
                    htmlFor="incident-type-select"
                    className="block text-[13px] font-medium text-foreground"
                  >
                    Type de demande
                  </label>
                  <p className="text-xs leading-relaxed text-muted-foreground">
                    Reclasser le type si le demandeur s&apos;est trompé (le type actuel est
                    corrigé sans modifier la description).
                  </p>
                  <Select
                    id="incident-type-select"
                    value={incidentTypeValue}
                    onChange={(e) => setIncidentTypeValue(e.target.value)}
                    disabled={ticket.status === "CLOTURE"}
                  >
                    <option value="">Non classé</option>
                    {INCIDENT_TYPES.map((type) => (
                      <option key={type} value={type}>
                        {incidentTypeLabels[type]}
                      </option>
                    ))}
                  </Select>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void handleIncidentTypeChange()}
                    disabled={
                      busy === "incident-type" ||
                      ticket.status === "CLOTURE" ||
                      (ticket.incident_type ?? "") === incidentTypeValue
                    }
                  >
                    {busy === "incident-type" ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    ) : null}
                    Enregistrer le type
                  </Button>
                </div>

                <div className="space-y-2.5 px-5 py-4">
                  <label
                    htmlFor="assignee-select"
                    className="block text-[13px] font-medium text-foreground"
                  >
                    Assignation
                  </label>
                  <Select
                    id="assignee-select"
                    value={assigneeId}
                    onChange={(e) => setAssigneeId(e.target.value)}
                    disabled={ticket.status === "CLOTURE"}
                  >
                    <option value="">Non assigné</option>
                    {assignableUsers.map((user) => (
                      <option key={user.id} value={user.id}>
                        {user.full_name} ({user.username})
                      </option>
                    ))}
                  </Select>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => void handleAssignmentChange()}
                    disabled={busy === "assign" || ticket.status === "CLOTURE"}
                  >
                    {busy === "assign" ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    ) : null}
                    Enregistrer l&apos;assignation
                  </Button>
                </div>

                <div className="space-y-2.5 px-5 py-4">
                  <label
                    htmlFor="status-select"
                    className="block text-[13px] font-medium text-foreground"
                  >
                    Changer le statut
                  </label>
                  <Select
                    id="status-select"
                    value={nextStatus}
                    onChange={(e) => setNextStatus(e.target.value as TicketStatus | "")}
                    disabled={adminTransitions.length === 0}
                  >
                    <option value="">
                      {adminTransitions.length
                        ? "Sélectionner un statut"
                        : "Aucune transition disponible"}
                    </option>
                    {adminTransitions.map((status) => (
                      <option key={status} value={status}>
                        {ticketStatusLabels[status]}
                      </option>
                    ))}
                  </Select>
                  {nextStatus === "CLOTURE" ? (
                    <div
                      className={cn(
                        "rounded-md border p-3 text-xs leading-relaxed",
                        closureEligible
                          ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                          : "border-amber-200 bg-amber-50 text-amber-900",
                      )}
                    >
                      <p className="font-semibold">Contrôle avant clôture</p>
                      <div className="mt-1.5 space-y-0.5 tabular">
                        <p>Captures approuvées : {approvedScreenshots}</p>
                        <p>Captures en attente : {pendingScreenshots}</p>
                        <p>Captures rejetées : {rejectedScreenshots}</p>
                      </div>
                      <p
                        className={cn(
                          "mt-2 font-medium",
                          closureEligible ? "text-emerald-800" : "text-red-700",
                        )}
                      >
                        {closureEligible
                          ? "Éligible : au moins une capture est approuvée et aucune capture n'est en attente."
                          : closureBlockReason}
                      </p>
                    </div>
                  ) : null}
                  <Button
                    size="sm"
                    onClick={() => void handleStatusChange()}
                    disabled={
                      !nextStatus ||
                      busy === "status" ||
                      (nextStatus === "CLOTURE" && !closureEligible)
                    }
                  >
                    {busy === "status" ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    ) : null}
                    Appliquer
                  </Button>
                </div>

                {canCancel ? (
                  <div className="space-y-2.5 px-5 py-4">
                    <p className="text-[13px] font-medium text-foreground">Annulation</p>
                    <p className="text-xs leading-relaxed text-muted-foreground">
                      Annulation métier (distincte de la clôture normale). Le ticket passera en
                      statut clôturé avec un historique d&apos;annulation.
                    </p>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setCancelDialogOpen(true)}
                      disabled={busy === "cancel"}
                      className="text-red-700 hover:border-red-200 hover:bg-red-50"
                    >
                      {busy === "cancel" ? (
                        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                      ) : (
                        <XCircle aria-hidden="true" />
                      )}
                      Annuler le ticket
                    </Button>
                  </div>
                ) : null}

                {ticket.status === "EN_ATTENTE_VALIDATION" ? (
                  <div className="px-5 py-4">
                    <div className="rounded-md border border-violet-200 bg-violet-50 p-3 text-xs leading-relaxed text-violet-900">
                      <p className="font-semibold">Validation requise</p>
                      <p className="mt-1">
                        Vérifiez les captures ci-contre avant de clôturer le ticket.
                      </p>
                    </div>
                  </div>
                ) : null}
              </div>
            </Card>
          ) : (
            <Card>
              <CardHeader
                icon={<ClipboardCheck aria-hidden="true" />}
                title="Suivi de la demande"
                description="Avancement et actions disponibles."
              />
              <div className="space-y-5 px-5 py-5">
                <TicketWorkflowSteps status={ticket.status} />
                {ticket.status === "NOUVEAU" ? (
                  <p className="rounded-md border border-violet-200 bg-violet-50 px-3 py-2.5 text-xs leading-relaxed text-violet-900">
                    Votre demande est enregistrée. Vous pouvez encore modifier votre déclaration
                    tant qu&apos;elle est au statut Nouveau.
                  </p>
                ) : ticket.status === "EN_ATTENTE_VALIDATION" ? (
                  <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs leading-relaxed text-amber-900">
                    Ajoutez au moins une capture d&apos;écran pour permettre la validation de
                    votre demande.
                  </p>
                ) : ticket.status === "CLOTURE" ? (
                  <p className="rounded-md border border-emerald-200 bg-emerald-50 px-3 py-2.5 text-xs leading-relaxed text-emerald-900">
                    Ce ticket est clôturé et ne peut plus être modifié.
                  </p>
                ) : null}
                {canCancel ? (
                  <div className="space-y-2.5 border-t border-border pt-4">
                    <p className="text-[13px] font-medium text-foreground">Annulation</p>
                    <p className="text-xs leading-relaxed text-muted-foreground">
                      Annulation métier (distincte de la clôture normale). Le ticket passera en
                      statut clôturé avec un historique d&apos;annulation.
                    </p>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setCancelDialogOpen(true)}
                      disabled={busy === "cancel"}
                      className="text-red-700 hover:border-red-200 hover:bg-red-50"
                    >
                      {busy === "cancel" ? (
                        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                      ) : (
                        <XCircle aria-hidden="true" />
                      )}
                      Annuler le ticket
                    </Button>
                  </div>
                ) : null}
              </div>
            </Card>
          )}
        </div>
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader
            icon={<MessageSquare aria-hidden="true" />}
            title="Commentaires"
            description="Échanges liés au ticket."
          />
          <div className="space-y-4 px-5 py-4">
            {comments.length === 0 ? (
              <p className="rounded-md border border-dashed border-border bg-surface-subtle px-4 py-6 text-center text-[13px] text-muted-foreground">
                Aucun commentaire.
              </p>
            ) : (
              <ul className="space-y-3">
                {comments.map((comment) => (
                  <li
                    key={comment.id}
                    className="rounded-lg border border-border bg-surface px-3.5 py-3"
                  >
                    <div className="flex flex-wrap items-center gap-2 text-[11px] text-muted-foreground">
                      <UserAvatar name={comment.user.full_name} size="sm" />
                      <span className="text-[12px] font-semibold text-foreground">
                        {comment.user.full_name}
                      </span>
                      <span className="tabular">{formatDateTime(comment.created_at)}</span>
                      {comment.is_internal ? (
                        <span className="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                          Interne
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-2.5 whitespace-pre-wrap text-[13px] leading-relaxed text-foreground">
                      {comment.content}
                    </p>
                  </li>
                ))}
              </ul>
            )}

            <form onSubmit={submitComment} className="border-t border-border pt-4">
              <label
                htmlFor="new-comment"
                className="block text-[13px] font-medium text-foreground"
              >
                Ajouter un commentaire
              </label>
              <Textarea
                id="new-comment"
                value={commentText}
                onChange={(e) => setCommentText(e.target.value)}
                rows={3}
                className="mt-1.5 resize-y"
                placeholder="Votre commentaire..."
              />
              {mode === "admin" ? (
                <label className="mt-2.5 flex items-start gap-2 text-xs text-foreground">
                  <input
                    type="checkbox"
                    checked={commentInternal}
                    onChange={(e) => setCommentInternal(e.target.checked)}
                    className="mt-0.5 size-3.5 rounded border-input accent-[color:var(--primary)]"
                  />
                  Commentaire interne (visible uniquement par les administrateurs)
                </label>
              ) : null}
              <div className="mt-3">
                <Button
                  type="submit"
                  size="sm"
                  disabled={busy === "comment" || !commentText.trim()}
                >
                  {busy === "comment" ? (
                    <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                  ) : (
                    <Send aria-hidden="true" />
                  )}
                  Envoyer
                </Button>
              </div>
            </form>
          </div>
        </Card>

        <Card>
          <CardHeader
            icon={<History aria-hidden="true" />}
            title="Historique"
            description="Journal d'audit des actions du ticket."
          />
          <div className="scrollbar-thin max-h-[520px] overflow-y-auto px-5 py-4">
            <TicketHistoryTimeline entries={history} userNames={userNames} />
          </div>
        </Card>
      </div>

      <ConfirmDialog
        open={cancelDialogOpen}
        onClose={() => {
          if (busy !== "cancel") setCancelDialogOpen(false);
        }}
        onConfirm={() => void performCancel()}
        title="Annuler le ticket ?"
        description="Le ticket passera au statut clôturé avec un historique d'annulation."
        confirmLabel="Confirmer l'annulation"
        cancelLabel="Retour"
        loading={busy === "cancel"}
      />

      <ConfirmDialog
        open={Boolean(deletingAttachmentId)}
        onClose={() => {
          if (!busy?.startsWith("delete-")) setDeletingAttachmentId(null);
        }}
        onConfirm={() => {
          if (deletingAttachmentId) void handleDeleteAttachment(deletingAttachmentId);
        }}
        title="Supprimer cette pièce jointe ?"
        description="La capture sera définitivement supprimée du ticket."
        confirmLabel="Supprimer"
        cancelLabel="Annuler"
        loading={Boolean(
          deletingAttachmentId && busy === `delete-${deletingAttachmentId}`,
        )}
      />
    </div>
  );
}

function DownloadIcon() {
  return (
    <svg
      className="size-4"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </svg>
  );
}
