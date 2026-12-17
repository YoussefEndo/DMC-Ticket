import { redirect } from "next/navigation";
import type { ReactNode } from "react";
import { Suspense } from "react";

import { ContentLoader } from "@/components/layout/page-loading";
import { getCurrentUser } from "@/lib/auth";

export default function RequesterLayout({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<ContentLoader />}>
      <RequesterGuard>{children}</RequesterGuard>
    </Suspense>
  );
}

async function RequesterGuard({ children }: { children: ReactNode }) {
  const user = await getCurrentUser();
  if (!user) {
    redirect("/login");
  }
  if (user.role !== "DEMANDEUR") {
    redirect("/admin");
  }
  return children;
}
