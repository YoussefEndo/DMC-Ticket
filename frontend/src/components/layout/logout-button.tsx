"use client";

import { Loader2, LogOut } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { getCsrfToken } from "@/lib/csrf";
import { apiBaseUrl } from "@/lib/config";

export function LogoutButton() {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleLogout() {
    if (loading) {
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const csrfToken = getCsrfToken();
      const response = await fetch(`${apiBaseUrl.replace(/\/$/, "")}/auth/logout`, {
        method: "POST",
        credentials: "include",
        headers: csrfToken ? { "X-CSRF-Token": csrfToken } : {},
      });

      if (response.ok || response.status === 401) {
        router.replace("/login");
        router.refresh();
        return;
      }

      setError("Déconnexion impossible. Réessayez.");
    } catch {
      setError("Déconnexion impossible. Vérifiez votre connexion.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="relative flex flex-col items-end">
      <Button
        type="button"
        variant="ghost"
        size="sm"
        onClick={handleLogout}
        disabled={loading}
        aria-label="Se déconnecter"
        title="Se déconnecter"
        className="px-2.5 text-muted-foreground hover:text-foreground"
      >
        {loading ? (
          <Loader2 className="animate-spin" aria-hidden="true" />
        ) : (
          <LogOut aria-hidden="true" />
        )}
        <span className="hidden lg:inline">Déconnexion</span>
      </Button>
      {error ? (
        <span
          role="alert"
          className="absolute right-0 top-full mt-1 w-44 rounded-md border border-red-200 bg-red-50 px-2 py-1 text-[10px] leading-tight text-red-700 shadow-card"
        >
          {error}
        </span>
      ) : null}
    </div>
  );
}
