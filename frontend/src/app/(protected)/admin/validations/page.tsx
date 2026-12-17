import type { Metadata } from "next";

import { PageHeader } from "@/components/shared/feedback";
import { AdminValidations } from "@/components/tickets/admin-validations";

export const metadata: Metadata = { title: "Validation des captures" };

export default function AdminValidationsPage() {
  return (
    <div>
      <PageHeader
        eyebrow="Administration"
        title="Validation des captures"
        description="Contrôlez les captures des tickets en attente de validation. La clôture dépend de décisions valides côté serveur."
      />
      <AdminValidations />
    </div>
  );
}
