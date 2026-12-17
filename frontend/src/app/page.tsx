import { Suspense } from "react";
import { redirect } from "next/navigation";

import { FullPageLoader } from "@/components/layout/page-loading";
import { getCurrentUser } from "@/lib/auth";
import { homePathForRole } from "@/lib/auth-types";

export default function HomePage() {
  return (
    <Suspense fallback={<FullPageLoader />}>
      <RedirectToHome />
    </Suspense>
  );
}

async function RedirectToHome() {
  const user = await getCurrentUser();
  redirect(user ? homePathForRole(user.role) : "/login");
  return null;
}
