"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch, describeError } from "@/lib/api";
import type { SMESummary, UserSummary } from "@/lib/types";
import { AppShell } from "@/components/shell/AppShell";
import { ErrorState, PageSkeleton } from "@/components/signal/Layout";
import { SessionContext } from "@/lib/session";

interface AuthState {
  authenticated: boolean;
  user: UserSummary | null;
  sme: SMESummary | null;
}

type Shell =
  | { state: "loading" }
  | { state: "failed"; title: string; message: string; hint?: string; unreachable: boolean }
  | { state: "ready"; auth: AuthState };

function ShellFallback({ shell, onRetry }: { shell: Shell; onRetry: () => void }) {
  return (
    <div className="min-h-screen bg-canvas">
      <div className="border-b border-line bg-canvas">
        <div className="flex h-16 items-center px-5">
          <span className="font-display text-[17px] font-bold tracking-[-0.01em] text-ink">
            SEZLink
          </span>
        </div>
      </div>
      <div className="mx-auto w-full max-w-[1200px] px-4 py-8 sm:px-6">
        {shell.state !== "failed" ? (
          <PageSkeleton />
        ) : (
          <div className="max-w-xl pt-6">
            <ErrorState title={shell.title} message={shell.message} hint={shell.hint} onRetry={onRetry} />
          </div>
        )}
      </div>
    </div>
  );
}

export default function AppShellLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [shell, setShell] = useState<Shell>({ state: "loading" });
  const [attempt, setAttempt] = useState(0);

  const readSession = useCallback(async () => {
    let res = await apiFetch<AuthState>("/auth/me");
    if (!res.authenticated || !res.user) {
      // Enter the demonstration owner's session automatically so the workspace opens directly.
      await apiFetch("/auth/demo-login", { method: "POST", body: JSON.stringify({ role: "owner" }) });
      res = await apiFetch<AuthState>("/auth/me");
    }
    return res;
  }, []);

  // The shell is already in its loading state when this runs: at start-up, and from the retry button.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await readSession();
        if (cancelled) return;
        if (!res.authenticated || !res.user) {
          router.replace("/login");
          return;
        }
        setShell({ state: "ready", auth: res });
      } catch (err) {
        if (cancelled) return;
        setShell({
          state: "failed",
          ...describeError(err, { title: "The workspace could not open", message: "Sign in again to continue." }),
        });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [router, readSession, attempt]);

  if (shell.state !== "ready") {
    return (
      <ShellFallback
        shell={shell}
        onRetry={() => {
          setShell({ state: "loading" });
          setAttempt((n) => n + 1);
        }}
      />
    );
  }

  const user = shell.auth.user as UserSummary;
  const session = {
    user,
    sme: shell.auth.sme,
    // Only an owner or an administrator can confirm evidence or record a review; a viewer can read and search.
    canEdit: user.role === "owner" || user.role === "admin",
  };

  return (
    <SessionContext.Provider value={session}>
      <AppShell
        user={user}
        sme={shell.auth.sme}
        onRoleSwitched={async () => {
          // The session is read again in place, so the page underneath keeps its place and scroll.
          const res = await readSession();
          if (res.authenticated && res.user) setShell({ state: "ready", auth: res });
        }}
      >
        {children}
      </AppShell>
    </SessionContext.Provider>
  );
}
