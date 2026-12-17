import {
  ArrowRight,
  BadgeCheck,
  ClipboardCheck,
  LockKeyhole,
  ShieldCheck,
  Workflow,
} from "lucide-react";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import { LoginForm } from "@/components/auth/login-form";
import { FullPageLoader } from "@/components/layout/page-loading";
import { getCurrentUser } from "@/lib/auth";
import { homePathForRole } from "@/lib/auth-types";

export const metadata: Metadata = {
  title: "Connexion",
};

const workflowSteps = [
  { label: "Déclaration", icon: ClipboardCheck },
  { label: "Suivi", icon: Workflow },
  { label: "Validation", icon: BadgeCheck },
  { label: "Clôture", icon: ShieldCheck },
];

export default function LoginPage() {
  return (
    <Suspense fallback={<FullPageLoader />}>
      <LoginGate />
    </Suspense>
  );
}

async function LoginGate() {
  const user = await getCurrentUser();
  if (user) {
    redirect(homePathForRole(user.role));
  }
  return <LoginScreen />;
}

function LoginScreen() {
  return (
    <div className="relative min-h-screen overflow-x-hidden bg-[#f6f5f9] lg:h-screen lg:overflow-hidden">
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_70%_50%_at_15%_10%,rgba(124,58,237,0.12),transparent_60%),radial-gradient(ellipse_50%_40%_at_85%_80%,rgba(105,65,198,0.10),transparent_60%)]"
      />
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 opacity-[0.45]"
        style={{
          backgroundImage:
            "linear-gradient(to right, rgba(31,27,46,0.025) 1px, transparent 1px), linear-gradient(to bottom, rgba(31,27,46,0.025) 1px, transparent 1px)",
          backgroundSize: "32px 32px",
        }}
      />

      <div className="relative mx-auto flex min-h-screen w-full max-w-[1520px] flex-col px-4 py-4 sm:px-6 lg:h-full lg:min-h-0 lg:px-8 lg:py-5">
        <header className="flex items-center justify-between gap-4 pb-4 lg:pb-5">
          <div className="flex items-center gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-white shadow-card ring-1 ring-border">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src="/enteor_logo.jpeg" alt="Enteor" className="h-full w-full object-contain" />
            </span>
            <div className="leading-tight">
              <p className="text-sm font-semibold tracking-[-0.01em] text-foreground">
                DMC Ticket Management
              </p>
              <p className="text-[11px] text-muted-foreground">Gestion industrielle · UAP1</p>
            </div>
          </div>
          <div className="hidden items-center gap-2 rounded-full border border-border bg-white/80 px-3 py-1.5 text-[11px] font-medium text-muted-foreground shadow-sm backdrop-blur sm:inline-flex">
            <span className="size-1.5 rounded-full bg-emerald-500" aria-hidden="true" />
            Plateforme interne sécurisée
          </div>
        </header>

        <div className="grid min-h-0 flex-1 items-stretch gap-5 lg:grid-cols-[1.05fr_0.95fr] xl:gap-6">
          <section className="relative flex min-h-0 flex-col overflow-hidden rounded-2xl border border-[#2f2845] bg-[#1f1b2e] p-6 text-white shadow-[0_20px_60px_rgba(31,27,46,0.28)] sm:p-7 lg:p-8 xl:p-10">
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_60%_50%_at_20%_0%,rgba(167,139,250,0.22),transparent_55%),radial-gradient(ellipse_45%_45%_at_85%_100%,rgba(124,58,237,0.18),transparent_60%)]"
            />
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 opacity-[0.18]"
              style={{
                backgroundImage:
                  "linear-gradient(to right, rgba(255,255,255,0.08) 1px, transparent 1px), linear-gradient(to bottom, rgba(255,255,255,0.08) 1px, transparent 1px)",
                backgroundSize: "44px 44px",
              }}
            />
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -right-16 top-20 size-64 rounded-full border border-white/[0.07]"
            />
            <div
              aria-hidden="true"
              className="pointer-events-none absolute -right-6 top-30 size-44 rounded-full border border-white/[0.07]"
            />

            <div
              aria-hidden="true"
              className="pointer-events-none absolute right-4 top-10 hidden h-72 w-72 md:block lg:right-6 lg:top-12 xl:right-10 xl:h-80 xl:w-80"
            >
              <div className="perspective-1200 absolute inset-0">
                <div className="preserve-3d animate-float-3d-slow absolute left-1/2 top-1/2 h-52 w-52 -translate-x-1/2 -translate-y-1/2 rounded-[28px] border border-violet-300/20 bg-[linear-gradient(135deg,rgba(167,139,250,0.20),rgba(255,255,255,0.03))] shadow-[0_20px_50px_rgba(0,0,0,0.22)]">
                  <div className="absolute inset-4 rounded-[20px] border border-white/10 bg-white/[0.03]" />
                  <div className="absolute left-7 top-7 h-2 w-14 rounded-full bg-violet-300/50" />
                  <div className="absolute left-7 top-12 h-2 w-24 rounded-full bg-white/15" />
                  <div className="absolute left-7 top-16 h-2 w-20 rounded-full bg-white/10" />
                  <div className="absolute bottom-7 left-7 right-7 grid grid-cols-3 gap-2">
                    <div className="h-10 rounded-lg bg-violet-400/15 ring-1 ring-white/10" />
                    <div className="h-10 rounded-lg bg-white/[0.06] ring-1 ring-white/10" />
                    <div className="h-10 rounded-lg bg-violet-300/10 ring-1 ring-white/10" />
                  </div>
                </div>

                <div className="preserve-3d animate-float-3d absolute left-[58%] top-[28%] h-24 w-32 -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-white/15 bg-[#2a2440]/80 shadow-[0_18px_40px_rgba(0,0,0,0.28)] backdrop-blur-sm">
                  <div className="flex items-center gap-2 border-b border-white/10 px-3 py-2">
                    <span className="size-1.5 rounded-full bg-emerald-400" />
                    <span className="text-[9px] font-medium tracking-wide text-slate-300">VALIDATION</span>
                  </div>
                  <div className="space-y-2 px-3 py-3">
                    <div className="h-1.5 w-full rounded-full bg-white/10">
                      <div className="h-1.5 w-2/3 rounded-full bg-violet-300/80" />
                    </div>
                    <div className="h-1.5 w-4/5 rounded-full bg-white/10" />
                  </div>
                </div>

                <div className="preserve-3d animate-float-3d absolute left-[28%] top-[72%] h-16 w-28 -translate-x-1/2 -translate-y-1/2 rounded-xl border border-violet-200/15 bg-violet-500/10 shadow-[0_14px_30px_rgba(0,0,0,0.2)] [animation-delay:1.5s]">
                  <div className="flex h-full items-center gap-2 px-3">
                    <div className="flex size-7 items-center justify-center rounded-lg bg-violet-400/20 ring-1 ring-white/10">
                      <div className="size-2 rounded-full bg-violet-200" />
                    </div>
                    <div className="space-y-1.5">
                      <div className="h-1.5 w-10 rounded-full bg-white/25" />
                      <div className="h-1.5 w-7 rounded-full bg-white/10" />
                    </div>
                  </div>
                </div>

                <div className="animate-orbit-soft absolute left-1/2 top-1/2 size-56 rounded-full border border-dashed border-white/10" />
                <div className="animate-orbit-soft absolute left-1/2 top-1/2 size-56 [animation-duration:18s]">
                  <span className="absolute left-1/2 top-0 size-2 -translate-x-1/2 rounded-full bg-violet-300/80 shadow-[0_0_12px_rgba(196,181,253,0.9)]" />
                </div>
              </div>
            </div>

            <div className="relative flex h-full flex-col">
              <div className="inline-flex w-fit items-center gap-2 rounded-full border border-white/10 bg-white/[0.06] px-3 py-1.5 text-[11px] font-medium text-violet-200">
                <LockKeyhole className="size-3.5" aria-hidden="true" />
                Portail d&apos;accès DMC
              </div>

              <div className="mt-8 max-w-xl xl:mt-10">
                <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-violet-300/90">
                  Plateforme industrielle
                </p>
                <h1 className="mt-4 text-[36px] font-semibold leading-[1.08] tracking-[-0.035em] text-balance sm:text-[42px] xl:text-[50px]">
                  Pilotez vos demandes DMC
                  <span className="text-violet-300">.</span>
                </h1>
                <p className="mt-5 max-w-md text-sm leading-6 text-slate-300">
                  Déclarer. Suivre. Valider. En toute sécurité.
                </p>
              </div>

              <div className="mt-auto pt-10">
                <div className="flex flex-wrap items-center gap-3 sm:gap-4">
                  {workflowSteps.map((step, index) => {
                    const Icon = step.icon;
                    return (
                      <div key={step.label} className="flex items-center gap-3">
                        <div className="flex items-center gap-2">
                          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-white/[0.06] text-violet-200 ring-1 ring-white/10">
                            <Icon className="size-3.5" aria-hidden="true" />
                          </span>
                          <span className="text-[12px] font-medium text-slate-300">{step.label}</span>
                        </div>
                        {index < workflowSteps.length - 1 ? (
                          <div className="hidden h-px w-6 bg-white/15 sm:block" aria-hidden="true" />
                        ) : null}
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="mt-8 flex items-center gap-2 text-[11px] text-slate-500">
                <ShieldCheck className="size-3.5" aria-hidden="true" />
                Accès réservé au personnel autorisé DMC.
              </div>
            </div>
          </section>

          <section className="flex min-h-0 items-center justify-center">
            <div className="w-full max-w-[500px]">
              <div className="rounded-2xl border border-border bg-white/92 p-6 shadow-[0_20px_60px_rgba(31,27,46,0.10)] backdrop-blur sm:p-7">
                <div className="mb-7">
                  <span className="inline-flex items-center gap-2 rounded-full border border-violet-100 bg-violet-50 px-3 py-1 text-[11px] font-semibold text-violet-700">
                    <span className="size-1.5 rounded-full bg-violet-500" aria-hidden="true" />
                    Accès sécurisé
                  </span>
                  <h2 className="mt-5 text-[30px] font-semibold leading-tight tracking-[-0.03em] text-foreground">
                    Connexion
                  </h2>
                  <p className="mt-2 text-sm text-muted-foreground">
                    Accédez à votre espace de gestion DMC.
                  </p>
                </div>

                <LoginForm />

              </div>

              <p className="mt-4 px-1 text-center text-[11px] text-muted-foreground">
                Besoin d&apos;un accès ? Contactez votre administrateur DMC.
              </p>
            </div>
          </section>
        </div>

        <footer className="mt-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-1 pt-1 text-[11px] text-muted-foreground">
          <span>DMC Ticket Management — Usage interne · UAP1</span>
          <span className="inline-flex items-center gap-1.5">
            Développé par BOUBOUCHE Youssef
            <ArrowRight className="size-3 text-primary" aria-hidden="true" />
          </span>
        </footer>
      </div>
    </div>
  );
}
