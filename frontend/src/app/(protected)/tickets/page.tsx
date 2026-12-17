import type { Metadata } from "next";
import Link from "next/link";
import { Plus } from "lucide-react";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/shared/feedback";
import { TicketList } from "@/components/tickets/ticket-list";

export const metadata: Metadata = { title: "Mes tickets" };

export default function TicketsPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Demandeur"
        title="Mes tickets"
        description="Consultez, filtrez et suivez l'ensemble de vos demandes DMC."
        actions={
          <Button asChild size="sm">
            <Link href="/tickets/new">
              <Plus aria-hidden="true" />
              Nouveau ticket
            </Link>
          </Button>
        }
      />
      <TicketList mode="requester" basePath="/tickets" />
    </div>
  );
}
