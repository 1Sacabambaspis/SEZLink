"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Dialog as DialogPrimitive } from "radix-ui";
import { DropdownMenu as AccountDropdown } from "radix-ui";
import { Check, ChevronDown, ChevronRight, ExternalLink, LogOut, Menu as MenuIcon, Search, Settings2, X } from "lucide-react";
import { cn } from "@/lib/utils";
import { apiFetch } from "@/lib/api";
import type { SMESummary, UserSummary } from "@/lib/types";
import { NAV_GROUPS, ROLE_LABEL, ROLE_SENTENCE, isDemoPerson, navItemFor, initials, personName, type NavItem, type Role } from "@/lib/navigation";
import { Badge } from "@/components/signal/Badge";
import { CommandSearch } from "./CommandSearch";
import { toast } from "sonner";

const ROLES: Role[] = ["owner", "admin", "viewer"];
const SHORT_ROLE: Record<Role, string> = { owner: "Owner", admin: "Admin", viewer: "Viewer" };

function Wordmark({ className }: { className?: string }) {
  return (
    <Link href="/" className={cn("font-display text-[17px] font-bold tracking-[-0.01em] whitespace-nowrap text-white", className)}>
      SEZLink
    </Link>
  );
}

function Avatar({ name, onDark = false, className }: { name: string; onDark?: boolean; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold tracking-[0.02em]",
        onDark ? "bg-teal-400/30 text-teal-50" : "bg-teal-100 text-teal-900",
        className,
      )}
    >
      {initials(name)}
    </span>
  );
}

/** One page of the workflow as it appears in the sidebar and the phone drawer. */
function NavItemLink({ item, active }: { item: NavItem; active: boolean }) {
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "group relative flex h-9 items-center gap-3 rounded-sm px-2.5 text-sm outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-teal-300/70",
        active ? "bg-teal-500/[0.24] font-semibold text-white" : "font-medium text-on-dark-2 hover:bg-white/[0.06] hover:text-white",
      )}
    >
      {active && <span aria-hidden="true" className="absolute inset-y-2 left-0 w-[3px] rounded-full bg-teal-300" />}
      <item.icon aria-hidden="true" className={cn("size-4 shrink-0", active ? "text-teal-200" : "text-on-dark-3 group-hover:text-on-dark-2")} />
      <span className="min-w-0 flex-1 truncate">{item.label}</span>
      {item.step && <span className={cn("tnum font-mono text-xs", active ? "text-teal-200" : "text-on-dark-4")}>{item.step}</span>}
    </Link>
  );
}

function SidebarBody({ sme, pathname }: { sme: SMESummary | null; pathname: string }) {
  return (
    <>
      {sme && (
        <div className="px-3 pt-1">
          <div className="rounded-lg border border-white/10 bg-white/[0.04] px-3 py-2.5">
            <p className="truncate text-sm font-medium text-white">{sme.company_name}</p>
            <p className="truncate text-xs text-on-dark-3">
              {sme.district_name} · {sme.sector}
            </p>
            {sme.is_demo && (
              <Badge tone="on-dark" className="mt-2">
                Demonstration business
              </Badge>
            )}
          </div>
        </div>
      )}
      <nav aria-label="Workspace pages" className="scroll-thin scroll-dark flex-1 overflow-y-auto px-3 pt-3 pb-4">
        {NAV_GROUPS.map((group) => (
          <div key={group.label} className="mb-4">
            <p className="px-2.5 pb-1.5 font-mono text-xs font-medium tracking-[0.06em] text-on-dark-3 uppercase">{group.label}</p>
            <ul className="space-y-0.5">
              {group.items.map((item) => (
                <li key={item.href}>
                  <NavItemLink item={item} active={navItemFor(pathname)?.href === item.href} />
                </li>
              ))}
            </ul>
          </div>
        ))}
      </nav>
    </>
  );
}

interface AccountProps {
  user: UserSummary;
  switching: boolean;
  onSwitch: (role: Role) => void;
  onSignOut: () => void;
}

/** The signed-in person, the role the workspace is viewed as, settings, help and the way out. */
function AccountMenu({ user, switching, onSwitch, onSignOut, onDark = false, compact = false }: AccountProps & { onDark?: boolean; compact?: boolean }) {
  return (
    <AccountDropdown.Root>
      <AccountDropdown.Trigger asChild>
        {compact ? (
          <button
            type="button"
            aria-label="Account menu"
            className="inline-flex size-9 shrink-0 items-center justify-center rounded-full outline-none transition-[box-shadow] focus-visible:ring-2 focus-visible:ring-teal-500/60"
          >
            <Avatar name={user.name} className="size-8" />
          </button>
        ) : (
          <button
            type="button"
            aria-label="Account menu"
            className={cn(
              "flex h-10 w-full items-center gap-2.5 rounded-md border px-2 text-left outline-none transition-colors duration-150 focus-visible:ring-2 focus-visible:ring-teal-300/70",
              onDark ? "border-white/10 bg-white/[0.03] hover:bg-white/[0.08]" : "border-transparent hover:border-line hover:bg-surface",
            )}
          >
            <Avatar name={user.name} onDark={onDark} />
            <span className="min-w-0 flex-1 leading-tight">
              <span className={cn("block truncate text-sm font-medium", onDark ? "text-white" : "text-ink")}>{personName(user.name)}</span>
              <span className={cn("block truncate text-xs", onDark ? "text-on-dark-3" : "text-ink-3")}>
                {ROLE_LABEL[user.role]}
                {isDemoPerson(user.name) && " · demo account"}
              </span>
            </span>
            <ChevronDown aria-hidden="true" className={cn("size-3.5 shrink-0", onDark ? "text-on-dark-3" : "text-ink-3")} />
          </button>
        )}
      </AccountDropdown.Trigger>
      <AccountDropdown.Portal>
        <AccountDropdown.Content
          align={compact ? "end" : "start"}
          sideOffset={6}
          className="z-50 m-pop w-72 rounded-lg bg-surface p-1.5 text-sm text-ink shadow-pop outline-none duration-150 data-[state=closed]:animate-out data-[state=closed]:fade-out-0"
        >
          <p className="px-2.5 pt-1.5 pb-1 text-xs text-ink-3">
            Signed in as <span className="font-medium text-ink-2">{user.email}</span>
          </p>
          <AccountDropdown.Label className="px-2.5 pt-2 pb-1 font-mono text-xs font-medium tracking-[0.04em] text-ink-3 uppercase">View as</AccountDropdown.Label>
          <AccountDropdown.RadioGroup value={user.role} onValueChange={(value) => onSwitch(value as Role)}>
            {ROLES.map((role) => (
              <AccountDropdown.RadioItem
                key={role}
                value={role}
                disabled={switching}
                className="flex cursor-pointer flex-col items-start gap-0.5 rounded-sm py-2 pr-7 pl-2.5 outline-none transition-colors data-[state=checked]:bg-teal-50 data-[highlighted]:bg-surface-2 data-[disabled]:opacity-60"
              >
                <span className="flex items-center gap-2 text-sm font-medium text-ink">
                  <AccountDropdown.ItemIndicator className="absolute right-2.5 flex items-center">
                    <Check className="size-4 text-teal-700" aria-hidden="true" />
                  </AccountDropdown.ItemIndicator>
                  {ROLE_LABEL[role]}
                </span>
                <span className="text-xs leading-snug text-ink-3">{ROLE_SENTENCE[role]}</span>
              </AccountDropdown.RadioItem>
            ))}
          </AccountDropdown.RadioGroup>
          <AccountDropdown.Separator className="-mx-1.5 my-1.5 h-px bg-line" />
          <AccountDropdown.Item asChild>
            <Link href="/settings" className="flex cursor-pointer items-center gap-2.5 rounded-sm px-2.5 py-2 outline-none transition-colors data-[highlighted]:bg-surface-2">
              <Settings2 className="size-4 text-ink-3" aria-hidden="true" />
              Settings
            </Link>
          </AccountDropdown.Item>
          <AccountDropdown.Item asChild>
            <a
              href="/#how-it-works"
              target="_blank"
              rel="noopener"
              className="flex cursor-pointer items-center gap-2.5 rounded-sm px-2.5 py-2 outline-none transition-colors data-[highlighted]:bg-surface-2"
            >
              <ExternalLink className="size-4 text-ink-3" aria-hidden="true" />
              How SEZLink works
            </a>
          </AccountDropdown.Item>
          <AccountDropdown.Separator className="-mx-1.5 my-1.5 h-px bg-line" />
          <AccountDropdown.Item
            onSelect={onSignOut}
            className="flex cursor-pointer items-center gap-2.5 rounded-sm px-2.5 py-2 text-danger outline-none transition-colors data-[highlighted]:bg-danger-tint"
          >
            <LogOut className="size-4" aria-hidden="true" />
            Sign out
          </AccountDropdown.Item>
        </AccountDropdown.Content>
      </AccountDropdown.Portal>
    </AccountDropdown.Root>
  );
}

export function AppShell({
  user,
  sme,
  onRoleSwitched,
  children,
}: {
  user: UserSummary;
  sme: SMESummary | null;
  /** Asks the owner of the session to read it again after a role change, so the page does not reload. */
  onRoleSwitched: () => Promise<void> | void;
  children: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [switching, setSwitching] = useState(false);
  const current = navItemFor(pathname);

  // Leaving a page closes whatever was covering it.
  const [seenPath, setSeenPath] = useState(pathname);
  if (pathname !== seenPath) {
    setSeenPath(pathname);
    setDrawerOpen(false);
    setSearchOpen(false);
  }

  // Ctrl/⌘ K opens search from anywhere in the workspace.
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen((open) => !open);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function switchRole(role: Role) {
    if (role === user.role || switching) return;
    setSwitching(true);
    try {
      await apiFetch("/auth/demo-login", { method: "POST", body: JSON.stringify({ role }) });
      toast.success(`Now viewing as ${role === "admin" ? "an administrator" : `a ${role}`}. ${ROLE_SENTENCE[role]}.`);
      await onRoleSwitched();
    } catch {
      toast.error("The view could not be switched. Try again.");
    } finally {
      setSwitching(false);
    }
  }

  async function signOut() {
    await apiFetch("/auth/logout", { method: "POST" });
    router.push("/login");
  }

  return (
    <div className="min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[70] focus:rounded-md focus:bg-navy-900 focus:px-4 focus:py-2 focus:text-sm focus:font-medium focus:text-paper">
        Skip to content
      </a>

      {/* Desktop navigation: the midnight-navy rail */}
      <aside className="no-print fixed inset-y-0 left-0 z-30 hidden w-[var(--sidebar-w)] flex-col bg-navy-900 lg:flex" aria-label="Workspace navigation">
        <div className="flex h-[var(--topbar-h)] shrink-0 items-center px-5">
          <Wordmark />
        </div>
        <SidebarBody sme={sme} pathname={pathname} />
        <div className="shrink-0 border-t border-white/10 p-2">
          <AccountMenu user={user} switching={switching} onSwitch={(role) => void switchRole(role)} onSignOut={() => void signOut()} onDark />
        </div>
      </aside>

      <div className="flex min-h-screen flex-col lg:pl-[var(--sidebar-w)]">
        <header className="no-print sticky top-0 z-20 flex h-[var(--topbar-h)] shrink-0 items-center gap-3 border-b border-line bg-canvas/85 px-4 backdrop-blur-md sm:px-6 lg:px-8">
          <button
            type="button"
            onClick={() => setDrawerOpen(true)}
            aria-label="Open navigation"
            className="inline-flex size-10 shrink-0 items-center justify-center rounded-md text-ink-2 transition-colors hover:bg-surface hover:text-ink lg:hidden"
          >
            <MenuIcon className="size-5" aria-hidden="true" />
          </button>

          <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5 text-sm">
            <Link href="/overview" className="hidden max-w-[220px] truncate text-ink-3 transition-colors hover:text-ink sm:block">
              {sme?.company_name ?? "Workspace"}
            </Link>
          <ChevronRight aria-hidden="true" className="hidden size-3.5 shrink-0 text-ink-4 sm:block" />
            <span className="truncate font-medium text-ink" aria-current="page">
              {current?.label ?? "Workspace"}
            </span>
          </nav>
          {sme?.is_demo && (
            <Badge tone="warning" className="hidden sm:inline-flex lg:hidden">
              Demonstration data
            </Badge>
          )}
          <span className="sr-only" aria-live="polite">
            {current?.label}
          </span>

          <div className="ml-auto flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSearchOpen(true)}
              aria-label="Search the workspace"
              className="inline-flex h-9 items-center gap-2 rounded-md border border-line bg-surface px-2.5 text-ink-3 transition-[border-color,color,box-shadow] duration-150 hover:border-line-3 hover:text-ink hover:shadow-xs sm:px-3"
            >
              <Search className="size-4" aria-hidden="true" />
              <span className="hidden md:inline">Search</span>
              <kbd className="hidden rounded-xs border border-line bg-canvas px-1.5 py-px font-mono text-xs text-ink-3 xl:inline">⌘K</kbd>
            </button>

            <div role="group" aria-label="View the workspace as" className="hidden items-center rounded-md border border-line bg-surface-2 p-0.5 xl:flex">
              {ROLES.map((role) => (
                <button
                  key={role}
                  type="button"
                  aria-pressed={user.role === role}
                  disabled={switching}
                  onClick={() => void switchRole(role)}
                  title={ROLE_SENTENCE[role]}
                  className={cn(
                    "h-7 rounded-xs px-2.5 text-[13px] font-medium transition-[background-color,color,box-shadow] duration-150 disabled:opacity-60",
                    user.role === role ? "bg-surface text-ink shadow-xs" : "text-ink-3 hover:text-ink",
                  )}
                >
                  {SHORT_ROLE[role]}
                </button>
              ))}
            </div>

            {/* Below xl the account button is the avatar alone; its menu carries the role choice. */}
            <div className="xl:hidden">
              <AccountMenu user={user} switching={switching} onSwitch={(role) => void switchRole(role)} onSignOut={() => void signOut()} compact />
            </div>
          </div>
        </header>

        <main id="main" tabIndex={-1} className="mx-auto w-full max-w-[1200px] flex-1 px-4 py-6 outline-none sm:px-6 lg:px-8 lg:py-7">
          {children}
        </main>

        <footer className="no-print mx-auto w-full max-w-[1200px] px-4 pb-6 sm:px-6 lg:px-8">
          <p className="border-t border-line pt-4 text-xs leading-relaxed text-ink-3">
            Synthetic demonstration dataset. Documents you upload stay private to your business and count only after you confirm them.
          </p>
        </footer>
      </div>

      <CommandSearch open={searchOpen} onOpenChange={setSearchOpen} />

      {/* Phone and tablet navigation: the same rail, as a drawer */}
      <DialogPrimitive.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
        <DialogPrimitive.Portal>
          <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-navy-950/55 duration-200 data-open:animate-in data-open:fade-in-0 data-closed:animate-out data-closed:fade-out-0" />
          <DialogPrimitive.Content
            className="fixed inset-y-0 left-0 z-50 flex w-[292px] max-w-[86vw] flex-col bg-navy-900 text-paper outline-none duration-200 data-open:animate-in data-open:slide-in-from-left data-closed:animate-out data-closed:slide-out-to-left"
          >
            <DialogPrimitive.Title className="sr-only">
              Workspace navigation
            </DialogPrimitive.Title>
            <DialogPrimitive.Description className="sr-only">
              The workspace&apos;s pages and your account.
            </DialogPrimitive.Description>
            <div className="flex h-[var(--topbar-h)] shrink-0 items-center justify-between pl-5 pr-3">
              <Wordmark />
              <DialogPrimitive.Close asChild>
                <button type="button" aria-label="Close navigation" className="inline-flex size-10 items-center justify-center rounded-md text-on-dark-2 hover:bg-white/[0.08] hover:text-white">
                  <X className="size-5" aria-hidden="true" />
                </button>
              </DialogPrimitive.Close>
            </div>
            <SidebarBody sme={sme} pathname={pathname} />
            <div className="shrink-0 border-t border-white/10 p-2">
              <AccountMenu user={user} switching={switching} onSwitch={(role) => void switchRole(role)} onSignOut={() => void signOut()} onDark />
            </div>
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    </div>
  );
}
