import "server-only";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import type { AuthUser, Role } from "@/lib/auth-types";
import { homePathForRole } from "@/lib/auth-types";
import { apiBaseUrl } from "@/lib/config";

export const getCurrentUser = cache(async (): Promise<AuthUser | null> => {
  const cookieStore = await cookies();
  const cookieHeader = cookieStore.toString();

  if (!cookieHeader) {
    return null;
  }

  try {
    const response = await fetch(`${apiBaseUrl.replace(/\/$/, "")}/auth/me`, {
      headers: { cookie: cookieHeader },
      cache: "no-store",
    });

    if (!response.ok) {
      return null;
    }

    return (await response.json()) as AuthUser;
  } catch {
    return null;
  }
});

export async function requirePageUser(expectedRole: Role): Promise<AuthUser> {
  const user = await getCurrentUser();
  if (!user) {
    redirect("/login");
  }
  if (user.role !== expectedRole) {
    redirect(homePathForRole(user.role));
  }
  return user;
}
