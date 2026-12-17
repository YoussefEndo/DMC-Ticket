import type { Metadata } from "next";
import Link from "next/link";
import { ClipboardCheck } from "lucide-react";

import { PageHeader } from "@/components/shared/feedback";
import { TicketList } from "@/components/tickets/ticket-list";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = { title: "Tous les tickets" };

export default function AdminTicketsPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Administration"
        title="Tous les tickets"
        description="Consultez, filtrez et traitez l'ensemble des tickets DMC de l'UAP1."
        actions={
          <Button asChild variant="outline" size="sm">
            <Link href="/admin/validations">
              <ClipboardCheck aria-hidden="true" />
              Validation des captures
            </Link>
          </Button>
        }
      />
      <TicketList mode="admin" basePath="/admin/tickets" />
    </div>
  );
}
