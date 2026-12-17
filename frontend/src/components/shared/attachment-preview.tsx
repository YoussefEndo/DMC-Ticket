"use client";

import { Eye, FileImage, Loader2 } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/dialog";
import { InlineAlert } from "@/components/ui/form";
import { ticketsApi } from "@/lib/api/endpoints";
import { ApiError } from "@/lib/api/http";
import { formatDateTime, formatFileSize } from "@/lib/format";
import type { Attachment } from "@/types/api";

export function AttachmentPreviewButton({
  ticketId,
  attachment,
  size = "sm",
}: {
  ticketId: string;
  attachment: Attachment;
  size?: "sm" | "default";
}) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [url]);

  async function openPreview() {
    setOpen(true);
    if (url) return;
    setLoading(true);
    setError(null);
    try {
      const { blob } = await ticketsApi.downloadAttachment(ticketId, attachment.id);
      setUrl(URL.createObjectURL(blob));
    } catch (e) {
      setError(e instanceof ApiError ? e.detail : "Impossible de charger l'aperçu.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <Button
        type="button"
        variant="outline"
        size={size}
        onClick={() => void openPreview()}
      >
        <Eye aria-hidden="true" />
        Aperçu
      </Button>
      <Modal
        open={open}
        onClose={() => setOpen(false)}
        title={attachment.file_name}
        description={`${formatFileSize(attachment.file_size)} · Ajoutée le ${formatDateTime(attachment.created_at)} par ${attachment.uploader.full_name}`}
        size="xl"
      >
        {loading ? (
          <div className="flex h-64 items-center justify-center text-sm text-muted-foreground">
            <Loader2 className="mr-2 size-4 animate-spin" aria-hidden="true" />
            Chargement de l&apos;aperçu...
          </div>
        ) : error ? (
          <InlineAlert variant="danger" title="Aperçu indisponible">
            {error}
          </InlineAlert>
        ) : url ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={url}
            alt={`Aperçu de ${attachment.file_name}`}
            className="mx-auto max-h-[70vh] w-auto max-w-full rounded-md border border-border bg-surface-inset object-contain"
          />
        ) : (
          <div className="flex h-64 flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
            <FileImage className="size-6" aria-hidden="true" />
            Aucun aperçu disponible.
          </div>
        )}
      </Modal>
    </>
  );
}
