"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { apiFetch, describeError } from "@/lib/api";
import { CorridorAtlasMap } from "@/components/atlas/CorridorAtlasMap";
import { Field } from "@/components/signal/Field";
import { ErrorState, Notice } from "@/components/signal/Layout";
import { Button } from "@/components/ui/button";

const DEMO_ACCOUNTS = [
  {
    role: "owner" as const,
    title: "TepatTek Precision Sdn Bhd",
    email: "owner@tepaktek.demo",
    detail: "Manages the profile, documents, opportunities and partners",
  },
  {
    role: "admin" as const,
    title: "SEZLink administrator",
    email: "admin@sezlink.demo",
    detail: "Sets readiness weights and resets the demonstration dataset",
  },
  {
    role: "viewer" as const,
    title: "Regional development agency",
    email: "agency@sezlink.demo",
    detail: "Read-only: inspects readiness, opportunity fit and reports",
  },
];

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("owner@tepaktek.demo");
  const [password, setPassword] = useState("demo-password");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<{ title: string; message: string; unreachable: boolean } | null>(null);

  async function submitCredentials(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      await apiFetch("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      router.push("/overview");
    } catch (err) {
      setFailure(describeError(err, { title: "Could not sign in", message: "Check the email and password, then try again." }));
    } finally {
      setBusy(false);
    }
  }

  async function quickDemo(role: "owner" | "admin" | "viewer") {
    setBusy(true);
    setFailure(null);
    try {
      await apiFetch("/auth/demo-login", {
        method: "POST",
        body: JSON.stringify({ role }),
      });
      router.push("/overview");
    } catch (err) {
      setFailure(describeError(err, { title: "Could not start the demonstration", message: "Try again in a moment." }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-screen bg-canvas xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
      {/* The corridor, as the workspace sees it: where the businesses and the opportunities are. It appears once the
          column is wide enough for its names to be read. */}
      <section className="panel-dark relative hidden flex-col overflow-hidden p-10 text-paper xl:flex">
        <div className="flex items-center justify-between gap-4">
          <Link href="/" className="font-display text-xl font-bold tracking-[-0.01em] text-white">
            SEZLink
          </Link>
          <span className="font-mono text-xs text-on-dark-2">Johor–Singapore corridor</span>
        </div>

        <div className="mt-10 max-w-lg">
          <h1 className="font-display text-[34px] leading-[1.12] font-semibold tracking-[-0.02em] text-white">Sign in to your business workspace.</h1>
          <p className="mt-4 text-base leading-relaxed text-on-dark-2">Assess your readiness, confirm what your documents prove, find buyer opportunities across the corridor, and plan joint bids with other businesses.</p>
        </div>

        <div className="mt-8 max-w-[600px] rounded-lg border border-white/10">
          <CorridorAtlasMap theme="dark" homeLabel="Your business" />
        </div>

        <div className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-8 text-[13px] text-on-dark-3">
          <span>Demonstration workspace: 16 Johor businesses, 6 industrial tenders and 15 sample documents, all synthetic.</span>
          <Link href="/" className="rounded-sm font-medium text-teal-200 hover:text-white hover:underline">
            Back to product overview
          </Link>
        </div>
      </section>

      <section className="flex flex-col px-5 py-10 sm:px-12 xl:p-10">
        <div className="m-auto w-full max-w-md space-y-6">
          <div className="xl:hidden">
            <Link href="/" className="font-display text-xl font-bold tracking-[-0.01em] text-ink">
              SEZLink
            </Link>
          </div>
          <div className="space-y-3">
            <h1 className="sr-only">Sign in</h1>
            <h2 className="font-display text-xl font-semibold text-ink">Try a demonstration workspace</h2>
            <p className="text-sm leading-relaxed text-ink-3">Each role opens the same synthetic business as a different kind of user.</p>
            <div className="overflow-hidden rounded-lg border border-line bg-surface">
              {DEMO_ACCOUNTS.map((acc) => (
                <button
                  key={acc.role}
                  type="button"
                  disabled={busy}
                  onClick={() => void quickDemo(acc.role)}
                  className="group flex w-full items-start gap-3 border-b border-line px-4 py-3 text-left outline-none transition-colors duration-150 last:border-b-0 hover:bg-teal-50 focus-visible:bg-teal-50 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-teal-500/50 disabled:opacity-60"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block text-sm font-semibold text-ink">{acc.title}</span>
                    <span className="block font-mono text-xs text-teal-700">{acc.email}</span>
                    <span className="mt-1 block text-[13px] leading-relaxed text-ink-3">{acc.detail}</span>
                  </span>
                  <ArrowRight className="mt-1 size-4 shrink-0 text-ink-4 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-teal-700" aria-hidden="true" />
                </button>
              ))}
            </div>
          </div>

          {failure && <ErrorState title={failure.title} message={failure.message} hint={failure.unreachable ? "Start both servers with ./dev.sh from the project folder." : undefined} />}

          <form onSubmit={submitCredentials} className="space-y-5 border-t border-line pt-6">
            <h2 className="font-display text-base font-semibold text-ink">Or sign in with email and password</h2>
            <Field label="Email address" htmlFor="email">
              <input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" className="input" />
            </Field>
            <Field label="Password" htmlFor="password">
              <input id="password" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" className="input" />
            </Field>
            <Button type="submit" size="lg" className="w-full" disabled={busy}>
              {busy ? "Signing in…" : "Sign in to workspace"}
            </Button>
          </form>

          <Notice tone="info" role="note">
            The workspace holds a synthetic demonstration dataset. Documents you upload stay private to your business and count only after you confirm them.
          </Notice>
        </div>
      </section>
    </main>
  );
}
