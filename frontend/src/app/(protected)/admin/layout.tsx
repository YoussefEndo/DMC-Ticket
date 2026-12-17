import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { Suspense } from "react";

import { ContentLoader } from "@/components/layout/page-loading";
import { getCurrentUser } from "@/lib/auth";

export default function AdminLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<ContentLoader />}>
      <AdminGuard>{children}</AdminGuard>
    </Suspense>
  );
}

async function AdminGuard({ children }: { children: ReactNode }) {
  const user = await getCurrentUser();
  if (!user) {
    redirect("/login");
  }
  if (user.role !== "ADMINISTRATEUR") {
    redirect("/demandeur");
  }
  return children;
}
