"use client";

import { Eye, EyeOff, Loader2, LogIn } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { InlineAlert } from "@/components/ui/form";
import { homePathForRole, type LoginResponse } from "@/lib/auth-types";
import { apiBaseUrl } from "@/lib/config";

function loginErrorMessage(status: number): string {
  if (status === 401) {
    return "Identifiants invalides.";
  }
  if (status === 403) {
    return "Requête refusée. Rechargez la page et réessayez.";
  }
  if (status === 503) {
    return "Service d'authentification temporairement indisponible. Réessayez plus tard.";
  }
  return "Connexion impossible. Réessayez.";
}

export function LoginForm() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) {
      return;
    }

    setLoading(true);
    setError(null);

    try {
      const response = await fetch(`${apiBaseUrl.replace(/\/$/, "")}/auth/login`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });

      if (!response.ok) {
        setError(loginErrorMessage(response.status));
        return;
      }

      const data = (await response.json()) as LoginResponse;
      router.replace(homePathForRole(data.user.role));
      router.refresh();
    } catch {
      setError("Service indisponible. Vérifiez votre connexion et réessayez.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-5" aria-label="Connexion">
      <div className="space-y-1.5">
        <label
          htmlFor="username"
          className="block text-[13px] font-medium text-foreground"
        >
          Nom d&apos;utilisateur
        </label>
        <input
          id="username"
          name="username"
          type="text"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          required
          autoFocus
          disabled={loading}
          value={username}
          onChange={(event) => setUsername(event.target.value)}
          className="h-11 w-full rounded-md border border-input bg-surface px-3.5 text-sm text-foreground shadow-[0_1px_1px_rgba(16,39,70,0.03)] outline-none transition-all duration-150 placeholder:text-slate-400 hover:border-border-strong focus:border-primary focus:ring-2 focus:ring-primary/15 disabled:opacity-60"
          placeholder="prenom.nom"
        />
      </div>

      <div className="space-y-1.5">
        <label
          htmlFor="password"
          className="block text-[13px] font-medium text-foreground"
        >
          Mot de passe
        </label>
        <div className="relative">
          <input
            id="password"
            name="password"
            type={showPassword ? "text" : "password"}
            autoComplete="current-password"
            required
            disabled={loading}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            aria-describedby={error ? "login-error" : undefined}
            className="h-11 w-full rounded-md border border-input bg-surface px-3.5 pr-11 text-sm text-foreground shadow-[0_1px_1px_rgba(16,39,70,0.03)] outline-none transition-all duration-150 placeholder:text-slate-400 hover:border-border-strong focus:border-primary focus:ring-2 focus:ring-primary/15 disabled:opacity-60"
            placeholder="Votre mot de passe"
          />
          <button
            type="button"
            onClick={() => setShowPassword((visible) => !visible)}
            aria-label={showPassword ? "Masquer le mot de passe" : "Afficher le mot de passe"}
            aria-pressed={showPassword}
            disabled={loading}
            className="absolute inset-y-0 right-0 flex w-11 items-center justify-center rounded-r-md text-muted-foreground transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring/50 disabled:opacity-50"
          >
            {showPassword ? (
              <EyeOff className="size-4" aria-hidden="true" />
            ) : (
              <Eye className="size-4" aria-hidden="true" />
            )}
          </button>
        </div>
      </div>

      {error ? (
        <div id="login-error">
          <InlineAlert variant="danger">{error}</InlineAlert>
        </div>
      ) : null}

      <Button type="submit" size="lg" className="h-11 w-full" disabled={loading}>
        {loading ? (
          <>
            <Loader2 className="animate-spin" aria-hidden="true" />
            Connexion en cours…
          </>
        ) : (
          <>
            <LogIn aria-hidden="true" />
            Se connecter
          </>
        )}
      </Button>

      <p className="text-center text-[11px] text-muted-foreground">
        Compte local DMC ou Active Directory
      </p>
    </form>
  );
}
