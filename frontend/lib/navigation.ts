import type { LucideIcon } from "lucide-react";
import { Building2, FileDown, FileScan, Gauge, LayoutDashboard, Network, Settings2, Target } from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  /** The name used in a breadcrumb, where space is short. */
  short: string;
  /** The step of the six-stage workflow this page belongs to, when it belongs to one. */
  step: string | null;
  icon: LucideIcon;
}

export interface NavGroup {
  label: string;
  items: NavItem[];
}

/** The workspace's pages: the overview, the six-stage workflow, then the workspace's own settings. */
export const NAV_GROUPS: NavGroup[] = [
  {
    label: "Workspace",
    items: [{ href: "/overview", label: "Overview", short: "Overview", step: null, icon: LayoutDashboard }],
  },
  {
    label: "Six-stage workflow",
    items: [
      { href: "/business", label: "Business profile", short: "Business profile", step: "1", icon: Building2 },
      { href: "/analysis", label: "Documents & review", short: "Documents", step: "2", icon: FileScan },
      { href: "/readiness", label: "Readiness report", short: "Readiness", step: "3", icon: Gauge },
      { href: "/opportunities", label: "Opportunities", short: "Opportunities", step: "4", icon: Target },
      { href: "/consortium", label: "Partners & consortium", short: "Partners", step: "5", icon: Network },
      { href: "/reports", label: "Export report", short: "Export", step: "6", icon: FileDown },
    ],
  },
  {
    label: "Account",
    items: [{ href: "/settings", label: "Settings", short: "Settings", step: null, icon: Settings2 }],
  },
];

export const NAV_ITEMS: NavItem[] = NAV_GROUPS.flatMap((group) => group.items);

/** The page a path belongs to: "/readiness" and "/readiness/anything" both belong to the readiness report. */
export function navItemFor(pathname: string): NavItem | null {
  return NAV_ITEMS.find((item) => pathname === item.href || pathname.startsWith(`${item.href}/`)) ?? null;
}

export type Role = "owner" | "admin" | "viewer";

export const ROLE_LABEL: Record<Role, string> = {
  owner: "Owner",
  admin: "Administrator",
  viewer: "Viewer",
};

export const ROLE_SENTENCE: Record<Role, string> = {
  owner: "Manages the business profile, uploads and confirms documents, and plans partners",
  admin: "Adjusts readiness weights and resets the demonstration dataset",
  viewer: "Reads everything and changes nothing",
};

/** A person's name without the marker the demonstration dataset adds to it: "Lim Wei Han (demo owner)" → "Lim Wei Han". */
export function personName(name: string | null | undefined): string {
  return (name || "").replace(/\s*\(demo[^)]*\)/i, "").trim() || name || "";
}

/** Whether this is one of the demonstration dataset's accounts. */
export function isDemoPerson(name: string | null | undefined): boolean {
  return /\(demo[^)]*\)/i.test(name || "");
}

/** "Aina Tan" → "AT"; "TepatTek Precision" → "TP". */
export function initials(name: string | null | undefined): string {
  const words = personName(name).split(/\s+/).filter(Boolean);
  if (!words.length) return "–";
  return (words[0][0] + (words.length > 1 ? words[words.length - 1][0] : words[0][1] || "")).toUpperCase();
}

export function firstName(name: string | null | undefined): string {
  return (name || "").trim().split(/\s+/)[0] || "there";
}
