"use client";

import type { LucideIcon } from "lucide-react";
import {
  ChevronRight,
  ClipboardCheck,
  FilePlus2,
  LayoutDashboard,
  ListChecks,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
  Ticket,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";

import { LogoutButton } from "@/components/layout/logout-button";
import { UserAvatar } from "@/components/shared/user-avatar";
import { providerLabels, roleLabels, type AuthUser } from "@/lib/auth-types";
import { cn } from "@/lib/utils";

type NavigationItem = {
  label: string;
  href: string;
  icon: LucideIcon;
  exact?: boolean;
};

const requesterNavigation: NavigationItem[] = [
  { label: "Tableau de bord", href: "/demandeur", icon: LayoutDashboard, exact: true },
  { label: "Mes tickets", href: "/tickets", icon: Ticket },
  { label: "Nouveau ticket", href: "/tickets/new", icon: FilePlus2 },
];

const adminNavigation: NavigationItem[] = [
  { label: "Tableau de bord", href: "/admin", icon: LayoutDashboard, exact: true },
  { label: "Tous les tickets", href: "/admin/tickets", icon: ListChecks },
  { label: "Validation des captures", href: "/admin/validations", icon: ClipboardCheck },
];

function isActive(pathname: string, item: NavigationItem): boolean {
  if (item.exact) return pathname === item.href;
  return pathname === item.href || pathname.startsWith(`${item.href}/`);
}

function NavigationLinks({
  items,
  onNavigate,
  collapsed = false,
}: {
  items: NavigationItem[];
  onNavigate?: () => void;
  collapsed?: boolean;
}) {
  const pathname = usePathname();
  return (
    <ul className="space-y-1">
      {items.map((item) => {
        const Icon = item.icon;
        const active = isActive(pathname, item);
        return (
          <li key={item.href}>
            <Link
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              title={collapsed ? item.label : undefined}
              className={cn(
                "group relative flex h-10 items-center rounded-lg text-[13px] font-medium transition-all duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-400/60",
                collapsed ? "justify-center px-0" : "gap-3 px-3",
                active
                  ? "bg-white/10 text-white shadow-[inset_0_0_0_1px_rgba(255,255,255,0.08)]"
                  : "text-slate-400 hover:bg-white/[0.06] hover:text-slate-100",
              )}
            >
              {active ? (
                <span
                  aria-hidden="true"
                  className="absolute left-0 top-1/2 h-5 w-[3px] -translate-y-1/2 rounded-r-full bg-violet-300"
                />
              ) : null}
              <Icon
                className={cn(
                  "size-4 shrink-0 transition-colors",
                  active ? "text-violet-300" : "text-slate-500 group-hover:text-slate-300",
                )}
                aria-hidden="true"
              />
              <span className={cn("truncate", collapsed && "sr-only")}>{item.label}</span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function SidebarContent({
  user,
  onNavigate,
  collapsed = false,
  onToggleCollapse,
  showCollapseToggle = false,
}: {
  user: AuthUser;
  onNavigate?: () => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  showCollapseToggle?: boolean;
}) {
  const isAdmin = user.role === "ADMINISTRATEUR";
  const items = isAdmin ? adminNavigation : requesterNavigation;
  return (
    <>
      <div
        className={cn(
          "relative flex h-16 items-center border-b border-white/[0.08]",
          collapsed ? "justify-center px-2" : "gap-3 px-5",
        )}
      >
        <span className="flex size-9 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-white ring-1 ring-white/15">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/enteor_logo.jpeg"
            alt="Enteor"
            className="h-full w-full object-contain"
          />
        </span>
        {!collapsed ? (
          <span className="min-w-0 flex-1 leading-tight">
            <span className="block truncate text-[13px] font-semibold tracking-[-0.01em] text-white">
              DMC Ticket Management
            </span>
            <span className="block text-[11px] text-slate-400">Gestion industrielle · UAP1</span>
          </span>
        ) : null}
        {showCollapseToggle && onToggleCollapse && !collapsed ? (
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label="Réduire la barre latérale"
            title="Réduire la barre latérale"
            className="ml-auto inline-flex size-8 shrink-0 items-center justify-center rounded-md text-slate-400 transition-colors hover:bg-white/[0.08] hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-400/60"
          >
            <PanelLeftClose className="size-4" aria-hidden="true" />
          </button>
        ) : null}
      </div>

      <nav
        aria-label="Navigation principale"
        className={cn("scrollbar-thin flex-1 overflow-y-auto py-5", collapsed ? "px-2" : "px-3")}
      >
        {!collapsed ? (
          <p className="mb-2.5 px-3 text-[10px] font-semibold uppercase tracking-[0.16em] text-slate-500">
            {isAdmin ? "Administration" : "Espace demandeur"}
          </p>
        ) : (
          <p className="sr-only">{isAdmin ? "Administration" : "Espace demandeur"}</p>
        )}
        <NavigationLinks items={items} onNavigate={onNavigate} collapsed={collapsed} />
      </nav>

      <div className={cn("border-t border-white/[0.08] py-4", collapsed ? "px-2" : "px-4")}>
        {collapsed ? (
          <div className="flex flex-col items-center gap-2">
            {showCollapseToggle && onToggleCollapse ? (
              <button
                type="button"
                onClick={onToggleCollapse}
                aria-label="Développer la barre latérale"
                title="Développer la barre latérale"
                className="inline-flex size-10 items-center justify-center rounded-lg text-slate-400 transition-colors hover:bg-white/[0.08] hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-400/60"
              >
                <PanelLeftOpen className="size-4" aria-hidden="true" />
              </button>
            ) : null}
            <span
              className="inline-flex size-10 items-center justify-center rounded-lg border border-white/[0.08] bg-white/[0.04] text-emerald-400"
              title="Accès sécurisé"
            >
              <ShieldCheck className="size-4" aria-hidden="true" />
              <span className="sr-only">Accès sécurisé</span>
            </span>
          </div>
        ) : (
          <>
            <div className="rounded-lg border border-white/[0.08] bg-white/[0.04] px-3 py-2.5">
              <div className="flex items-start gap-2">
                <ShieldCheck className="mt-0.5 size-3.5 shrink-0 text-emerald-400" aria-hidden="true" />
                <div>
                  <p className="text-[11px] font-medium text-slate-200">Accès sécurisé</p>
                  <p className="mt-0.5 text-[10px] leading-relaxed text-slate-500">
                    Sessions contrôlées et autorisations vérifiées côté serveur.
                  </p>
                </div>
              </div>
            </div>
            <div className="mt-3 flex items-center justify-between gap-2 px-1">
              <p className="text-[10px] text-slate-600">Plateforme interne DMC</p>
              {showCollapseToggle && onToggleCollapse ? (
                <button
                  type="button"
                  onClick={onToggleCollapse}
                  aria-label="Réduire la barre latérale"
                  title="Réduire la barre latérale"
                  className="inline-flex size-7 items-center justify-center rounded-md text-slate-500 transition-colors hover:bg-white/[0.08] hover:text-slate-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-400/60"
                >
                  <PanelLeftClose className="size-3.5" aria-hidden="true" />
                </button>
              ) : null}
            </div>
          </>
        )}
      </div>
    </>
  );
}

export function AppShell({
  user,
  children,
}: {
  user: AuthUser;
  children: ReactNode;
}) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(true);
  const pathname = usePathname();
  const isAdmin = user.role === "ADMINISTRATEUR";
  const items = isAdmin ? adminNavigation : requesterNavigation;
  const active = items.find((item) => isActive(pathname, item));

  useEffect(() => {
    if (!mobileOpen) return;
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMobileOpen(false);
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [mobileOpen]);

  useEffect(() => {
    const stored = window.localStorage.getItem("dmc:sidebar-collapsed");
    if (stored === "false") {
      const id = window.requestAnimationFrame(() => setCollapsed(false));
      return () => window.cancelAnimationFrame(id);
    }
    if (stored === "true") {
      const id = window.requestAnimationFrame(() => setCollapsed(true));
      return () => window.cancelAnimationFrame(id);
    }
  }, []);

  useEffect(() => {
    const timer = setTimeout(() => setMobileOpen(false), 0);
    return () => clearTimeout(timer);
  }, [pathname]);

  function toggleCollapsed() {
    setCollapsed((previous) => {
      const next = !previous;
      window.localStorage.setItem("dmc:sidebar-collapsed", next ? "true" : "false");
      return next;
    });
  }

  return (
    <div className="min-h-screen bg-background">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[90] focus:rounded-md focus:bg-surface focus:px-3 focus:py-2 focus:text-sm focus:font-medium focus:text-foreground focus:shadow-overlay"
      >
        Aller au contenu principal
      </a>

      <aside
        className={cn(
          "fixed inset-y-0 left-0 z-30 hidden flex-col overflow-hidden bg-sidebar transition-[width] duration-200 ease-out md:flex",
          collapsed ? "w-[76px]" : "w-[264px]",
        )}
      >
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 top-0 h-56 bg-[radial-gradient(ellipse_at_top,rgba(124,58,237,0.16),transparent_70%)]"
        />
        <div className="relative flex h-full flex-col">
          <SidebarContent
            user={user}
            collapsed={collapsed}
            onToggleCollapse={toggleCollapsed}
            showCollapseToggle
          />
        </div>
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-50 md:hidden" role="dialog" aria-modal="true" aria-label="Navigation mobile">
          <button
            type="button"
            aria-label="Fermer le menu"
            className="absolute inset-0 animate-fade-in bg-slate-950/50 backdrop-blur-[2px]"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="absolute inset-y-0 left-0 flex w-72 max-w-[86vw] animate-slide-in-left flex-col bg-sidebar shadow-overlay">
            <div className="absolute right-3 top-3 z-10">
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                className="inline-flex size-8 items-center justify-center rounded-md text-slate-300 transition-colors hover:bg-white/10 hover:text-white focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-violet-400/60"
                aria-label="Fermer la navigation"
              >
                <X className="size-4" aria-hidden="true" />
              </button>
            </div>
            <SidebarContent user={user} onNavigate={() => setMobileOpen(false)} collapsed={false} />
          </aside>
        </div>
      ) : null}

      <div className={cn("transition-[padding-left] duration-200 ease-out", collapsed ? "md:pl-[76px]" : "md:pl-[264px]")}>
        <header className="sticky top-0 z-20 flex h-16 items-center justify-between gap-3 border-b border-border/80 bg-surface/90 px-4 backdrop-blur-md supports-[backdrop-filter]:bg-surface/80 sm:px-6 lg:px-8">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              className="inline-flex size-9 shrink-0 items-center justify-center rounded-md border border-border bg-surface text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 md:hidden"
              aria-label="Ouvrir la navigation"
              onClick={() => setMobileOpen(true)}
            >
              <Menu className="size-4" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={toggleCollapsed}
              aria-label={collapsed ? "Développer la barre latérale" : "Réduire la barre latérale"}
              title={collapsed ? "Développer la barre latérale" : "Réduire la barre latérale"}
              className="hidden size-9 shrink-0 items-center justify-center rounded-md border border-border bg-surface text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring/40 md:inline-flex"
            >
              {collapsed ? (
                <PanelLeftOpen className="size-4" aria-hidden="true" />
              ) : (
                <PanelLeftClose className="size-4" aria-hidden="true" />
              )}
            </button>
            <span className="flex size-8 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-white ring-1 ring-border md:hidden">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/enteor_logo.jpeg" alt="Enteor" className="h-full w-full object-contain" />
            </span>
            <nav aria-label="Fil d'Ariane" className="flex min-w-0 items-center gap-1.5 text-xs">
              <span className="hidden font-medium text-muted-foreground sm:inline">DMC</span>
              <ChevronRight
                className="hidden size-3.5 text-slate-300 sm:inline"
                aria-hidden="true"
              />
              <span className="hidden truncate text-muted-foreground md:inline">
                {isAdmin ? "Administration" : "Espace demandeur"}
              </span>
              <ChevronRight
                className="hidden size-3.5 text-slate-300 md:inline"
                aria-hidden="true"
              />
              <span className="truncate font-semibold text-foreground">
                {active?.label ?? (isAdmin ? "Espace administrateur" : "Espace demandeur")}
              </span>
            </nav>
          </div>

          <div className="flex items-center gap-2 sm:gap-3">
            <span
              className={cn(
                "hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-[11px] font-medium sm:inline-flex",
                isAdmin
                  ? "border-violet-200 bg-violet-50 text-violet-800"
                  : "border-slate-200 bg-slate-50 text-slate-600",
              )}
            >
              <span
                aria-hidden="true"
                className={cn(
                  "size-1.5 rounded-full",
                  isAdmin ? "bg-violet-500" : "bg-slate-400",
                )}
              />
              {roleLabels[user.role]}
            </span>
            <span className="hidden h-6 w-px bg-border md:block" aria-hidden="true" />
            <div className="hidden min-w-0 text-right sm:block">
              <p className="max-w-40 truncate text-[12px] font-semibold leading-4 text-foreground">
                {user.full_name}
              </p>
              <p className="text-[10px] leading-3 text-muted-foreground">
                {providerLabels[user.auth_provider]}
              </p>
            </div>
            <span title={`${user.full_name} — ${roleLabels[user.role]}`}>
              <UserAvatar name={user.full_name} size="md" />
            </span>
            <LogoutButton />
          </div>
        </header>

        <main
          id="main-content"
          className="mx-auto w-full max-w-[1440px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8"
        >
          {children}
          <footer className="mt-10 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-border pt-4 text-[11px] text-muted-foreground">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span>DMC Ticket Management — Usage interne</span>
              <span className="hidden text-border-strong sm:inline" aria-hidden="true">•</span>
              <span>Développé par BOUBOUCHE Youssef</span>
            </div>
            <span>Plateforme de gestion industrielle · UAP1</span>
          </footer>
        </main>
      </div>
    </div>
  );
}
