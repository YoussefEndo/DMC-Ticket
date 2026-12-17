import { Suspense } from "react";
import type { Metadata } from "next";

import { TicketDetailSkeleton } from "@/components/layout/page-loading";
import { TicketDetailView } from "@/components/tickets/ticket-detail-view";

export const metadata: Metadata = { title: "Détail ticket (admin)" };

export default async function AdminTicketDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <Suspense fallback={<TicketDetailSkeleton />}>
      <TicketDetailView ticketId={id} mode="admin" backHref="/admin/tickets" />
    </Suspense>
  );
}
